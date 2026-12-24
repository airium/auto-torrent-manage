"""Pure policy evaluation. The caller supplies filesystem facts and revalidation."""

import math
from dataclasses import dataclass, field

from .expression import counter_value
from .storage import completed

GIB = 1 << 30


def inputs(rule, torrents, facts, credit):
    ctx = {"now": facts["now"]}
    tests = []
    for gate in rule.gates:
        prefix = gate.name + "."
        if gate.path:
            if gate.path not in facts["disks"]:
                return None
            free, total = facts["disks"][gate.path]
            value = (free + credit) / GIB
            ctx[prefix + "total"] = total / GIB
            ctx[prefix + "free"] = value
        elif gate.key == "torrent_count":
            value = len(torrents)
        elif gate.key == "active_downloads":
            value = sum(t.download_speed > 0 for t in torrents)
        elif gate.key == "category_size":
            value = sum(t.size for t in torrents if gate.category in t.category) / GIB
        else:
            value = facts[gate.key] / 1024
        diff = gate.threshold - value
        tests.append(diff > 0 if gate.below else diff < 0)
        ctx[prefix + "value"] = value
        ctx[prefix + "threshold"] = gate.threshold
        ctx[prefix + "deficit"] = max(0, diff)
        ctx[prefix + "excess"] = max(0, -diff)
        if gate.alias:
            ctx[gate.alias] = max(0, diff if gate.below else -diff)
    if tests and not (all if rule.logic == "all" else any)(tests):
        return None
    return ctx


@dataclass
class Selection:
    torrent: object
    score: float = None
    keys: dict = field(default_factory=dict)
    allocated: int = 0


class Planner:
    def __init__(self, policy, explain=None):
        self.policy = policy
        self.explain = explain
        self.claimed = set()
        self.credit = 0
        self.moving = False
        self.report = []

    def note(self, rule, item, reason, ctx):
        if self.explain is None:
            return
        if item and self.explain not in ("*", item.hash, item.name):
            return
        row = dict(task=rule.name, result=reason)
        if item:
            row.update(hash=item.hash, name=item.name)
            row["values"] = {
                k: counter_value(item, k, ctx)
                for k in rule.fields
                if k not in ("tracker", "category", "tag", "status", "save_path", "name")
            }
            row["values"].update(category=item.category, status=item.state, tags=item.tags)
        if rule.where:
            row["filter"] = rule.where.text
            if item:
                row["tests"] = rule.where.explain(item, ctx)
        row["conditions"] = {k: v for k, v in ctx.items() if k != "now"}
        self.report.append(row)

    def eligible(self, rule, item, ctx):
        if not rule.observe and item.hash in self.claimed:
            return "claimed by earlier task"
        if rule.remove and self.policy.protect and self.policy.protect(item, ctx) is not False:
            return "protected or protection unknown"
        if rule.remove and item.state in ("checkingDL", "checkingUP", "checkingResumeData", "moving"):
            return "busy"
        if (rule.move or (rule.remove and rule.pressure)) and not completed(item):
            return "not completed"
        if rule.where:
            result = rule.where(item, ctx)
            if result is not True:
                return "filter unavailable" if result is None else "filter false"
        return None

    def rank(self, rule, items, ctx):
        ranked = []
        for item in items:
            reason = self.eligible(rule, item, ctx)
            if reason:
                self.note(rule, item, reason, ctx)
                continue
            row = Selection(item)
            if rule.score:
                row.score = rule.score(item, ctx)
            for key, _ in rule.sort:
                row.keys[key] = row.score if key == "score" else counter_value(item, key, ctx)
            if any(v is None or not math.isfinite(v) for v in row.keys.values()):
                self.note(rule, item, "sort value unavailable", ctx)
                continue
            ranked.append(row)
        ranked.sort(key=lambda row: row.torrent.hash)
        if rule.weights:
            # Unit-independent ranks: each distinct best value contributes its
            # full weight, the worst zero. Equal values always tie.
            for row in ranked:
                row.score = 0
            for key, direction in rule.sort:
                values = sorted({r.keys[key] for r in ranked}, reverse=direction == "ascending")
                ranks = {v: i / max(1, len(values) - 1) for i, v in enumerate(values)}
                for row in ranked:
                    row.score += rule.weights[key] * ranks[row.keys[key]]
            ranked.sort(key=lambda row: row.score, reverse=True)
        else:
            for key, direction in reversed(rule.sort):
                ranked.sort(key=lambda row: row.keys[key], reverse=direction == "descending")
        return ranked

    def select(self, rule, items, facts, refresh, inspect):
        ctx = inputs(rule, items, facts, 0 if rule.observe else self.credit)
        if ctx is None:
            self.note(rule, None, "conditions not met", {})
            return []
        if rule.move and ((self.moving and not rule.observe) or any(t.state == "moving" for t in items)):
            self.note(rule, None, "move pending", ctx)
            return []
        ranked = self.rank(rule, items, ctx)
        if not ranked:
            return []
        limits = {k: ctx[v] if isinstance(v, str) else v for k, v in rule.limits.items()}
        count = limits.get("count", math.inf)
        target = limits.get("reclaim", math.inf) * GIB
        budget = limits.get("size", math.inf) * GIB
        bandwidth = limits.get("bandwidth", math.inf) * 1024
        keep = limits.get("remaining_count", -1)
        remaining = sum(row.torrent.size for row in ranked)
        keep_size = limits.get("remaining_size", -1) * GIB
        if count == 0 or target == 0:
            return []
        selected = []
        reclaimed = 0
        for row in refresh(rule, ranked):
            item = row.torrent
            if (
                len(selected) >= count
                or reclaimed >= target
                or (remaining <= keep_size or len(ranked) - len(selected) <= keep)
            ):
                self.note(rule, item, "target reached", ctx)
                break
            if item.size > budget or item.download_speed > bandwidth:
                self.note(rule, item, "over budget", ctx)
                continue
            reason = self.eligible(rule, item, ctx)
            if reason:
                self.note(rule, item, "changed: " + reason, ctx)
                continue
            size = inspect(rule, item)
            if size is None or ("reclaim" in limits and not size):
                self.note(rule, item, "unsafe or unavailable storage", ctx)
                continue
            row.allocated = size
            selected.append(row)
            reclaimed += size
            budget -= item.size
            bandwidth -= item.download_speed
            remaining -= item.size
            self.note(rule, item, "selected", ctx)
            if rule.move:
                break
        if not rule.observe:
            self.claimed.update(row.torrent.hash for row in selected)
            self.moving |= bool(rule.move and selected)
        return selected
