"""Small qBittorrent WebAPI operations, one attempt per action."""

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

import bencodepy

from .config import path
from .vocabulary import quantity

METHODS = {
    "start": "start",
    "stop": "stop",
    "recheck": "recheck",
    "reannounce": "reannounce",
    "add_tag": "addTags",
    "remove_tag": "removeTags",
    "set_category": "setCategory",
    "force_start": "setForceStart",
    "upload_limit": "setUploadLimit",
    "download_limit": "setDownloadLimit",
}


def publish(directory, filename, data):
    """Create a private file atomically; never overwrite an unrelated archive."""
    root = Path(directory)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = root / filename
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            try:
                os.link(temp, target)
            except FileExistsError:
                if target.is_symlink() or not target.is_file() or target.read_bytes() != data:
                    raise ValueError(f"Conflicting archive {target}") from None
        finally:
            temp.unlink()


def satisfied(item, opts):
    name = opts["action"]
    if name == "add_tag":
        return set(opts["tags"]) <= set(item.tags)
    if name == "remove_tag":
        return not set(opts["tags"]).intersection(item.tags)
    if name == "set_category":
        return opts["category"] == next(iter(item.category), "")
    if name in ("download_limit", "upload_limit"):
        current = getattr(item, name, None)
        return current is not None and max(0, current) == quantity(opts["limit"], "speed")[0] * 1024
    if name == "force_start":
        return getattr(item, name, False)
    if name in ("start", "stop"):
        return item.state.startswith(("paused", "stopped")) == (name == "stop")
    return False


def perform(client, item, opts):
    name = opts["action"]
    key = item.hash
    if name == "relocate":
        client.post("torrents/setLocation", hashes=key, location=path(opts["destination"]))
        return
    if name in ("save_metadata", "export_torrent"):
        if not re.fullmatch("[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", key):
            raise ValueError("Invalid hash for archive")
        directory = path(opts["destination"])
        if name == "save_metadata":
            payload = {
                field: getattr(item, field)
                for field in ("hash", "name", "size", "category", "tags", "create_time", "completion_on")
            }
            publish(directory, key + ".json", json.dumps(payload, ensure_ascii=False).encode())
            return
        content = client.get("torrents/export", hash=key).content
        if not content.startswith(b"d") or not content.endswith(b"e") or b"4:infod" not in content:
            raise ValueError("Invalid torrent export")
        meta = bencodepy.decode(content)
        info = bencodepy.encode(meta[b"info"])
        if bencodepy.encode(meta) != content:
            raise ValueError("Malformed torrent export")
        expected = hashlib.sha1(info).hexdigest()
        if meta[b"info"].get(b"meta version") == 2:
            v2 = hashlib.sha256(info).hexdigest()
            if len(key) == 64 or b"pieces" not in meta[b"info"]:
                expected = v2[: len(key)]
        if key.lower() != expected:
            raise ValueError("Export does not match requested torrent")
        publish(directory, key + ".torrent", content)
        return
    data = {"hashes": key}
    if "tags" in opts:
        data["tags"] = ",".join(opts["tags"])
    if "category" in opts:
        data["category"] = opts["category"]
    if name == "force_start":
        data["value"] = "true"
    if "limit" in opts:
        data["limit"] = int(quantity(opts["limit"], "speed")[0] * 1024)
    client.post("torrents/" + METHODS[name], **data)
