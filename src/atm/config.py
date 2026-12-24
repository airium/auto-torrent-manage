"""Compile a complete configuration before opening any connection."""

import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from croniter import croniter

from .expression import Language
from .vocabulary import (
    ACTION,
    CLIENT,
    CONDITION,
    LIMIT,
    LOGIC,
    ORDER,
    TASK,
    Registry,
    flag,
    fold,
    quantity,
    strings,
    whole,
)


def sequence(obj):
    return obj if isinstance(obj, list) else [obj]


def named(obj, where):
    if not isinstance(obj, dict) or not obj:
        raise ValueError(f"Expected named {where}")
    for name, value in obj.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Invalid {where} name")
        yield name, value


def split(spec, label, registry):
    """Both {action: add_tag, tags: [...]} and {add_tag: [...]}."""
    if isinstance(spec, str):
        return registry.resolve(spec), {}
    if not isinstance(spec, dict):
        raise ValueError(f"Expected a {label}")
    options = spec.copy()
    for key in spec:
        if fold(key) == label:
            return registry.resolve(options.pop(key)), options
    if len(spec) != 1:
        raise ValueError(f"Expected exactly one {label}")
    key, value = next(iter(spec.items()))
    return registry.resolve(key), value


def options(raw, keys=(), shorthand=None, **aliases):
    if shorthand and not isinstance(raw, dict):
        raw = {shorthand: raw}
    return Registry(keys, **aliases).mapping(raw)


def required(opts, key):
    if key not in opts:
        raise ValueError(f"Missing {key}")
    return opts[key]


