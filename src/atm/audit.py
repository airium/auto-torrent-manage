"""Daily operational logs (local midnight) and action records (UTC)."""

import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path


class DailyFileHandler(logging.FileHandler):
    def __init__(self, directory, prefix, zone=None):
        self.directory = Path(directory).resolve()
        self.prefix = prefix
        self.zone = zone
        self.suffix = "log" if zone is None else "jsonl"
        super().__init__(self.filename(datetime.now(zone)), encoding="utf8", delay=True)

    def filename(self, date):
        return str(self.directory / f"{self.prefix}.{date.date()}.{self.suffix}")

    def emit(self, record):
        filename = self.filename(datetime.fromtimestamp(record.created, self.zone))
        if self.baseFilename != filename:
            if self.stream:
                self.stream.close()
                self.stream = None
            self.baseFilename = filename
        super().emit(record)


def configure(directory, debug=False):
    normal = logging.getLogger("atm")
    decisions = logging.getLogger("atm.decisions")
    for logger in (normal, decisions):
        logger.propagate = False
        logger.setLevel(logging.DEBUG if debug else logging.INFO)
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()
    for handler in (logging.StreamHandler(), DailyFileHandler(directory, "atm")):
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        normal.addHandler(handler)
    decisions.addHandler(DailyFileHandler(directory, "atm.decisions", timezone.utc))


class Decisions:
    def __init__(self, task, live):
        self.task = task
        self.live = live
        self.matches = {}

    def match(self, row, rule):
        t = row.torrent
        self.matches[t.hash] = {
            "rule": rule.name,
            "filter": rule.where.text if rule.where and "tracker" not in rule.fields else None,
            "score": row.score,
            "allocated_bytes": row.allocated,
            "downloaded_bytes": t.downloaded,
            "uploaded_bytes": t.uploaded,
            "ratio": t.ratio if math.isfinite(t.ratio) else None,
            "download_Bps": t.download_speed,
            "upload_Bps": t.upload_speed,
            "average_download_Bps": t.average_download_speed,
            "average_upload_Bps": t.average_upload_speed,
            "download_seconds": t.downloading_time,
            "seed_seconds": t.seeding_time,
            "progress": t.progress,
            "seeders": t.seeder,
            "leechers": t.leecher,
            "connected_seeders": t.connected_seeder,
            "connected_leechers": t.connected_leecher,
            "rolling": t.rolling,
        }

    def record(self, torrent, action, result, **details):
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "task": self.task,
            "hash": torrent.hash,
            "name": torrent.name,
            "action": action,
            "result": result,
            "preview": not self.live,
            "matches": [self.matches[torrent.hash]],
            **details,
        }
        logging.getLogger("atm.decisions").info(json.dumps(event, ensure_ascii=False))
