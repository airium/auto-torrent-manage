"""Precompute the interactive example with ATM. The browser only looks up results."""

import json
from itertools import product
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import yaml

from atm.config import Policy
from atm.planner import GIB, Planner

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/reclaim.yml"
# name, category, days seeded (None = downloading), size and reclaimable GiB
ROWS = [
    ("A", "disposable", 3, 12),
    ("B", "keep", 30, 40),
    ("C", "disposable", None, 5),
    ("D", "disposable", 12, 6),
    ("E", "disposable", 8, 7),
]


def sample():
    return [
        SimpleNamespace(
            hash=name,
            name=name,
            category=[category],
            seeding_time=(days or 0) * 86400,
            progress=1 if days else 0.5,
            state="stalledUP" if days else "downloading",
            size=size * GIB,
            download_speed=0,
        )
        for name, category, days, size in ROWS
    ]


def choose(policy, deficit):
    target = policy.rules[0].gates[0].threshold
    facts = {"now": 0, "disks": {"/ssd": ((target - deficit) * GIB, 100 * GIB)}}
    rows = Planner(policy).select(
        policy.rules[0], sample(), facts, lambda _, ranked: ranked, lambda _, item: item.size
    )
    return [row.torrent.name for row in rows]


def demo_data():
    template = EXAMPLE.read_text()
    plans = {}
    for sort, limit, category in product(("asc", "desc"), ("size", "reclaim"), ("all", "disposable")):
        text = template.replace("seeding_time: desc", f"seeding_time: {sort}").replace(
            "reclaim: ssd.deficit", f"{limit}: ssd.deficit"
        )
        if category == "all":
            text = text.replace(' and category("disposable")', "")
        # Only the gap matters; a 100 GiB threshold covers the whole slider range.
        policy = Policy("home", yaml.safe_load(text.replace("50GiB", "100GiB"))["home"])
        plans[f"{sort}/{limit}/{category}"] = {
            "task": dedent(text.split("  tasks:\n", 1)[1]),
            "picks": [choose(policy, n) for n in range(101)],
        }
    return json.dumps({"rows": ROWS, "plans": plans}, separators=(",", ":")).replace("<", "\\u003c")
