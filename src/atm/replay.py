"""Portable, read-only policy evaluation. No paths from a recording are opened."""

import json
import os
from types import SimpleNamespace

from .planner import Planner
from .qbittorrent import TorrentStatus

FIELDS = """category tags state stalled size uploaded downloaded progress ratio seeding_time
downloading_time create_time completion_on last_activity upload_speed download_speed
average_download_speed average_upload_speed seeder leecher connected_seeder connected_leecher
rpm session_rpm availability download_session upload_session remaining_size rolling""".split()


class Recorder:
    def __init__(self, filename, identifiers=False, inspect=False):
        self.identifiers = identifiers
        self.inspect = inspect
        self.ids = {}
        self.stream = open(
            filename, "x", encoding="utf8", opener=lambda p, flags: os.open(p, flags, 0o600)
        )

    def __call__(self, client, facts):
        rows = []
        for t in sorted(client.torrents, key=lambda t: t.hash):
            row = {k: getattr(t, k, None) for k in FIELDS}
            row["rolling"] = row["rolling"] or {}
            row["status"] = t.status.name
            if self.identifiers:
                row.update(hash=t.hash, name=t.name, save_path=t.save_path)
            else:
                token = self.ids.setdefault((client.name, t.hash), str(len(self.ids) + 1))
                row.update(hash=token, name=None, save_path=None)
            if self.inspect and client.storage:
                row["allocated"] = client.storage.inspect(t, client.torrents)
            rows.append(row)
        event = dict(
            version=1, client=client.name, facts=facts, torrents=rows, storage=client.policy.storage
        )
        self.stream.write(json.dumps(event, allow_nan=False, separators=(",", ":")) + "\n")
        self.stream.flush()


def evaluate(policy, event, explain=None):
    if event.get("version") != 1 or event["client"] != policy.name:
        raise ValueError("Snapshot client or format mismatch")
    items = []
    for raw in event["torrents"]:
        item = SimpleNamespace(**raw)
        item.status = TorrentStatus[raw["status"]]
        items.append(item)
    planner = Planner(policy, explain)
    result = {}
    for rule in policy.rules:
        if any(g.path and g.path not in event["facts"]["disks"] for g in rule.gates):
            raise ValueError("Recording lacks required filesystem measurement")
        fields = rule.fields | (policy.protect.fields if policy.protect and rule.remove else set())
        if "tracker" in fields or (fields & {"name", "save_path"} and any(t.name is None for t in items)):
            raise ValueError("Recording lacks required tracker or identifying fields")
        if ("reclaim" in rule.limits or rule.pressure and rule.data) and (
            event["storage"] != policy.storage or any(not hasattr(t, "allocated") for t in items)
        ):
            raise ValueError("Disk-pressure replay needs --inspect-files on the same local_storage")

        def inspect(task, item):
            if task.move or task.data:
                if event["storage"] == policy.storage and hasattr(item, "allocated"):
                    return item.allocated
                if item.state in ("checkingDL", "checkingUP", "checkingResumeData", "moving"):
                    return None
            return 0

        rows = planner.select(rule, items, event["facts"], lambda task, ranked: ranked, inspect)
        if rule.data and not rule.observe:
            planner.credit += sum(r.allocated for r in rows)
        result[rule.name] = {
            "mode": rule.config["mode"],
            "selected": [r.torrent.hash for r in rows],
            "actions": rule.actions,
            "bytes": sum(r.torrent.size for r in rows),
            "upload_Bps": sum(r.torrent.upload_speed for r in rows),
            "download_Bps": sum(r.torrent.download_speed for r in rows),
        }
    return {
        "client": policy.name,
        "timestamp": event["facts"]["now"],
        "tasks": result,
        "explanation": planner.report,
    }


def compare(left, right):
    def actions(report):
        return {
            (h, json.dumps(spec, sort_keys=True), row["mode"])
            for row in report["tasks"].values()
            for h in row["selected"]
            for spec in row["actions"]
        }

    a, b = actions(left), actions(right)
    return {
        "before": left,
        "after": right,
        "common": len(a & b),
        "only_before": sorted(a - b),
        "only_after": sorted(b - a),
    }
