"""Opt-in end-to-end test. Never connect to a configured external WebUI."""

import hashlib
import json
import os
import socket
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import bencodepy
import pytest
import requests
import yaml

QBT = os.getenv("ATM_TEST_QBITTORRENT")
pytestmark = pytest.mark.skipif(not QBT, reason="set ATM_TEST_QBITTORRENT to run a temporary client")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(check):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except requests.ConnectionError:
            pass
        time.sleep(0.1)
    pytest.fail("Timed out waiting for the isolated client")


def test_real_client(tmp_path, atm_command):
    profile = tmp_path / "qBittorrent/config/qBittorrent.conf"
    profile.parent.mkdir(parents=True)
    profile.write_text(r"""[Preferences]
WebUI\Address=127.0.0.1
WebUI\LocalHostAuth=false
Connection\UPnP=false
[BitTorrent]
Session\DHTEnabled=false
Session\LSDEnabled=false
Session\Interface=lo
Session\InterfaceName=lo
""")
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    source = tmp_path / "downloads"
    source.mkdir()
    archive = tmp_path / "archive"
    cfg = tmp_path / "config.yml"
    policy = dict(
        client="qbittorrent",
        host=url,
        username="admin",
        password="unused",
        local_storage=str(source),
        protect='category("keep")',
    )

    with ExitStack() as stack:
        session = stack.enter_context(requests.Session())
        session.trust_env = False
        session.headers["Referer"] = url + "/"
        child = stack.enter_context(
            subprocess.Popen(
                [
                    QBT,
                    f"--profile={tmp_path}",
                    f"--webui-port={port}",
                    f"--torrenting-port={free_port()}",
                    "--confirm-legal-notice",
                ],
                cwd=tmp_path,
                stdout=subprocess.DEVNULL,
            )
        )
        stack.callback(child.terminate)

        def api(endpoint, **kw):
            assert child.poll() is None
            response = session.request(
                "POST" if kw else "GET", f"{url}/api/v2/{endpoint}", timeout=4, **kw
            )
            response.raise_for_status()
            return response

        def torrents():
            return {t["name"]: t for t in api("torrents/info").json()}

        def run(*args):
            cfg.write_text(yaml.safe_dump({"box": policy}))
            subprocess.run([*atm_command, *args, "-c", cfg], check=True, cwd=tmp_path, timeout=50)

        wait_for(lambda: api("app/version").text.startswith("v5."))
        assert not torrents()
        data = b"0123456789abcdef" * 1024
        for name in ("protected", "disposable", "pressure"):
            (source / name).write_bytes(data)
            info = {
                b"name": name.encode(),
                b"piece length": len(data),
                b"length": len(data),
                b"pieces": hashlib.sha1(data).digest(),
                b"private": 1,
            }
            api(
                "torrents/add",
                files={"torrents": (name + ".torrent", bencodepy.encode({b"info": info}))},
                data={"savepath": str(source), "stopped": "false", "skip_checking": "true"},
            )
        wait_for(
            lambda: len(torrents()) == 3 and all(t["state"].endswith("UP") for t in torrents().values())
        )
        key = torrents()["protected"]["hash"]
        archived = torrents()["disposable"]["hash"]
        api("torrents/createCategory", data={"category": "keep"})
        api("torrents/setCategory", data={"hashes": key, "category": "keep"})
        wait_for(lambda: torrents()["protected"]["category"] == "keep")
        policy["tasks"] = {
            "mark": {
                "filters": 'category("keep")',
                "actions": [{"add_tag": "review"}, {"upload_limit": "32KiB/s"}],
            }
        }
        run("run")
        wait_for(
            lambda: (
                torrents()["protected"]["tags"] == "review"
                and torrents()["protected"]["up_limit"] == 32768
            )
        )
        policy["tasks"] = {
            "clean": {
                "filters": 'name(exclude=["pressure"])',
                "actions": [{"export_torrent": str(archive)}, {"remove": {"delete_data": True}}],
            }
        }
        run("preview")
        assert len(torrents()) == 3 and not archive.exists()
        run("run")
        assert (archive / (archived + ".torrent")).is_file()
        assert not (source / "disposable").exists()
        assert set(torrents()) == {"protected", "pressure"}

        policy["tasks"] = {
            "disk": {
                "conditions": [{"free_space": {"path": str(source), "below": "10000TiB"}}],
                "limits": [{"reclaim": "free_space.deficit"}],
                "actions": ["remove_with_data"],
            }
        }
        recording = tmp_path / "samples.jsonl"
        run("snapshot", "--inspect-files", "-o", recording)
        replay = subprocess.check_output(
            [*atm_command, "evaluate", "-c", cfg, "--snapshot", recording], cwd=tmp_path
        )
        assert len(json.loads(replay)["tasks"]["disk"]["selected"]) == 1
        run("run")
        assert not (source / "pressure").exists()
        assert (source / "protected").read_bytes() == data
        if volume := os.getenv("ATM_TEST_VOLUME"):
            dest = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=volume)))
            assert dest.stat().st_dev != source.stat().st_dev
            policy["tasks"] = {"move": {"filters": 'category("keep")', "actions": [{"move": str(dest)}]}}
            run("run")
            wait_for(
                lambda: (
                    torrents()["protected"]["save_path"] == str(dest)
                    and not (source / "protected").exists()
                )
            )
            assert (dest / "protected").read_bytes() == data and torrents()["protected"][
                "category"
            ] == "keep"
