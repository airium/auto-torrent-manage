"""qBittorrent Web API v2. One session per client; no automatic write retries."""

import logging
import posixpath
import re
import time
from enum import Enum
from functools import cached_property

import requests

log = logging.getLogger(__name__)


class LoginFailure(RuntimeError):
    """Rejected credentials need a longer backoff than a dropped session."""


class APIError(RuntimeError):
    """The client returned an unexpected response."""


class TorrentStatus(Enum):
    Downloading = ("downloading", "stalledDL", "forcedDL", "metaDL", "forcedMetaDL")
    Uploading = ("uploading", "stalledUP", "forcedUP")
    Queued = ("queuedDL", "queuedUP")
    Checking = ("checkingUP", "checkingDL", "checkingResumeData")
    Paused = ("stoppedUP", "stoppedDL", "pausedUP", "pausedDL")
    Error = ("error", "missingFiles")
    Unknown = ()


STATES = {state: status for status in TorrentStatus for state in status.value}


def path_key(path):
    """Normalize remote paths for comparison only, never for local I/O."""
    if re.match(r"^(?:[a-zA-Z]:[\\/]|\\\\)", path):
        path = path.replace("\\", "/").casefold()
    return posixpath.normpath(path)


def file_paths(content, names):
    """Resolve file-list entries relative to their actual storage parent."""
    names = [name.replace("\\", "/") for name in names]
    if not names or any(not n or n.startswith("/") or ".." in n.split("/") for n in names):
        return None
    raw = content.replace("\\", "/").rstrip("/")
    if len(names) == 1:
        name = names[0]
        base = raw[: -len(name)] if raw.endswith("/" + name) else posixpath.dirname(raw)
    else:
        roots = {n.split("/", 1)[0] for n in names}
        root = roots.pop() if len(roots) == 1 and all("/" in n for n in names) else None
        base = posixpath.dirname(raw) if root and raw.endswith("/" + root) else raw
    return [posixpath.join(base, name) for name in names]


class Torrent:
    """A single bulk sample, including lazy details scoped to that sample."""

    def __init__(self, client, row, now):
        self._client = client
        self.hash = row["hash"]
        self.name = row["name"]
        self.state = row["state"]
        self.status = STATES.get(self.state, TorrentStatus.Unknown)
        self.stalled = self.state in ("stalledDL", "stalledUP")
        self.category = [row["category"]] if row.get("category") else []
        self.tags = [v.strip() for v in row.get("tags", "").split(",") if v.strip()]
        self.force_start = row.get("force_start", False)
        self.has_metadata = row.get("has_metadata", True)
        self.save_path = row.get("save_path")
        self.content_path = row.get("content_path") or None
        self.storage_path = None
        # The download folder itself is not a root owned by this torrent.
        if self.content_path and any(
            folder and path_key(folder) == path_key(self.content_path)
            for folder in (self.save_path, row.get("download_path"))
        ):
            self.storage_path, self.content_path = self.content_path, None
        self.root_path = row.get("root_path") if self.content_path else None
        self.create_time = row["added_on"]
        self.completion_on = row.get("completion_on", -1)
        self.last_activity = (
            max(now - row["last_activity"], 0) if row.get("last_activity", 0) > 0 else None
        )
        self.seeding_time = row["seeding_time"]
        self.downloading_time = max(row["time_active"] - self.seeding_time, 0)
        self.size = row["size"]
        self.progress = row["progress"]
        self.ratio = row["ratio"]
        self.rpm = row.get("ratio_per_month")
        self.session_rpm = row.get("ratio_per_month_session")
        self.availability = row.get("availability")
        self.downloaded = row["downloaded"]
        self.uploaded = row["uploaded"]
        self.download_session = row.get("downloaded_session")
        self.upload_session = row.get("uploaded_session")
        self.remaining_size = row.get("amount_left")
        self.upload_limit = row.get("up_limit")
        self.download_limit = row.get("dl_limit")
        self.upload_speed = row["upspeed"]
        self.download_speed = row["dlspeed"]
        self.average_upload_speed = self.uploaded / row["time_active"] if row["time_active"] > 0 else 0
        self.average_download_speed = (
            self.downloaded // self.downloading_time if self.downloading_time else 0
        )
        self.connected_seeder = row["num_seeds"]
        self.connected_leecher = row["num_leechs"]
        self.seeder = row["num_complete"] if row["num_complete"] >= 0 else self.connected_seeder
        self.leecher = row["num_incomplete"] if row["num_incomplete"] >= 0 else self.connected_leecher
        self.rolling = {}

    @cached_property
    def files(self):
        base = self.content_path or self.storage_path
        if not base:
            return None
        try:
            rows = self._client.get_json("torrents/files", hash=self.hash)
            return file_paths(base, [f["name"] for f in rows])
        except (APIError, requests.RequestException, ValueError, KeyError):
            return None

    @cached_property
    def tracker(self):
        return [r["url"] for r in self._client.get_json("torrents/trackers", hash=self.hash)]

    def unchanged(self, previous):
        """Check identity and eligibility-sensitive fields before mutations."""
        return (
            all(
                getattr(self, k) == getattr(previous, k)
                for k in (
                    "hash",
                    "create_time",
                    "category",
                    "tags",
                    "content_path",
                    "save_path",
                    "storage_path",
                    "root_path",
                    "size",
                    "completion_on",
                    "state",
                    "has_metadata",
                )
            )
            and self.uploaded >= previous.uploaded
            and self.downloaded >= previous.downloaded
            and self.progress >= previous.progress
        )


