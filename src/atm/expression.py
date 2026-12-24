"""Compile structured and text predicates to the same typed, read-only nodes."""

import ast
import json
import math
import operator
import re
from dataclasses import dataclass

from .vocabulary import (
    LOGIC,
    MATCH,
    OPTIONS,
    QUANTITY,
    RANGE,
    STATUS,
    flag,
    fold,
    quantity,
    strings,
    vocabulary,
)

COMPARISON = {
    "<": operator.lt,
    ">": operator.gt,
    "=": operator.eq,
    "<=": operator.le,
    ">=": operator.ge,
    "!=": operator.ne,
}
ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}


def calculate(op, a, b):
    if a is None or b is None or (op == "/" and b == 0):
        return None
    try:
        result = ARITHMETIC[op](a, b)
        return result if math.isfinite(result) else None
    except OverflowError:
        return None


@dataclass(frozen=True)
class Expr:
    text: str
    kind: str
    read: object
    fields: frozenset = frozenset()
    children: tuple = ()

    def explain(self, item, ctx):
        if self.children:
            return [test for child in self.children for test in child.explain(item, ctx)]
        return [{"test": self.text, "matched": self(item, ctx)}]

    def __call__(self, torrent, context):
        return self.read(torrent, context)


def counter_value(t, key, ctx):
    if key in ("downloaded", "uploaded"):
        return getattr(t, key) / 2**30
    if key == "create_time":
        return ctx["now"] - t.create_time
    if key == "completion_age":
        stamp = getattr(t, "completion_on", -1)
        return max(0, ctx["now"] - stamp) if stamp and stamp > 0 else None
    if key == "progress":
        return round(t.progress * 100, 12)
    if key in ("average_download_speed", "average_upload_speed"):
        value = getattr(t, key, None)
        return value / 1024 if value is not None else None
    if key in ("ratio", "last_activity", "downloading_time", "seeding_time", "leecher", "seeder"):
        return getattr(t, key, None)
    if key == "size":
        return t.size / 2**30
    if key == "upload_ratio":
        return t.uploaded / t.size if t.size > 0 else None
    if key in ("download_speed", "upload_speed", "connected_leecher", "connected_seeder"):
        if t.status.name not in ("Downloading", "Uploading"):
            return None
        if key == "download_speed" and t.status.name != "Downloading":
            return None
        value = getattr(t, key)
        return value / 1024 if key.endswith("_speed") else value
    if key in ("download_session", "upload_session", "remaining_size"):
        value = getattr(t, key, None)
        return value / 2**30 if value is not None and value >= 0 else None
    if key in ("rpm", "session_rpm", "availability"):
        value = getattr(t, key, None)
        return value if value is not None and value >= 0 else None
    if key == "connections":
        return t.connected_seeder + t.connected_leecher
    if key == "swarm_ratio":
        return t.leecher / max(1, t.seeder)
    if key == "connected_swarm_ratio":
        return t.connected_leecher / max(1, t.connected_seeder)
    if key == "active_time":
        return t.downloading_time + t.seeding_time
    return getattr(t, "rolling", {}).get(key)


def literal(raw):
    value, kind = quantity(raw)
    return Expr(str(raw).strip(), kind, lambda t, c: value)


def binary(a, op, b):
    text = f"({a.text} {op} {b.text})"
    fields = a.fields | b.fields
    if op in ("and", "or"):
        if a.kind != "bool" or b.kind != "bool":
            raise ValueError(f"Expected two predicates: {text}")

        def logic(t, c):
            left = a(t, c)
            if left is (op == "or"):
                return left
            right = b(t, c)
            if right is (op == "or"):
                return right
            return None if left is None or right is None else op == "and"

        return Expr(text, "bool", logic, fields, (a, b))
    if "bool" in (a.kind, b.kind):
        raise ValueError(f"Expected numbers: {text}")
    factor = 1
    if op in COMPARISON or op in ("+", "-"):
        if a.kind and b.kind and a.kind != b.kind:
            raise ValueError(f"Units differ in {text}: {a.kind} vs {b.kind}")
        kind = a.kind or b.kind
    elif op == "*" and None not in (a.kind, b.kind) and "number" not in (a.kind, b.kind):
        raise ValueError(f"Multiply by a scalar: {text}")
    elif op == "/":
        if not b.fields and b(None, {}) == 0:
            raise ValueError("Division by zero")
        if b.kind in (None, "number"):
            kind = a.kind
        elif a.kind == "size" and b.kind in ("duration", "speed"):
            factor = 2**20  # GiB to KiB
            kind = "speed" if b.kind == "duration" else "duration"
        elif a.kind == b.kind:
            kind = "number"
        else:
            raise ValueError(f"Divide like units or by a scalar: {text}")
    else:
        kind = b.kind if a.kind in ("number", None) else a.kind
    if op in COMPARISON:
        if not fields:
            raise ValueError("A comparison needs a counter")

        def compare(t, c):
            x, y = a(t, c), b(t, c)
            if x is None or y is None or math.isnan(x) or math.isnan(y):
                return None
            return COMPARISON[op](x, y)

        return Expr(text, "bool", compare, fields)

    def arithmetic(t, c):
        value = calculate(op, a(t, c), b(t, c))
        return calculate("*", value, factor) if factor != 1 else value

    if not fields and arithmetic(None, {}) is None:
        raise ValueError(f"Invalid arithmetic: {text}")
    return Expr(text, kind, arithmetic, fields)