def path(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a directory")
    expanded = Path(value).expanduser()
    if not expanded.is_absolute() or ".." in expanded.parts:
        raise ValueError("Expected an absolute directory or ~/path")
    return str(expanded)


def action(spec):
    name, raw = split(spec, "action", ACTION)
    if name in ("remove", "remove_with_data"):
        opts = options(raw, delete_data="remove_data") if name == "remove" else options(raw)
        opts["delete_data"] = flag(opts.get("delete_data", name == "remove_with_data"))
        name = "remove"
    elif name in ("add_tag", "remove_tag"):
        opts = options(raw, shorthand="tags", tags="tag")
        opts["tags"] = strings(required(opts, "tags"))
        if any("," in tag for tag in opts["tags"]):
            raise ValueError("Use a list of tags instead of commas")
    elif name == "set_category":
        opts = options(raw, ["category"], "category")
        if not isinstance(required(opts, "category"), str):
            raise ValueError("Expected a category string")
    elif name in ("download_limit", "upload_limit"):
        opts = options(raw, ["limit"], "limit")
        speed = quantity(required(opts, "limit"), "speed")[0] * 1024
        if not speed.is_integer() or speed > 2**63 - 1:
            raise ValueError("Invalid byte rate")
    elif name in ("export_torrent", "save_metadata", "relocate"):
        keys = [] if name == "relocate" else ["on_error"]
        opts = options(raw, keys, "destination", destination="dst_dir")
        path(required(opts, "destination"))
        if "on_error" in opts:
            opts["on_error"] = Registry(["stop", "continue"]).resolve(opts["on_error"])
    else:
        opts = options(raw)
    return {"action": name, **opts}


class Gate:
    def __init__(self, spec, outputs):
        key, raw = split(spec, "condition", CONDITION)
        self.key = key
        keys = ["name", "above", "below", "min", "max", "return"]
        if key == "free_space":
            keys.append("path")
        if key == "category_size":
            keys.append("category")
        opts = options(raw, keys)
        self.name = opts.get("name", key)
        self.alias = opts.get("return")
        threshold = set(opts) & {"above", "below", "min", "max"}
        if len(threshold) != 1:
            raise ValueError(f"{key} needs one threshold")
        op = threshold.pop()
        self.below = op in ("below", "min")
        self.kind = (
            "size"
            if key in ("free_space", "category_size")
            else "speed"
            if key.endswith("_speed")
            else "number"
        )
        self.threshold = quantity(opts[op], self.kind)[0]
        self.path = path(required(opts, "path")) if key == "free_space" else None
        self.category = required(opts, "category") if key == "category_size" else None
        if key == "category_size" and not isinstance(self.category, str):
            raise ValueError("Expected a category name")
        if not isinstance(self.name, str) or not re.fullmatch(r"[a-zA-Z][\w-]*", self.name):
            raise ValueError("Expected a condition identifier")
        for suffix in ["value", "threshold", "deficit", "excess"] + (
            ["free", "total"] if self.path else []
        ):
            field = self.name + "." + suffix
            if field in outputs:
                raise ValueError(f"Duplicate output {field}")
            outputs[field] = self.kind
        if "return" in opts:
            if (
                not isinstance(self.alias, str)
                or not re.fullmatch(r"[a-zA-Z][\w-]*", self.alias)
                or self.alias in outputs
            ):
                raise ValueError("Invalid or duplicate return name")
            outputs[self.alias] = self.kind
        self.config = {"condition": key, **opts}


class Rule:
    def __init__(self, name, raw, client):
        self.name = name
        cfg = self.config = TASK.mapping(raw)
        if "calendar" in cfg:
            cron = cfg["calendar"]
            if (
                "interval" in cfg
                or not isinstance(cron, str)
                or len(cron.split()) != 5
                or not croniter.is_valid(cron)
            ):
                raise ValueError("Use either interval or a five-field calendar")
            croniter(cron).get_next()
            self.interval = None
        else:
            self.interval = whole(cfg.get("interval", client.sample))
        self.priority = whole(cfg.get("priority", 100), "number", 0)
        cfg["mode"] = Registry(["live", "observe"]).resolve(cfg.get("mode", "live"))
        self.observe = cfg["mode"] == "observe"
        outputs = {}
        self.gates = [Gate(item, outputs) for item in sequence(cfg.get("conditions", []))]
        if self.gates:
            cfg["conditions"] = [g.config for g in self.gates]
        self.logic = LOGIC.resolve(cfg.get("combine_conditions", "and"))
        if "combine_conditions" in cfg:
            cfg["combine_conditions"] = self.logic
        lang = Language(client.windows, outputs)
        for ref in outputs:
            if fold(ref) in lang.names.index or fold(ref) in ("and", "or"):
                raise ValueError(f"Condition output shadows a counter: {ref}")
        mode = LOGIC.resolve(cfg.pop("combine_filters", "and"))
        self.where = None
        if isinstance(cfg.get("filters"), str) and fold(cfg["filters"]) == "all":
            cfg["filters"] = "all"
        if "filters" in cfg and cfg["filters"] != "all":
            self.where = lang.filters(cfg["filters"], mode)
            cfg["filters"] = self.where.text
        self.score = lang.parse(cfg["score"], False) if "score" in cfg else None
        if self.score:
            cfg["score"] = self.score.text
        self.sort = []
        self.weights = {}
        for spec in sequence(cfg.get("sort", [])):
            if not isinstance(spec, dict):
                raise ValueError("Expected sort: [{seeding_time: desc}]")
            weight = None
            if len(spec) == 1 and fold(next(iter(spec))) != "sort":
                key, order = next(iter(spec.items()))
            else:
                opts = options(spec, ["sort", "order", "weight"])
                if "weight" in opts:
                    weight = quantity(opts["weight"], "number")[0]
                    if not weight:
                        raise ValueError("Weights must be positive")
                key, order = required(opts, "sort"), required(opts, "order")
            if fold(key) == "score":
                if not self.score:
                    raise ValueError("Sorting by score needs a score expression")
                key = "score"
            else:
                key = lang.names.resolve(key)
                if key not in lang.kinds:
                    raise ValueError(f"Cannot sort by {key}")
            if key in dict(self.sort):
                raise ValueError(f"Duplicate sort key: {key}")
            if weight is not None:
                self.weights[key] = weight
            self.sort.append((key, ORDER.resolve(order)))
        if self.score and self.sort and "score" not in dict(self.sort):
            raise ValueError("Include score in sort or omit the explicit sort")
        if self.score and not self.sort:
            self.sort.append(("score", "descending"))
        if self.weights:
            if self.score or len(self.weights) != len(self.sort):
                raise ValueError("Use either a score, unweighted sort keys or weights for every key")
            cfg["sort"] = [dict(sort=k, order=v, weight=self.weights[k]) for k, v in self.sort]
        elif self.sort:
            cfg["sort"] = [{k: v} for k, v in self.sort]
        self.limits = {}
        for spec in sequence(cfg.get("limits", [])):
            key, value = split(spec, "limit", LIMIT)
            if isinstance(value, dict):
                opts = options(value, target="max")
                value = required(opts, "target")
            if key in self.limits:
                raise ValueError(f"Duplicate limit {key}")
            kind = "number" if "count" in key else "speed" if key == "bandwidth" else "size"
            if isinstance(value, str) and value in outputs:
                if outputs[value] != kind:
                    raise ValueError(f"Wrong units for {key}")
                self.limits[key] = value
            else:
                self.limits[key] = whole(value, kind, 0) if kind == "number" else quantity(value, kind)[0]
        if self.limits:
            cfg["limits"] = [{k: v} for k, v in self.limits.items()]
        self.actions = [action(a) for a in sequence(required(cfg, "actions"))]
        cfg["actions"] = self.actions
        names = [a["action"] for a in self.actions]
        if not names or len(set(names)) != len(names):
            raise ValueError("Expected nonempty, distinct actions")
        if len(set(names) & {"start", "stop", "force_start"}) > 1:
            raise ValueError("Conflicting lifecycle actions")
        self.remove = "remove" in names
        self.move = "relocate" in names
        if self.move or self.remove:
            if names[-1] not in ("relocate", "remove") or set(names[:-1]) - {
                "export_torrent",
                "save_metadata",
            }:
                raise ValueError("Export/save before removal or relocation; these must be terminal")
            if "filters" not in cfg and not self.gates:
                raise ValueError(
                    "Specify filters (or explicit 'all') for an unconditional destructive task"
                )
        self.data = self.remove and self.actions[-1]["delete_data"]
        if self.data and any(g.path for g in self.gates) and not client.storage:
            raise ValueError("Disk-pressure deletion needs local_storage")
        if (self.move or "reclaim" in self.limits) and not client.storage:
            raise ValueError("Relocation and reclaim require local_storage")
        if "reclaim" in self.limits and not (self.data or self.move):
            raise ValueError("reclaim needs remove with data or relocate")
        if "add_tag" in names and "remove_tag" in names:
            tags = {a["action"]: set(a["tags"]) for a in self.actions if "tags" in a}
            if tags["add_tag"] & tags["remove_tag"]:
                raise ValueError("Cannot add and remove the same tag")
        self.pressure = "reclaim" in self.limits or any(g.path for g in self.gates)
        self.fields = set(self.where.fields if self.where else ())
        if self.score:
            self.fields.update(self.score.fields)
        self.fields.update(k for k, _ in self.sort if k != "score")


class Policy:
    def __init__(self, name, raw):
        self.name = name
        cfg = self.config = CLIENT.mapping(raw)
        cfg["client"] = Registry(qbittorrent="qbt qb").resolve(required(cfg, "client"))
        host = required(cfg, "host")
        if not isinstance(host, str):
            raise ValueError("Expected an HTTP(S) WebUI URL")
        if "$(" not in host:
            url = urlsplit(host)
            if url.scheme not in ("http", "https") or not url.hostname or url.username or url.port == 0:
                raise ValueError("Use an HTTP(S) WebUI address without credentials")
        for key in ("username", "password", "api_key"):
            if key in cfg and not isinstance(cfg[key], str):
                raise ValueError(f"{key} must be a string")
        self.storage = path(cfg["local_storage"]) if "local_storage" in cfg else None
        self.sample = whole(cfg.get("sample_interval", 15))
        self.windows = sorted({whole(w) for w in sequence(cfg.get("windows", [60, 120]))})
        self.protect = None
        if "protect" in cfg:
            self.protect = Language(self.windows).filters(cfg["protect"])
            cfg["protect"] = self.protect.text
        self.rules = []
        for task, spec in named(required(cfg, "tasks"), "tasks"):
            try:
                self.rules.append(Rule(task, spec, self))
            except (ValueError, re.error) as exc:
                raise ValueError(f"{name}/{task}: {exc}") from exc
        cfg["tasks"] = {r.name: r.config for r in self.rules}
        self.rules.sort(key=lambda r: (r.pressure, r.priority))


class PolicyLoader(yaml.SafeLoader):
    """Reject duplicates before YAML can discard a filter or action."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise ValueError(f"Expected a text key at line {key_node.start_mark.line + 1}")
            if key in seen:
                raise ValueError(f"Duplicate key {key!r} at line {key_node.start_mark.line + 1}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def load(filename):
    try:
        with open(filename, encoding="utf8") as stream:
            config = yaml.load(stream, Loader=PolicyLoader)
    except yaml.YAMLError as exc:
        # Do not echo a line that might contain client credentials.
        mark = getattr(exc, "problem_mark", None)
        position = f" at line {mark.line + 1}" if mark else ""
        raise ValueError(f"Invalid YAML in {filename}{position}") from None
    return [Policy(name, raw) for name, raw in named(config, "clients")]