class QBittorrent:
    def __init__(self, host, api_key=None):
        self.base = host.rstrip("/") + "/api/v2/"
        self.session = requests.Session()
        self.logged_in = False
        if api_key:
            self.session.headers["Authorization"] = f"Bearer {api_key}"

    def login(self, username, password):
        if "Authorization" in self.session.headers:
            reply = self.session.get(self.base + "app/version", timeout=60, allow_redirects=False)
        else:
            reply = self.session.post(
                self.base + "auth/login",
                data={"username": username, "password": password},
                timeout=60,
                allow_redirects=False,
            )
        if reply.status_code in (401, 403) or reply.text.strip() == "Fails.":
            raise LoginFailure(f"qBittorrent rejected authentication (HTTP {reply.status_code})")
        if reply.status_code not in (200, 204) or reply.text.lstrip().startswith("<"):
            raise APIError(f"Unexpected login response (HTTP {reply.status_code})")
        self.logged_in = "Authorization" not in self.session.headers

    def close(self):
        try:
            if self.logged_in:
                self.session.post(self.base + "auth/logout", timeout=5, allow_redirects=False)
        except requests.RequestException:
            log.debug("Logout failed", exc_info=True)
        finally:
            self.session.close()
            self.logged_in = False

    def get(self, endpoint, **params):
        response = self.session.get(
            self.base + endpoint, params=params, timeout=60, allow_redirects=False
        )
        if response.status_code != 200:
            raise APIError(f"{endpoint}: HTTP {response.status_code}")
        return response

    def get_json(self, endpoint, **params):
        try:
            return self.get(endpoint, **params).json()
        except ValueError as exc:
            raise APIError(f"{endpoint}: invalid JSON") from exc

    def post(self, endpoint, **data):
        response = self.session.post(self.base + endpoint, data=data, timeout=60, allow_redirects=False)
        if response.status_code not in (200, 204) or response.content.strip():
            raise APIError(f"Unexpected {endpoint} response (HTTP {response.status_code})")

    def torrents(self):
        rows = self.get_json("torrents/info")
        now = time.time()
        return [Torrent(self, row, now) for row in rows]

    def moves_to_trash(self):
        prefs = self.get_json("app/preferences")
        return prefs.get("torrent_content_remove_option") == "MoveToTrash"

    def warnings(self, last_id=-1):
        try:
            return self.get_json(
                "log/main",
                normal="false",
                info="false",
                warning="true",
                critical="true",
                last_known_id=last_id,
            )
        except (APIError, requests.RequestException):
            return []

    def remove(self, hashes, data):
        """Confirm absence even after an ambiguous reply. Never reissue a POST."""
        try:
            self.post("torrents/delete", hashes="|".join(hashes), deleteFiles=str(data).lower())
        except (requests.RequestException, APIError) as exc:
            log.warning("Uncertain deletion response; checking client: %s", exc)
        remaining = set()
        for start in range(0, len(hashes), 100):
            batch = hashes[start : start + 100]
            rows = self.get_json("torrents/info", hashes="|".join(batch))
            remaining.update(t["hash"] for t in rows if t["hash"] in batch)
        return remaining
