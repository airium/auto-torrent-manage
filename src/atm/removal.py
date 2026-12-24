"""Verify both membership and asynchronous data removal before reclaiming more space."""

import logging
import os
import time

from .qbittorrent import APIError

log = logging.getLogger(__name__)


def remove(api, storage, batch, delete_data, audit):
    hashes = list(batch)
    marker = None
    if delete_data:
        warnings = api.warnings()
        marker = max((entry["id"] for entry in warnings), default=-1)
    for t in batch.values():
        audit.record(t, "remove", "requested", delete_data=delete_data)
    try:
        remaining = api.remove(hashes, delete_data)
    except (APIError, OSError, KeyError, ValueError):
        for t in batch.values():
            audit.record(t, "remove", "unconfirmed", delete_data=delete_data)
        raise
    for key, t in batch.items():
        audit.record(
            t, "remove", "failed" if key in remaining else "client_removed", delete_data=delete_data
        )
    removed = batch.keys() - remaining
    if not delete_data or not removed:
        return not remaining

    paths = storage.visible_files if storage else {}
    pending = {key for key in removed if paths.get(key)}
    deadline = time.monotonic() + 30
    while pending:
        pending = {k for k in pending if any(os.path.lexists(p) for p in paths[k])}
        if not pending or time.monotonic() >= deadline:
            break
        time.sleep(1)
    if not storage:
        # Give remote qBittorrent time to report filesystem errors.
        time.sleep(3)
    messages = [entry.get("message", "") for entry in api.warnings(marker)]
    ok = not remaining
    for key in removed:
        t = batch[key]
        if key in pending or (not paths.get(key) and any(t.name in m for m in messages)):
            ok = False
            result = "check_failed"
            log.error("Could not confirm data removal for %s", key)
        else:
            result = "files_gone" if paths.get(key) else "unverified"
        audit.record(t, "data_check", result)
    return ok
