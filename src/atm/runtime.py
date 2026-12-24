"""A lock, session, scheduler, storage index and history per configured client."""

import logging
import math
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import requests
from croniter import croniter

from .actions import perform, satisfied
from .audit import Decisions
from .config import path
from .planner import GIB, Planner, inputs
from .qbittorrent import APIError, QBittorrent
from .removal import remove
from .rolling import History
from .runlock import client_key, client_lock
from .storage import LocalStorage, check_mount, check_target, remote_shared


def calendar_next(rule, now):
    local = datetime.fromtimestamp(now)
    return croniter(rule.config["calendar"], local).get_next(datetime).timestamp()


class Schedule:
    """Use the runner's fixed-rate grid. Calendar jobs use local wall time."""

    def __init__(self, policy):
        self.policy = policy
        self.interval = math.gcd(policy.sample, *(rule.interval or 1 for rule in policy.rules))
        self.origin = None
        self.last = -1
        self.calendar = {
            rule: calendar_next(rule, time.time()) for rule in policy.rules if not rule.interval
        }

    def tick(self, monotonic, now):
        if self.origin is None:
            self.origin = monotonic
        slot = round((monotonic - self.origin) / self.interval) * self.interval
        if slot <= self.last:
            return False, []
        self.last = slot
        due = []
        for rule in self.policy.rules:
            if rule.interval:
                if slot % rule.interval == 0:
                    due.append(rule)
            elif now >= self.calendar[rule]:
                due.append(rule)
                self.calendar[rule] = calendar_next(rule, now)
        return slot % self.policy.sample == 0, due


def expand(text):
    def env(match):
        name = match.group(1)
        if name not in os.environ:
            raise ValueError(f"Missing environment variable {name}")
        return os.environ[name]

    return re.sub(r"\$\(([^)]+)\)", env, text)


