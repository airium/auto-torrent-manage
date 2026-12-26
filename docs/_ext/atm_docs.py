"""Generate searchable MyST tables from the same vocabulary used by ATM."""

from walkthrough import demo_data

from atm import vocabulary as v
from atm.rolling import METRICS, WINDOWS

UNITS = {"duration": "s", "size": "GiB", "speed": "KiB/s", "number": "number", "percent": "%"}
COUNTERS = {
    "Time": {
        "seeding_time": "Accumulated time finished, including partially selected torrents.",
        "downloading_time": "Active time minus time finished.",
        "active_time": "Accumulated downloading and seeding time.",
        "create_time": "Wall time since addition to this client, not the torrent's creation date.",
        "completion_age": "Wall time since completion, including pauses. Unknown until completed.",
        "last_activity": "Time since the last recorded activity. Also accepts = never.",
    },
    "Data and progress": {
        "size": "Selected file size, not space that deletion will recover.",
        "remaining_size": "Selected data still to download.",
        "downloaded": "Cumulative downloaded data.",
        "uploaded": "Cumulative uploaded data.",
        "download_session": "Data downloaded this client session.",
        "upload_session": "Data uploaded this client session.",
        "progress": "Selected download completion. 50 means halfway.",
        "availability": "Distributed copies reported by qBittorrent. Negative means unavailable.",
    },
    "Rates and ratios": {
        "download_speed": "Current download rate while downloading.",
        "upload_speed": "Current upload rate while downloading or uploading.",
        "average_download_speed": "Downloaded bytes divided by active download time.",
        "average_upload_speed": "Uploaded bytes divided by total active time.",
        "ratio": "Client-reported sharing ratio.",
        "upload_ratio": "Uploaded data divided by selected size. Unknown for zero size.",
        "rpm": "Ratio per month. Requires a custom client reporting ratio_per_month.",
        "session_rpm": "Session RPM. Requires a custom client reporting ratio_per_month_session.",
    },
    "Peers": {
        "seeder": "Known seeders. Falls back to connected count if total is unknown.",
        "leecher": "Known incomplete peers, with the same fallback.",
        "connected_seeder": "Seeders connected while downloading or uploading.",
        "connected_leecher": "Incomplete peers connected while downloading or uploading.",
        "connections": "Connected seeders plus connected leechers.",
        "swarm_ratio": "Known leechers divided by known seeders (minimum denominator 1).",
        "connected_swarm_ratio": "Same ratio using connected counts.",
    },
}
ROLLING = {
    "download_speed": "Average download rate in the window.",
    "upload_speed": "Average upload rate in the window.",
    "ratio": "Uploaded / downloaded in the window. Unknown without downloads.",
    "progress_rate": "Change in our progress per second.",
    "seeder_delta": "Change in known seeders. Can be negative.",
    "leecher_delta": "Change in known leechers. Can be negative.",
}

