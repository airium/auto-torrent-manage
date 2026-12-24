"""Only normalize vocabulary. Identifiers, regexes and literal values are data."""

import difflib
import math
import re

from .rolling import METRICS


def fold(key):
    if not isinstance(key, str) or not key.strip():
        raise ValueError("Expected a nonempty keyword")
    return re.sub(r"[ _-]", "", key.casefold())


class Registry:
    def __init__(self, names=(), **aliases):
        self.index = {}
        self.entries = {}
        for name in names:
            self.add(name)
        for name, alternatives in aliases.items():
            self.add(name, *alternatives.split())

    def add(self, name, *aliases):
        self.entries[name] = aliases
        for word in (name, *aliases):
            if self.index.setdefault(fold(word), name) != name:
                raise ValueError(f"Ambiguous alias: {word}")

    def resolve(self, key):
        k = fold(key)
        if k not in self.index:
            near = difflib.get_close_matches(k, self.index, n=1)
            hint = f"; did you mean {self.index[near[0]]}?" if near else ""
            raise ValueError(f"Unknown keyword {key!r}{hint}")
        return self.index[k]

    def mapping(self, obj):
        if not isinstance(obj, dict):
            raise ValueError("Expected a mapping")
        result = {}
        for key, value in obj.items():
            name = self.resolve(key)
            if name in result:
                raise ValueError(f"Duplicate keyword {name!r} (including aliases)")
            result[name] = value
        return result


CLIENT = Registry(
    "client host username password api_key sample_interval local_storage tasks windows protect".split()
)
TASK = Registry(
    "interval calendar priority conditions filters mode actions score".split(),
    sort="sorts",
    limits="limit",
    combine_conditions="combine_conditions_in conditions_combination",
    combine_filters="combine_filters_in filters_combination",
)
ORDER = Registry(ascending="asc ascend increasing", descending="desc descend decreasing")
LOGIC = Registry(all="and", any="or")
ACTION = Registry(
    "recheck reannounce add_tag remove_tag set_category force_start".split(),
    remove="delete remove_torrent",
    remove_with_data="remove_torrent_with_data",
    relocate="move set_location",
    export_torrent="export_torrent_file export",
    start="resume",
    stop="pause",
    download_limit="set_download_limit",
    upload_limit="set_upload_limit",
    save_metadata="export_metadata",
)
CONDITION = Registry(
    "torrent_count active_downloads category_size".split(),
    free_space="disk_free available_space",
    download_speed="client_download_speed",
    upload_speed="client_upload_speed",
)
LIMIT = Registry("count size reclaim remaining_count remaining_size bandwidth".split())
MATCH = Registry("name save_path tracker".split(), category="categories", tag="tags", status="state")
OPTIONS = Registry(
    "include exclude include_all include_uncategorized include_regex exclude_regex ignore_case".split()
)
RANGE = Registry("min max above below equal".split())
STATUS = Registry(
    "normal_downloading downloading uploading paused stopped checking queued error unknown "
    "stalled_down stalled_up completed".split(),
    seeding="finished",
)
COUNTER = Registry()
# Bare literals use GiB, KiB/s, seconds and percent.
KINDS = {}
DESCRIPTIONS = {}


def counter(name, kind, aliases="", description=""):
    COUNTER.add(name, *aliases.split())
    KINDS[name] = kind
    DESCRIPTIONS[name] = description or name.replace("_", " ").capitalize()


counter(
    "seeding_time",
    "duration",
    "seed_time seeded_time seeding_duration time_seeding",
    "Accumulated finished time, including partial selections",
)
counter("downloading_time", "duration", "download_time downloading_duration time_downloading")
counter("create_time", "duration", "added_age", "Time since addition to the client")
counter("last_activity", "duration", "inactive_time", "Time since last activity")
counter("completion_age", "duration", "completed_age", "Wall time since completion")
counter("active_time", "duration")
counter("size", "size", "selected_size")
counter("remaining_size", "size", "amount_left")
counter("downloaded", "size", "download downloaded_bytes")
counter("uploaded", "size", "upload uploaded_bytes")
counter("download_session", "size", "downloaded_session")
counter("upload_session", "size", "uploaded_session")
counter("download_speed", "speed", "dl_speed down_speed")
counter("upload_speed", "speed", "ul_speed up_speed")
counter("average_download_speed", "speed", "avg_dl_speed avg_down_speed avg_download_speed")
counter("average_upload_speed", "speed", "avg_ul_speed avg_up_speed avg_upload_speed")
counter("seeder", "number", "seeders seeds total_seeds total_seeders", "Known seeders")
counter("leecher", "number", "leechers total_leechers", "Known incomplete peers")
counter("connected_seeder", "number", "connected_seeds connected_seeders")
counter("connected_leecher", "number", "connected_leechers")
counter("rpm", "number", "ratio_per_month", "Ratio per month (custom qBittorrent)")
counter("session_rpm", "number", "ratio_per_month_session")
for key in (
    "connections",
    "ratio",
    "upload_ratio",
    "availability",
    "swarm_ratio",
    "connected_swarm_ratio",
    "progress",
):
    counter(key, "percent" if key == "progress" else "number")


# Windows are identified by their duration in seconds, independent of task frequency.
def vocabulary(windows):
    names = Registry()
    kinds = KINDS.copy()
    for key, aliases in COUNTER.entries.items():
        names.add(key, *aliases)
    for seconds in windows:
        for metric in METRICS:
            suffix = f"_{seconds}s"
            key = metric + suffix
            names.add(key, *(a + suffix for a in COUNTER.entries.get(metric, ())))
            kinds[key] = "speed" if metric.endswith("_speed") else "number"
    return names, kinds


UNITS = {
    "s": ("duration", 1),
    "m": ("duration", 60),
    "h": ("duration", 3600),
    "d": ("duration", 86400),
    "w": ("duration", 604800),
    "%": ("percent", 1),
}
for power, prefix in enumerate(("", "ki", "mi", "gi", "ti")):
    UNITS[prefix + "b"] = ("size", 1024**power / 2**30)
    UNITS[prefix + "b/s"] = ("speed", 1024**power / 1024)

NUMBER = r"(?:\d+(?:\.\d+)?|\.\d+)"
QUANTITY = re.compile(rf"({NUMBER})\s*((?:[KMGT]i)?B(?:/s)?|[smhdw%])?", re.I)


def quantity(raw, expected=None):
    match = QUANTITY.fullmatch(str(raw).strip())
    if not match:
        raise ValueError(f"Expected a nonnegative {expected or 'quantity'}, got {raw!r}")
    kind, factor = UNITS.get((match[2] or "").lower(), (None, 1))
    value = float(match[1]) * factor
    if not math.isfinite(value) or (kind and expected and kind != expected):
        raise ValueError(f"Invalid {expected or 'quantity'}: {raw!r}")
    return value, kind


def whole(raw, kind="duration", minimum=1):
    value, _ = quantity(raw, kind)
    if not value.is_integer() or not minimum <= value <= 2**63 - 1:
        raise ValueError(f"Expected a whole {kind} >= {minimum}: {raw!r}")
    return int(value)


def flag(value):
    if type(value) is not bool:
        raise ValueError("Expected true or false")
    return value


def strings(value):
    items = value if isinstance(value, list) else [value]
    if not items or not all(isinstance(v, str) and v.strip() for v in items):
        raise ValueError("Expected one or more nonempty strings")
    return items