def combine(parts, mode):
    if not parts:
        raise ValueError("Empty filter group")
    result = parts[0]
    for part in parts[1:]:
        result = binary(result, "and" if mode == "all" else "or", part)
    return result


def status(t, key):
    if key == "stopped":
        return t.status.name in ("Stopped", "Paused")
    if key == "normal_downloading":
        return getattr(t, "state", "") in ("downloading", "stalledDL")
    if key in ("completed", "seeding"):
        return t.progress == 1 and (key == "completed" or t.status.name == "Uploading")
    if key.startswith("stalled"):
        return t.stalled and t.status.name == ("Uploading" if key == "stalled_up" else "Downloading")
    return fold(t.status.name) == fold(key)


def matcher(key, raw):
    opts = OPTIONS.mapping(raw) if isinstance(raw, dict) else {"include": raw}
    if not (opts.keys() - {"ignore_case"}):
        raise ValueError(f"Empty {key} filter")
    if "include_uncategorized" in opts and key != "category":
        raise ValueError("include_uncategorized is only valid for category")
    for field in ("include", "exclude"):
        if field in opts:
            opts[field] = strings(opts[field])
    if key == "status":
        if opts.keys() - {"include", "exclude"}:
            raise ValueError("Status accepts include/exclude")
        for field in opts:
            opts[field] = [STATUS.resolve(v) for v in opts[field]]

        def test(t, c):
            return ("include" not in opts or any(status(t, v) for v in opts["include"])) and not any(
                status(t, v) for v in opts.get("exclude", [])
            )
    else:
        ignore = flag(opts.get("ignore_case", False))
        normalize = str.casefold if ignore else str
        uncategorized = flag(opts.get("include_uncategorized", False))
        allow_all = flag(
            opts.get(
                "include_all",
                not any(k in opts for k in ("include", "include_regex", "include_uncategorized")),
            )
        )
        if allow_all and ("include" in opts or "include_regex" in opts):
            raise ValueError("include_all contradicts include/include_regex")
        if not allow_all and not (uncategorized or "include" in opts or "include_regex" in opts):
            raise ValueError(f"No {key} included")

        def matches(field):
            exact = set(map(normalize, opts.get(field, [])))
            patterns = [
                re.compile(p, re.I if ignore else 0)
                for p in (strings(opts[field + "_regex"]) if field + "_regex" in opts else [])
            ]
            return lambda v: normalize(v) in exact or any(p.search(v) for p in patterns)

        include, exclude = matches("include"), matches("exclude")

        def test(t, c):
            values = getattr(t, "tags" if key == "tag" else key, None)
            if values is None:
                return None
            if isinstance(values, str):
                values = [values]
            if key == "category" and not values and "include_uncategorized" in opts:
                return uncategorized
            return (allow_all or any(map(include, values))) and not any(map(exclude, values))

    args = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in opts.items())
    return Expr(f"{key}({args})", "bool", test, frozenset([key]))


PRECEDENCE = {"or": 1, "and": 2, **dict.fromkeys(COMPARISON, 3), "+": 4, "-": 4, "*": 5, "/": 5}
WORD = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*")
STRING = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*" """.strip())
OPS = re.compile(r"<=|>=|!=|[<>+*/=()-]")


class Language:
    def __init__(self, windows, outputs=None):
        self.names, self.kinds = vocabulary(windows)
        self.outputs = outputs or {}
        for key in (*MATCH.entries, "category_matches", "available", "never", "none"):
            self.names.add(key, *MATCH.entries.get(key, ()))

    def counter(self, name):
        return Expr(name, self.kinds[name], lambda t, c: counter_value(t, name, c), frozenset([name]))

    def parse(self, text, predicate=True):
        parser = Parser(self, text)
        result = parser.expression()
        if parser.rest or (result.kind == "bool") != predicate or not result.fields:
            raise ValueError(
                f"Expected {'predicate' if predicate else 'score'} near {parser.rest!r}: {text}"
            )
        return result

    def leaf(self, name, spec):
        if name in MATCH.entries:
            return matcher(name, spec)
        if name not in self.kinds:
            raise ValueError(f"Not a counter: {name}")
        opts = RANGE.mapping(spec) if isinstance(spec, dict) else {"equal": spec}
        ops = {"min": ">=", "max": "<=", "above": ">", "below": "<", "equal": "="}
        return combine([binary(self.counter(name), ops[k], literal(v)) for k, v in opts.items()], "all")

    def filters(self, obj, mode="all"):
        if isinstance(obj, str):
            return self.parse(obj)
        if isinstance(obj, list):
            return combine([self.filters(v) for v in obj], mode)
        if not isinstance(obj, dict) or not obj:
            raise ValueError("Expected a filter")
        if len(obj) == 1:
            key, spec = next(iter(obj.items()))
            if fold(key) in LOGIC.index:
                if not isinstance(spec, list):
                    raise ValueError("all/any needs a list")
                return self.filters(spec, LOGIC.resolve(key))
            return self.leaf(self.names.resolve(key), spec)
        spec = obj.copy()
        keys = [key for key in obj if fold(key) == "filter"]
        if len(keys) != 1:
            raise ValueError("Expected one filter name")
        return self.leaf(self.names.resolve(spec.pop(keys[0])), spec)