KEYS = {
    "Client": (
        v.CLIENT,
        {
            "client": "Required. Use qbittorrent.",
            "host": "Required. HTTP(S) WebUI address, no embedded credentials.",
            "username": "WebUI login name. Can reference an environment variable.",
            "password": "WebUI password. Prefer an environment variable.",
            "api_key": "Alternative to username and password on compatible clients.",
            "sample_interval": "Shared measurement period. Default 15s.",
            "local_storage": "Absolute directory on the source filesystem.",
            "tasks": "Required. Mapping of task names to task settings.",
            "windows": "History lengths. Default [60s, 120s].",
            "protect": "Removal veto for all tasks, including when its result is unknown.",
        },
    ),
    "Task": (
        v.TASK,
        {
            "interval": "Run repeatedly, starting immediately. Default: client sampling period.",
            "calendar": "Five-field local cron schedule instead of interval.",
            "priority": "Lower goes first within the same group. Default 100.",
            "conditions": "Client or disk checks before selection. Default: no checks.",
            "combine_conditions": "Combine checks with `and` (default) or `or`.",
            "filters": "Torrent criteria. Default all; unconditional destructive tasks need explicit all.",
            "combine_filters": "Combine a list with `and` (default) or `or`.",
            "mode": "live (default) or observe (report only).",
            "sort": "Ordered list of keys, or weighted ranks.",
            "score": "Numeric expression. Highest first unless sorted explicitly.",
            "limits": "Selection caps and stop targets.",
            "actions": "Required. Ordered operations for selected torrents.",
        },
    ),
    "Conditions": (
        v.CONDITION,
        {
            "free_space": "Free space on the runner's local filesystem. Supply path.",
            "torrent_count": "Total torrents on this client.",
            "active_downloads": "Torrents currently downloading at a positive rate.",
            "category_size": "Total selected size for an exact category. Supply category.",
            "download_speed": "Client download rate, not an individual torrent rate.",
            "upload_speed": "Client upload rate.",
        },
    ),
    "Filters": (
        v.MATCH,
        {
            "name": "Torrent name.",
            "save_path": "Client save directory.",
            "tracker": "Tracker URL. Can require an extra request per torrent. Not replayable.",
            "category": "Assigned category. Also accepts include_uncategorized.",
            "tag": "Match individual tags, not the joined tag string.",
            "status": "One or more statuses below. Accepts include and exclude.",
        },
    ),
    "Statuses": (
        v.STATUS,
        {
            "normal_downloading": "Downloading or stalledDL; excludes forced and metadata downloads.",
            "downloading": "Includes forced, stalled and metadata downloads.",
            "uploading": "Uploading, stalledUP or forcedUP.",
            "paused": "Paused or stopped download or upload.",
            "stopped": "Stopped or paused download or upload.",
            "checking": "Checking data or resume data.",
            "queued": "Queued for download or upload.",
            "error": "Error or missing files.",
            "unknown": "Other state, including moving.",
            "stalled_down": "Stalled download.",
            "stalled_up": "Stalled upload.",
            "completed": "Selected files are 100% complete, regardless of current status.",
            "seeding": "100% complete and in an uploading state.",
        },
    ),
    "Limits": (
        v.LIMIT,
        {
            "count": "Maximum number to select.",
            "size": "Maximum combined selected size. Skip torrents that don't fit.",
            "bandwidth": "Cap on the sum of current download rates of selected torrents.",
            "remaining_count": "Stop once at most this many matching torrents remain.",
            "remaining_size": "Stop when remaining matching size is at or below this target.",
            "reclaim": "Stop after covering this allocation. Requires local storage and deletion with data or relocation.",
        },
    ),
    "Actions": (
        v.ACTION,
        {
            "start": "Start selected torrents.",
            "stop": "Stop without removing.",
            "force_start": "Force start selected torrents.",
            "recheck": "Request a data recheck.",
            "reannounce": "Ask qBittorrent to contact trackers again.",
            "add_tag": "Add a tag or list of tags.",
            "remove_tag": "Remove a tag or list of tags.",
            "set_category": "Set a category. Empty string clears it.",
            "download_limit": "Set each torrent's download cap; zero removes the cap.",
            "upload_limit": "Set each torrent's upload cap; zero removes the cap.",
            "export_torrent": "Write the .torrent to destination on the runner. Keep private.",
            "save_metadata": "Save a JSON metadata summary to destination on the runner.",
            "relocate": "Move completed data to an existing directory on another filesystem. Terminal.",
            "remove": "Remove from client. Set delete_data: true to delete files too. Terminal.",
            "remove_with_data": "Delete the torrent and its files. Terminal.",
        },
    ),
}


def check(registry, notes):
    missing = set(registry) ^ set(notes)
    if missing:
        raise ValueError(f"ATM vocabulary and documentation disagree: {sorted(missing)}")


def label(registry, key):
    return " ".join(f"`{s}`" for s in (key, *registry.entries[key]))


def counter_tables():
    names, kinds = v.vocabulary(WINDOWS)
    check(METRICS, ROLLING)
    groups = dict(COUNTERS)
    for window in WINDOWS:
        groups[f"Last {window} seconds · loop only"] = {
            f"{name}_{window}s": description for name, description in ROLLING.items()
        }
    check(names.entries, [key for group in groups.values() for key in group])
    for title, notes in groups.items():
        yield f"## {title}\n\nCounter and aliases | Unit | Meaning\n--- | --- | ---"
        for key, note in notes.items():
            unit = "pp/s" if key.startswith("progress_rate_") else UNITS[kinds[key]]
            yield f"{label(names, key)} | {unit} | {note}"
        yield ""


def key_tables():
    for title, (registry, notes) in KEYS.items():
        check(registry.entries, notes)
        yield f"## {title}\n\nKey and aliases | Meaning\n--- | ---"
        for key in registry.entries:
            yield f"{label(registry, key)} | {notes[key]}"
        yield ""


def generate(app, docname, source):
    if docname == "counters":
        source[0] = source[0].replace("<!-- COUNTERS -->", "\n".join(counter_tables()))
    elif docname == "reference":
        source[0] = source[0].replace("<!-- KEYS -->", "\n".join(key_tables()))
    elif docname == "walkthrough":
        source[0] = source[0].replace("DEMO_JSON", demo_data())


def setup(app):
    app.connect("source-read", generate)
    return {"parallel_read_safe": True}
