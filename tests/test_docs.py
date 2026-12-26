"""Keep the examples readers copy in sync with the policy compiler and planner."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from atm.config import Policy, PolicyLoader, load
from atm.planner import GIB, Planner
from atm.qbittorrent import TorrentStatus
from atm.vocabulary import CLIENT, TASK

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
EXAMPLES = ROOT / "examples"


def snippets():
    for path in (ROOT / "README.md", *sorted(DOCS.rglob("*.md"))):
        for number, snippet in enumerate(
            re.findall(r"^```ya?ml\n(.*?)^```", path.read_text(), re.M | re.S)
        ):
            yield pytest.param(snippet, id=f"{path.name}:{number + 1}")


@pytest.mark.parametrize("snippet", list(snippets()))
def test_documented_yaml(snippet):
    block = yaml.load(snippet, Loader=PolicyLoader)
    client = dict(client="qbittorrent", host="http://localhost", local_storage="/ssd")
    if block.keys() <= TASK.entries.keys():
        # Fragments appear under one task and can refer to the disk check.
        task = {"actions": ["stop"]} | block
        if "ssd.deficit" in snippet:
            task["conditions"] = [{"free_space": {"path": "/ssd", "name": "ssd", "below": "50GiB"}}]
            task["actions"] = ["remove_with_data"]
        Policy("example", {**client, "tasks": {"demo": task}})
    elif block.keys() <= CLIENT.entries.keys():
        Policy("example", {**client, "tasks": {"demo": {"actions": ["stop"]}}, **block})
    else:
        for name, config in block.items():
            Policy(name, config)


def test_walkthrough(monkeypatch):
    monkeypatch.syspath_prepend(str(DOCS / "_ext"))
    from walkthrough import choose, demo_data

    plans = json.loads(demo_data())["plans"]
    assert choose(load(EXAMPLES / "reclaim.yml")[0], 10) == ["D", "E"]
    assert plans["desc/reclaim/disposable"]["picks"][10] == ["D", "E"]
    assert plans["desc/size/disposable"]["picks"][10] == ["D"]
    assert plans["asc/reclaim/disposable"]["picks"][10] == ["A"]
    assert plans["desc/reclaim/all"]["picks"][10] == ["B"]
    assert all(not plan["picks"][0] for plan in plans.values())


@pytest.mark.parametrize(
    ("recipe", "task", "fields", "expected"),
    [
        ("first-task", "mark_old", {"seeding_time": 8 * 86400}, True),
        ("first-task", "mark_old", {"seeding_time": 6 * 86400}, False),
        ("efficiency", "review", {"rolling": {"download_speed_60s": 30720, "ratio_60s": 0.1}}, True),
        ("efficiency", "review", {"rolling": {"download_speed_60s": 30720, "ratio_60s": 0.4}}, False),
        ("efficiency", "review", {"rolling": {}}, False),
        ("bandwidth", "slow_lane", {"category": ["background"]}, True),
        ("bandwidth", "restore", {"category": ["background"]}, False),
        ("retention", "oversize", {"size": 901 * GIB}, True),
    ],
)
def test_recipe(recipe, task, fields, expected):
    policy = load(EXAMPLES / f"{recipe}.yml")[0]
    row = SimpleNamespace(
        **(
            {
                "name": "example",
                "hash": "a",
                "category": ["disposable"],
                "state": "downloading",
                "status": TorrentStatus.Downloading,
                "size": 10 * GIB,
                "downloaded": 3 * GIB,
                "download_speed": 30 << 20,
            }
            | fields
        )
    )
    rule = next(r for r in policy.rules if r.name == task)
    facts = {"now": 0, "download_speed": 90 << 20}
    selected = Planner(policy).select(rule, [row], facts, lambda _, rows: rows, lambda *_: 0)
    assert bool(selected) == expected