class Client:
    """One independent scheduler and authenticated session per endpoint."""

    def __init__(self, policy, live=False, explain=None, capture=None):
        self.policy = policy
        self.schedule = Schedule(policy)
        self.explain = explain
        self.capture = capture
        self.report = []
        self.name = policy.name
        self.live = live
        self.log = logging.getLogger(__name__)
        self.host = expand(policy.config["host"]).rstrip("/")
        url = urlsplit(self.host)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username is not None
            or url.port == 0
        ):
            raise ValueError(f"{self.name}: invalid WebUI address")
        self.key = client_key(self.host)
        self.username = expand(policy.config.get("username", ""))
        self.password = expand(policy.config.get("password", ""))
        self.api_key = expand(policy.config.get("api_key", ""))
        self.api = None
        self.storage = LocalStorage(policy.storage) if policy.storage else None
        self.torrents = []
        period = min([policy.sample] + [r.interval for r in policy.rules if r.interval])
        self._history = History(period, policy.windows)
        self.disks = {gate.path for rule in policy.rules for gate in rule.gates if gate.path}
        for folder in self.disks:
            if self.storage:
                self.storage.check_device(folder)
            elif not Path(folder).is_dir():
                raise ValueError(f"Disk path unavailable: {folder}")

    def execute(self, *, persistent=False):
        if self.capture:
            self.due = []
        elif persistent:
            sample, self.due = self.schedule.tick(time.monotonic(), time.time())
            if not sample and not self.due:
                return True
        else:
            self.due = self.policy.rules
        with client_lock(self.host) as acquired:
            if not acquired:
                self.log.warning("Skipping %s: another pass is in progress", self.name)
                return True
            self._success = False
            try:
                self.prepare(persistent)
                self._success = True
                self.run_rules()
                return self._success
            except Exception:
                self._success = False
                raise
            finally:
                if not persistent or not self._success:
                    self.close()

    def close(self):
        self._history.samples.clear()
        if self.api is not None:
            self.api.close()
            self.api = None

    def read_snapshot(self):
        self.transfer = self.api.get_json("transfer/info")
        self.torrents = self.api.torrents()

    def prepare(self, persistent):
        if self.storage:
            self.storage.check_device(self.storage.path)
            self.storage.reset()
        if self.api is not None:
            try:
                self.read_snapshot()
            except (requests.RequestException, APIError):
                # Reconnect only on the initial read, never after a possible write.
                self.log.warning("Refreshing connection to %s", self.name)
                self.close()
        if self.api is None:
            self.api = QBittorrent(self.host, self.api_key)
            self.api.login(self.username, self.password)
            self.log.info("Connected to %s", self.name)
            self.read_snapshot()
        if persistent:
            self._history.observe(self.torrents, time.monotonic())

    def facts(self):
        disks = {}
        for folder in self.disks:
            if self.storage:
                self.storage.check_device(folder)
            usage = shutil.disk_usage(folder)
            disks[folder] = (usage.free, usage.total)
        return {
            "now": time.time(),
            "disks": disks,
            "download_speed": self.transfer["dl_info_speed"],
            "upload_speed": self.transfer["up_info_speed"],
        }

    def refresh(self, rule, rows):
        if rule.move:
            # Don't index thousands of already archived torrents every tick.
            destination = Path(path(rule.actions[-1]["destination"]))
            try:
                check_mount(self.storage.device, destination)
            except (OSError, ValueError) as exc:
                self.log.warning("Skipping %s: %s", rule.name, exc)
                return
            devices = {}
            pending = []
            for row in rows:
                folder = row.torrent.save_path
                if folder and folder not in devices:
                    try:
                        devices[folder] = Path(folder).stat().st_dev
                    except OSError:
                        devices[folder] = None
                if devices.get(folder) == self.storage.device:
                    pending.append(row)
            rows = pending
            if not rows:
                return
        if not self.live or rule.observe:
            yield from rows
            return
        self.torrents = self.api.torrents()
        if self.storage:
            self.storage.reset()
        if rule.move and any(t.state == "moving" for t in self.torrents):
            return
        current = {t.hash: t for t in self.torrents}
        for row in rows:
            item = current.get(row.torrent.hash)
            if item and item.unchanged(row.torrent):
                item.rolling = self._history.metrics(item)
                row.torrent = item
                yield row

    def inspect(self, rule, item):
        if not rule.data and not rule.move:
            return 0
        if not self.storage:
            return None if remote_shared(item, self.torrents) else 0
        size = self.storage.inspect(item, self.torrents)
        if size is not None and rule.move:
            destination = Path(path(rule.actions[-1]["destination"]))
            try:
                check_target(item, self.storage.device, destination)
            except (OSError, ValueError) as exc:
                self.log.warning("Skipping move %s: %s", item.hash, exc)
                return None
        return size

    def after_archive(self, rule, rows):
        """An export batch can be slow. Never rely on pre-export ownership or protection."""
        current = list(self.refresh(rule, rows))
        facts = self.facts()
        ctx = inputs(rule, self.torrents, facts, 0)
        if ctx is None:
            return {}
        target = rule.limits.get("reclaim", math.inf)
        if isinstance(target, str):
            target = ctx[target]
        remaining = target * GIB
        ready = {}
        check = Planner(self.policy)
        for row in current:
            item = row.torrent
            if remaining <= 0:
                break
            if check.eligible(rule, item, ctx):
                continue
            size = self.inspect(rule, item)
            if size is None or (not size and "reclaim" in rule.limits):
                continue
            remaining -= size
            ready[item.hash] = item
        return ready

    def apply(self, rule, rows, planner):
        live = self.live and not rule.observe
        audit = Decisions(f"{self.name}/{rule.name}", live)
        batch = []
        for row in rows:
            item = row.torrent
            audit.match(row, rule)
            for opts in rule.actions:
                name = opts["action"]
                if satisfied(item, opts):
                    continue
                self.log.info(
                    "%s/%s: %s %s %s",
                    self.name,
                    rule.name,
                    "apply" if live else "preview",
                    name,
                    item.name,
                )
                if not live:
                    audit.record(item, name, "planned", parameters=opts)
                    if not rule.observe and rule.data and name == "remove":
                        planner.credit += row.allocated
                    continue
                if name == "remove":
                    batch.append(row)
                    continue
                if rule.move and name == "relocate" and len(rule.actions) > 1:
                    ready = self.after_archive(rule, [row])
                    if item.hash not in ready:
                        audit.record(item, name, "skipped", reason="post-export recheck")
                        break
                    item = ready[item.hash]
                audit.record(item, name, "requested", parameters=opts)
                try:
                    perform(self.api, item, opts)
                except Exception as exc:
                    self.log.error("%s failed for %s: %s", name, item.hash, exc)
                    audit.record(item, name, "failed")
                    if opts.get("on_error") != "continue":
                        self._success = False
                        break
                else:
                    audit.record(item, name, "accepted")
        if batch:
            ready = {row.torrent.hash: row.torrent for row in batch}
            if len(rule.actions) > 1:
                ready = self.after_archive(rule, batch)
                for row in batch:
                    if row.torrent.hash not in ready:
                        audit.record(row.torrent, "remove", "skipped", reason="post-export recheck")
            if ready and not remove(self.api, self.storage, ready, rule.data, audit):
                self._success = False

    def run_rules(self):
        facts = self.facts()
        if self.capture:
            self.capture(self, facts)
            return
        planner = Planner(self.policy, self.explain)
        # Observations run on the original snapshot, never reserve hashes or space.
        original = self.torrents
        for rule in sorted(self.due, key=lambda r: not r.observe):
            if not self._success:
                break
            if rule.pressure and self.live and not rule.observe:
                facts = self.facts()
            rows = planner.select(rule, original, facts, self.refresh, self.inspect)
            if rows and not rule.observe and rule.pressure and rule.data and self.api.moves_to_trash():
                self.log.error("Will not delete for disk pressure in trash mode")
                self._success = False
                break
            if rows:
                self.apply(rule, rows, planner)
        self.report = planner.report
