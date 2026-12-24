import pytest
import requests

from atm.qbittorrent import LoginFailure, QBittorrent, Torrent, file_paths
from atm.runlock import client_lock

BASE = "http://box.test/api/v2/"


@pytest.mark.parametrize("code,body", [(200, "Ok."), (204, "")])
def test_session_login(requests_mock, code, body):
    login = requests_mock.post(BASE + "auth/login", status_code=code, text=body)
    logout = requests_mock.post(BASE + "auth/logout", status_code=204)
    client = QBittorrent("http://box.test")
    client.login("tester", "test")
    client.close()
    assert login.call_count == logout.call_count == 1


def test_api_key_has_no_cookie_login_or_logout(requests_mock):
    version = requests_mock.get(BASE + "app/version", text="v5.2.4")
    client = QBittorrent("http://box.test/", "test-key")
    client.login("", "")
    client.close()
    assert version.last_request.headers["Authorization"] == "Bearer test-key"
    assert requests_mock.call_count == 1


@pytest.mark.parametrize("code,body", [(200, "Fails."), (401, ""), (403, "")])
def test_rejected_credentials(requests_mock, code, body):
    requests_mock.post(BASE + "auth/login", status_code=code, text=body)
    with pytest.raises(LoginFailure):
        QBittorrent("http://box.test").login("tester", "invalid")


def test_timeout_does_not_replay_deletion(requests_mock):
    delete = requests_mock.post(BASE + "torrents/delete", exc=requests.Timeout)
    listing = requests_mock.get(BASE + "torrents/info", json=[{"hash": "b"}])
    client = QBittorrent("http://box.test")
    assert client.remove(["a", "b"], True) == {"b"}
    assert delete.call_count == listing.call_count == 1


def test_lazy_metadata_and_bulk_counters(requests_mock):
    client = QBittorrent("http://box.test")
    content = dict(
        name="demo",
        hash="a",
        state="stalledDL",
        added_on=1,
        last_activity=50,
        time_active=20,
        seeding_time=5,
        downloaded=32,
        uploaded=42,
        size=1024,
        progress=0.25,
        ratio=1.3,
        upspeed=2,
        dlspeed=0,
        num_seeds=3,
        num_leechs=7,
        num_complete=-1,
        num_incomplete=-1,
        save_path="/data",
        content_path="/data/demo",
    )
    item = Torrent(client, content, 70)
    assert (item.seeder, item.leecher) == (3, 7)
    assert item.downloading_time == 15 and item.last_activity == 20 and item.average_download_speed == 2
    assert item.average_upload_speed == 2.1
    assert not requests_mock.called
    files = requests_mock.get(BASE + "torrents/files", json=[{"name": "demo"}])
    trackers = requests_mock.get(
        BASE + "torrents/trackers", json=[{"url": "https://example.org/announce"}]
    )
    for _ in range(2):
        assert item.files == ["/data/demo"]
        assert item.tracker == ["https://example.org/announce"]
    assert files.call_count == trackers.call_count == 1


@pytest.mark.parametrize(
    "content,files,expected",
    [
        ("/data/A/a", ["A/a"], ["/data/A/a"]),
        ("/data/A", ["A/a", "A/b"], ["/data/A/a", "/data/A/b"]),
        ("/data", ["a", "b"], ["/data/a", "/data/b"]),
        ("/data", ["../outside"], None),
        ("/data", ["/outside"], None),
        ("/data", [], None),
    ],
)
def test_file_list(content, files, expected):
    assert file_paths(content, files) == expected


def test_duplicate_process_lock():
    with client_lock("http://localhost") as first, client_lock("http://LOCALHOST:80/") as second:
        assert first and not second
    with client_lock("http://localhost") as again:
        assert again
