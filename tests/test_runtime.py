import hashlib
import json
from types import SimpleNamespace

import bencodepy
import pytest
import yaml

from atm.actions import perform
from atm.audit import configure
from atm.cli import main
from atm.config import Policy
from atm.runtime import Client

HOST = "http://box:8888"
BASE = HOST + "/api/v2/"
INFO = dict(
    hash="1" * 40,
    name="Private torrent",
    size=1234,
    state="stalledUP",
    ratio=2,
    progress=1,
    uploaded=200,
    downloaded=100,
    added_on=1,
    seeding_time=3,
    time_active=5,
    upspeed=0,
    dlspeed=0,
    num_complete=9,
    num_incomplete=3,
    num_leechs=2,
    num_seeds=3,
    ratio_per_month=0.25,
    tags="Home, Stop",
    category="Test-Data",
    content_path="/files/test",
    save_path="/files",
    completion_on=100,
)


@pytest.fixture
def server(requests_mock, tmp_path):
    configure(tmp_path)
    requests_mock.get(BASE + "app/webapiVersion", text="2.15.1")
    requests_mock.get(BASE + "app/version", text="v5.2.4")
    login = requests_mock.post(BASE + "auth/login", status_code=204)
    requests_mock.post(BASE + "auth/logout", status_code=204)
    status = dict(dl_info_speed=1024, dl_info_data=0, up_info_speed=0, up_info_data=0)
    requests_mock.get(BASE + "transfer/info", json=status)
    listing = requests_mock.get(BASE + "torrents/info", json=[INFO])
    tag = requests_mock.post(BASE + "torrents/addTags")
    delete = requests_mock.post(BASE + "torrents/delete")
    return SimpleNamespace(mock=requests_mock, login=login, listing=listing, tag=tag, delete=delete)


def conf(**tasks):
    return dict(host=HOST, client="qbt", password="$(SECRET)", tasks=tasks)


def session(monkeypatch, **tasks):
    monkeypatch.setenv("SECRET", "passphrase")
    return Client(Policy("server", conf(**tasks)), live=True)


def test_shared_session_tasks_and_warmed_history(monkeypatch, server, tmp_path):
    now = 0
    clock = SimpleNamespace(monotonic=lambda: now, time=lambda: now)
    monkeypatch.setattr("atm.runtime.time", clock)
    config = conf(
        fast=dict(interval=15, filters="rpm < 1", actions=["pause"], mode="observe"),
        slow=dict(interval=60, filters="uploadSpeed_60s = 0", actions=["pause"], mode="observe"),
    )
    monkeypatch.setenv("SECRET", "private")
    client = Client(Policy("server", config), live=True)
    for tick in range(0, 61, 15):
        now = tick
        assert client.execute(persistent=True)
    assert server.login.call_count == 1
    assert server.listing.call_count == 5
    rows = decisions(tmp_path)
    assert [row["task"] for row in rows] == ["server/fast"] * 5 + ["server/slow"]
    assert all(row["preview"] for row in rows)
    assert rows[-1]["matches"][0]["rolling"]["upload_speed_60s"] == 0


def decisions(root):
    return [json.loads(s) for f in root.glob("*.jsonl") for s in f.read_text().splitlines()]


def test_observation_does_not_reserve_and_priority_wins(monkeypatch, server, tmp_path):
    client = session(
        monkeypatch,
        low=dict(filters="seeds > 0", priority=80, actions=["delete"]),
        observation=dict(filters="seeds > 0", actions=["delete"], mode="observe"),
        high=dict(filters='tag("Home") and rpm = 0.25', priority=1, actions=[{"add_tag": "A-B"}]),
    )
    assert client.execute()
    assert not server.delete.called and server.tag.call_count == 1
    assert server.tag.last_request.text == "hashes=" + "1" * 40 + "&tags=A-B"
    assert [r["result"] for r in decisions(tmp_path)] == ["planned", "requested", "accepted"]


def test_failed_export_blocks_delete(monkeypatch, server, tmp_path):
    client = session(
        monkeypatch, backup=dict(filters="seeders > 0", actions=[{"export": str(tmp_path)}, "delete"])
    )
    server.mock.get(BASE + "torrents/export", content=b"d4:infod1:ai1eee")
    assert not client.execute()
    assert not server.delete.called and not list(tmp_path.glob("*.torrent"))
    assert [r["result"] for r in decisions(tmp_path)] == ["requested", "failed"]


