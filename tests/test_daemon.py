"""Exercise a real foreground loop with a disposable loopback WebUI."""

import json
import logging
import signal
import subprocess
import threading
import time
from collections import Counter
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from atm.audit import DailyFileHandler


def test_midnight(tmp_path):
    handler = DailyFileHandler(tmp_path, "atm")
    try:
        for day in [1, 2]:
            record = logging.makeLogRecord(
                {"msg": "day%d" % day, "created": datetime(2026, 1, day, 12).timestamp()}
            )
            handler.handle(record)
    finally:
        handler.close()
    for day in [1, 2]:
        assert (tmp_path / ("atm.2026-01-0%d.log" % day)).read_text() == f"day{day}\n"


def wait_until(check, child, output):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline and child.poll() is None:
        if check():
            return
        time.sleep(0.025)
    pytest.fail(output.read_text()[-3000:])


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="POSIX signals")
def test_loop_reload_and_shutdown(tmp_path, atm_command):
    counts = Counter()
    entered = threading.Event()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            counts[self.path] += 1
            self.send_response(204)
            self.end_headers()

        def do_GET(self):
            path = self.path.split("?")[0]
            counts[path] += 1
            body = b"2.15.1"
            if path.endswith("/transfer/info"):
                body = json.dumps(
                    dict(dl_info_speed=0, dl_info_data=0, up_info_speed=0, up_info_data=0)
                ).encode()
            if path.endswith("/torrents/info"):
                if counts[path] == 1:
                    entered.set()
                    release.wait(12)
                body = json.dumps(
                    [
                        dict(
                            hash="test",
                            name="test",
                            state="stalledUP",
                            size=100,
                            ratio=3,
                            progress=1,
                            uploaded=10,
                            downloaded=5,
                            added_on=1,
                            seeding_time=2,
                            time_active=3,
                            upspeed=0,
                            dlspeed=0,
                            num_complete=2,
                            num_incomplete=2,
                            num_leechs=1,
                            num_seeds=1,
                        )
                    ]
                ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cfg = tmp_path / "config.yml"
    output = tmp_path / "run.log"

    def configure(interval, rule):
        cfg.write_text(
            json.dumps(
                {
                    "target": {
                        "client": "qbittorrent",
                        "host": "http://127.0.0.1:%d" % server.server_port,
                        "sample_interval": interval,
                        "tasks": {
                            rule: {"filters": "ratio > 1 and progress > 50", "actions": ["remove"]}
                        },
                    }
                }
            )
        )

    configure(1, "first")
    cmd = [*atm_command, "daemon", "--view", "-c", str(cfg)]
    with output.open("w") as log:
        child = subprocess.Popen(cmd, cwd=tmp_path, stderr=log, stdout=log)
    try:

        def wait_for(text):
            wait_until(lambda: text in output.read_text(), child, output)

        login, logout = "/api/v2/auth/login", "/api/v2/auth/logout"
        wait_until(entered.is_set, child, output)
        configure(0, "invalid")
        child.send_signal(signal.SIGHUP)
        wait_for("Reload rejected")
        release.set()
        wait_until(lambda: counts["/api/v2/torrents/info"] >= 2, child, output)
        assert counts[login] == 1 and counts[logout] == 0
        configure(60, "second")
        child.send_signal(signal.SIGHUP)
        wait_for("target/second: preview remove test")
        assert counts[login] == 2 and counts[logout] == 1
        child.terminate()
        assert child.wait(8) == 0
        assert counts[logout] == 2 and not counts["/api/v2/torrents/delete"]
        assert "target/first: preview remove test" in output.read_text()
    finally:
        release.set()
        if child.poll() is None:
            child.kill()
            child.wait()
        server.shutdown()
        server.server_close()