class Parser:
    """Precedence climbing. Never evaluate YAML or expression strings as Python."""

    def __init__(self, lang, source):
        if not isinstance(source, str):
            raise ValueError("Expected a text expression")
        self.lang = lang
        self.rest = source.strip()

    def take(self, token):
        if self.rest.startswith(token):
            self.rest = self.rest[len(token) :].lstrip()
            return True
        return False

    def require(self, token):
        if not self.take(token):
            raise ValueError(f"Expected {token!r} near {self.rest!r}")

    def keyword(self, registry):
        # Longest registered spelling; a '-' not consumed here is subtraction.
        first = WORD.match(self.rest)
        if not first:
            raise ValueError(f"Expected keyword near {self.rest!r}")
        end, best = first.end(), None
        while True:
            name = registry.index.get(fold(self.rest[:end]))
            if name:
                best = name, end
            extra = re.match(r"(?:\s+|-)[a-zA-Z0-9_]+", self.rest[end:])
            if not extra:
                break
            end += extra.end()
        if not best:
            registry.resolve(first[0])  # includes spelling suggestion
        name, end = best
        self.rest = self.rest[end:].lstrip()
        return name

    def value(self):
        if self.take("["):
            values = [self.value()]
            while self.take(","):
                values.append(self.value())
            self.require("]")
            return values
        for pattern in (STRING, QUANTITY, WORD):
            match = pattern.match(self.rest)
            if match:
                word = match[0].strip()
                self.rest = self.rest[match.end() :].lstrip()
                if pattern is STRING:
                    return ast.literal_eval(word)
                return {"true": True, "false": False}.get(word.lower(), word)
        raise ValueError(f"Expected an argument near {self.rest!r}")

    def atom(self):
        if self.take("("):
            result = self.expression()
            self.require(")")
            return result
        match = QUANTITY.match(self.rest)
        if match:
            self.rest = self.rest[match.end() :].lstrip()
            return literal(match[0])
        for ref, kind in sorted(self.lang.outputs.items(), key=lambda pair: -len(pair[0])):
            if self.take(ref):
                return Expr(ref, kind, lambda t, c, field=ref: c.get(field), frozenset([ref]))
        name = self.keyword(self.lang.names)
        if name == "category_matches":
            self.require("(")
            pattern = self.value()
            self.require(")")
            return matcher("category", {"include_regex": pattern})
        if name == "available":
            self.require("(")
            arg = self.expression()
            self.require(")")
            if arg.kind == "bool" or not arg.fields:
                raise ValueError("available() needs a numeric measurement")
            return Expr(f"available({arg.text})", "bool", lambda t, c: arg(t, c) is not None, arg.fields)
        if name == "last_activity" and re.match(r"=\s*(?:never|none)\b", self.rest, re.I):
            self.rest = re.sub(r"^=\s*(?:never|none)\b", "", self.rest, flags=re.I).lstrip()
            return Expr(
                "last_activity = never", "bool", lambda t, c: t.last_activity is None, frozenset([name])
            )
        if self.take("("):
            if name in MATCH.entries and self.rest.startswith(("'", '"', "[")):
                args = self.value()
            else:
                args = {}
                while True:
                    key = self.keyword(OPTIONS if name in MATCH.entries else RANGE)
                    if key in args:
                        raise ValueError(f"Duplicate argument {key}")
                    self.require("=")
                    args[key] = self.value()
                    if not self.take(","):
                        break
            self.require(")")
            return self.lang.leaf(name, args)
        if name not in self.lang.kinds:
            raise ValueError(f"Expected arguments to {name}")
        return self.lang.counter(name)

    def expression(self, minimum=1):
        left = self.atom()
        while self.rest:
            match = re.match(r"(?:and|or)\b", self.rest, re.I) or OPS.match(self.rest)
            if not match or PRECEDENCE.get(match[0].lower(), 0) < minimum:
                break
            op = match[0].lower()
            self.take(match[0])
            left = binary(left, op, self.expression(PRECEDENCE[op] + 1))
        return left