def test_export_idempotent_no_overwrite(tmp_path, requests_mock):
    from atm.qbittorrent import QBittorrent

    requests_mock.get(BASE + "app/webapiVersion", text="2.15.1")
    info = {b"name": b"hello", b"length": 100}
    payload = bencodepy.encode({b"info": info})
    key = hashlib.sha1(bencodepy.encode(info)).hexdigest()
    item = SimpleNamespace(hash=key)
    requests_mock.get(BASE + "torrents/export", content=payload)
    client = QBittorrent(HOST)
    opts = dict(action="export_torrent", destination=str(tmp_path))
    perform(client, item, opts)
    perform(client, item, opts)
    target = tmp_path / (key + ".torrent")
    assert target.read_bytes() == payload
    target.write_text("unrelated")
    with pytest.raises(ValueError, match="Conflicting archive"):
        perform(client, item, opts)
    assert target.read_text() == "unrelated"


@pytest.mark.parametrize(
    "change",
    [
        dict(category="protected"),
        dict(added_on=5),
        dict(tags="protected"),
        dict(ratio_per_month=10),
        dict(state="moving"),
    ],
)
def test_recheck_cancels_stale_selection(monkeypatch, server, change):
    server.mock.get(BASE + "torrents/info", [{"json": [INFO]}, {"json": [dict(INFO, **change)]}])
    client = session(monkeypatch, old=dict(filters="rpm < 1", actions=["remove"]))
    assert client.execute()
    assert not server.delete.called


def test_snapshot_evaluate_compare_do_not_contact_server(monkeypatch, server, tmp_path, capsys):
    cfg = tmp_path / "one.yml"
    second = tmp_path / "two.yml"
    snapshot = tmp_path / "recording"
    for file, n in ((cfg, 1), (second, 10)):
        file.write_text(
            yaml.safe_dump(dict(box=conf(tag=dict(filters=f"seeder > {n}", actions=["pause"]))))
        )
    monkeypatch.setenv("SECRET", "never-share-this")
    assert main(["snapshot", "-c", str(cfg), "-o", str(snapshot), "-l", str(tmp_path)]) == 0
    text = snapshot.read_text()
    assert all(s not in text for s in ("never-share-this", INFO["hash"], INFO["name"], "/files", HOST))
    assert snapshot.stat().st_mode & 0o777 == 0o600
    monkeypatch.delenv("SECRET")
    count = len(server.mock.request_history)
    assert main(["compare", str(cfg), str(second), "--snapshot", str(snapshot)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert len(report["only_before"]) == 1 and not report["only_after"]
    assert main(["explain", "-c", str(cfg), "--snapshot", str(snapshot)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["explanation"][0]["values"]["seeder"] == 9
    assert main(["run", "-c", str(cfg), "--snapshot", str(snapshot)]) == 1
    assert len(server.mock.request_history) == count


def test_invalid_last_task_blocks_everything(monkeypatch, server, tmp_path):
    config = tmp_path / "config.yml"
    config.write_text(
        yaml.safe_dump(
            {"first": conf(one=dict(actions=["pause"])), "second": conf(bad=dict(actions=["invalid"]))}
        )
    )
    assert main(["run", "-c", str(config), "-l", str(tmp_path)]) == 1
    assert not server.login.called


def test_changed_category_after_archive_blocks_deletion(server, tmp_path):
    server.mock.get(
        BASE + "torrents/info",
        [{"json": [INFO]}, {"json": [INFO]}, {"json": [dict(INFO, category="keep")]}],
    )
    client = Client(
        Policy(
            "server",
            dict(
                host=HOST,
                client="qbt",
                protect='category("keep")',
                tasks={
                    "clean": dict(
                        filters="seeders > 1", actions=[{"save_metadata": str(tmp_path)}, "remove"]
                    )
                },
            ),
        ),
        True,
    )
    assert client.execute()
    assert (tmp_path / (INFO["hash"] + ".json")).exists()
    assert not server.delete.called
    assert decisions(tmp_path)[-1]["result"] == "skipped"


def test_session_refresh_only_retries_reads(server, monkeypatch):
    client = session(monkeypatch, monitor=dict(mode="observe", actions=["stop"]))
    status = {"dl_info_speed": 0, "up_info_speed": 0}
    server.mock.get(BASE + "transfer/info", [{"json": status}, {"status_code": 403}, {"json": status}])
    now = 0
    monkeypatch.setattr("atm.runtime.time", SimpleNamespace(monotonic=lambda: now, time=lambda: now))
    try:
        assert client.execute(persistent=True)
        now = 15
        assert client.execute(persistent=True)
        assert server.login.call_count == server.listing.call_count == 2
    finally:
        client.close()
