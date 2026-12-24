from pathlib import Path
from types import SimpleNamespace

import pytest

from atm.cli import main
from atm.config import Policy, load
from atm.expression import Language
from atm.planner import GIB, Planner, inputs
from atm.qbittorrent import TorrentStatus
from atm.runtime import Schedule
from atm.vocabulary import Registry, quantity

ROOT = Path(__file__).resolve().parents[1]
LANG = Language([30, 60, 120])
FACTS = dict(now=1800000000, disks={"/": (40 * GIB, 100 * GIB)}, download_speed=8192, upload_speed=0)


def torrent(name="t", **kw):
    base = dict(
        name=name,
        hash=name,
        category=[],
        size=10 * GIB,
        state="stalledUP",
        tags=[],
        seeding_time=8 * 86400,
        downloading_time=10,
        status=TorrentStatus.Uploading,
        progress=1,
        downloaded=3 * GIB,
        uploaded=GIB,
        average_download_speed=26 << 20,
        download_speed=0,
        upload_speed=0,
        stalled=True,
        seeder=8,
        leecher=3,
        rpm=0.5,
        rolling={"ratio_60s": 0.1, "download_speed_60s": 10000},
    )
    return SimpleNamespace(**dict(base, **kw))


def policy(**kw):
    config = dict(client="qbt", host="http://localhost", tasks={"one": {"actions": ["pause"]}})
    return Policy("server", dict(config, **kw))


def select(planner, rule, torrents, facts=FACTS):
    return planner.select(rule, torrents, facts, lambda r, rows: rows, lambda r, t: t.size)


@pytest.mark.parametrize(
    "word",
    [
        "SeEdingTime",
        "SEEDING-TIME",
        "Seeded time",
        "time_seeding",
        "seed_Time",
        "Seeding Duration",
        "seed-time",
        "SEED TIME",
    ],
)
def test_spellings(word):
    assert LANG.parse(word + " > 7d")(torrent(), FACTS)
    assert LANG.filters({word: {"Above": "7d"}}).text == "(seeding_time > 7d)"


@pytest.mark.parametrize(
    "expression",
    [
        "seeder-leecher = 5",
        "seeding time - downloading time > 6d",
        "downloaded(min=2) AND download-speed-60s(max=20480)",
        "category(include-all=false, include-uncategorized=true) and time-downloading >= 7s",
        'status("completed") and avgDlSpeed > 25MiB/s',
        "2 * (seedTime / 1d) - 6 * RPM = 13",
        "3GiB / size = 0.3",
        "ratio_60s < 1 or available(ratio_30s)",
        "size > 10MiB and 1KiB/s < Average Download Speed",
        "progress = 100%",
        "ratio_120s < 1 or seeds > 1",
    ],
)
def test_grammar_roundtrip(expression):
    node = LANG.parse(expression)
    assert node(torrent(), FACTS) is True
    assert LANG.parse(node.text)(torrent(), FACTS) is True


@pytest.mark.parametrize(
    "expr",
    [
        "seededTime > 2GiB",
        "downloaded > 1s",
        "uploadSpeed + 3s > 9",
        "downloaded/0 > 3",
        "seeders * download_speed > 10GiB",
        "downloaded > 2GB",
        "1 = 1",
        "seeder >",
        "category()",
        "category(include_all=true,include-all=false)",
        "seed(time)>0",
        "size > 1 or 1=1",
        "name(__class__=true)",
        "download_speed_50s > 0",
        "size > 0 and __import__('os')",
        "ratio = 2 = 2",
        "rpm > nan",
    ],
)
def test_invalid_expression(expr):
    with pytest.raises(ValueError):
        LANG.parse(expr)


def test_unknowns_and_literal_data():
    assert LANG.parse("rpm < 1")(torrent(rpm=-1), FACTS) is None
    assert LANG.parse("available(rpm)")(torrent(rpm=-1), FACTS) is False
    assert LANG.parse("uploaded/downloaded != 0")(torrent(downloaded=0), FACTS) is None
    f = LANG.filters({"Any": [{"Category": ["My-Tag"]}, {"tag": {"include_regex": "^keep-"}}]})
    assert not f(torrent(category=["My_Tag"]), FACTS)
    assert not f(torrent(category=["my-tag"]), FACTS)
    assert f(torrent(tags=["keep-A"]), FACTS)
    assert not f(torrent(tags=["KEEP-A"]), FACTS)
    assert f(torrent(category=["My-Tag"]), FACTS)
    assert quantity("2TiB") == (2048, "size")


def test_ambiguity_and_spelling_hints():
    with pytest.raises(ValueError, match="Ambiguous"):
        Registry(alpha="beta", beta="gamma")
    with pytest.raises(ValueError, match="did you mean"):
        LANG.parse("seedingTiem > 5")
    with pytest.raises(ValueError, match="Duplicate"):
        policy(**{"Sample Interval": 10, "sample-interval": 10})


@pytest.mark.parametrize(
    "task",
    [
        {"calendar": "0 0 * * *", "interval": "30s"},
        {"calendar": "..."},
        {"interval": 0},
        {"mode": "maybe"},
        {"Actions": ["start"]},
        {"filters": []},
        {"filters": {"all": []}},
        {"filters": {"seed-time": {"bad": 2}}},
        {"actions": []},
        {"actions": [{"remove": {"delete_data": "yes"}}]},
        {"actions": [{"delete": {"delete_data": True, "remove data": False}}]},
        {"actions": ["remove", {"export": "/tmp"}]},
        {"actions": ["start", "stop"]},
        {"actions": ["delete"]},
        {"sort": [{"rpm": "decsend"}]},
        {"actions": ["pause"], "limits": [{"count": -1}]},
        {"sort": [{"score": "desc"}]},
        {"sort": [{"name": "asc"}]},
        {"limits": [{"size": "unknown.deficit"}]},
        {"limits": [{"reclaim": "1GiB"}]},
        {"conditions": [{"free_space": {"min": 50}}]},
        {"conditions": [{"torrent_count": {"above": 10, "below": 2}}]},
    ],
)
def test_invalid_plan(task):
    with pytest.raises(ValueError):
        policy(tasks={"test": {"actions": ["pause"], **task}})


def test_pressure_aliases_sort_and_overshoot():
    cfg = {
        "Interval": 60,
        "conditions": [{"condition": "free-space", "path": "/", "min": 50, "return": "size-diff"}],
        "combine_conditions_in": "or",
        "filters": [
            {
                "filter": "category",
                "include": ["Disposables", "temp"],
                "include-all": False,
                "include-uncategorized": True,
            }
        ],
        "filters-combination": "and",
        "sorts": [{"Sort": "Seed Time", "order": "descend"}],
        "limits": [{"limit": "reclaim", "max": "size-diff"}],
        "actions": [
            {"action": "export-torrent-file", "dst_dir": "~/archive"},
            {"action": "remove-torrent", "remove_data": True},
        ],
    }
    p = policy(tasks={"Original-ID": cfg}, local_storage="/")
    items = [
        torrent("a", seeding_time=60),
        torrent("b", size=18 * GIB),
        torrent("c", category=["disposables"]),
    ]
    rule = p.rules[0]
    assert rule.name == "Original-ID"
    assert inputs(rule, items, FACTS, 0)["size-diff"] == 10
    assert [r.torrent.hash for r in select(Planner(p), rule, items)] == ["b"]
    assert inputs(rule, items, FACTS, 11 * GIB) is None
    assert Policy("new", p.config).config == p.config


def test_rank_score_ties_unknown_and_cap():
    p = policy(
        tasks={
            "s": dict(
                score="2*(seed_time/30d)-6*rpm",
                actions=["pause"],
                limits=[{"count": 2}, {"size": "7GiB"}],
            )
        }
    )
    items = [
        torrent("z", rpm=0),
        torrent("a", size=GIB),
        torrent("b", size=GIB),
        torrent("c", size=GIB, rpm=-1),
        torrent("d", size=GIB, rpm=0.25),
    ]
    assert [r.torrent.hash for r in select(Planner(p), p.rules[0], items)] == ["d", "a"]


def test_task_calendar_and_intervals():
    p = policy(
        tasks={
            "fast": dict(interval=15, actions=["pause"]),
            "slow": dict(interval=60, actions=["start"]),
            "calendar": dict(calendar="0 0 */3 * *", actions=["stop"]),
        }
    )
    clock = Schedule(p)
    clock.calendar[p.rules[-1]] = 1000
    assert [r.name for r in clock.tick(0, 960)[1]] == ["fast", "slow"]
    assert clock.tick(1, 961) == (False, [])
    assert [r.name for r in clock.tick(30, 990)[1]] == ["fast"]
    assert [r.name for r in clock.tick(40, 1000)[1]] == ["calendar"]
    assert clock.tick(41, 1001) == (False, [])
    assert [r.name for r in clock.tick(60, 1020)[1]] == ["fast", "slow"]


@pytest.mark.parametrize("profile", ["archive", "retention", "racing"])
def test_profiles_validate_and_format(profile, tmp_path, capsys):
    filename = ROOT / "examples" / (profile + ".yml")
    assert main(["validate", "-c", str(filename)]) == 0
    capsys.readouterr()
    assert main(["format", "-c", str(filename)]) == 0
    second = tmp_path / "copy"
    second.write_text(capsys.readouterr().out)
    assert load(filename)[0].config == load(second)[0].config


def test_archive_protection_and_expiry():
    p = load(ROOT / "examples/archive.yml")[0]
    plan = Planner(p)
    items = [
        torrent("archive", category=["KEEP"], completion_on=FACTS["now"] - 86400),
        torrent("wait", category=["keep"], completion_on=FACTS["now"] - 86399),
        torrent("expires"),
        torrent("young", seeding_time=123),
    ]
    expired, archive, pressure = p.rules
    assert [r.torrent.hash for r in select(plan, expired, items)] == ["expires"]
    assert [r.torrent.hash for r in select(plan, archive, items)] == ["archive"]
    plan.credit = 10 * GIB
    assert not select(plan, pressure, items)


@pytest.mark.parametrize(
    "state,download,speed,progress,peers,remove",
    [
        ("downloading", 2, 26, 0.1, 2, False),
        ("downloading", 3, 25, 0.1, 3, False),
        ("downloading", 3, 26, 0.6, 3, True),
        ("stalledDL", 11, 21, 0.49, 5, True),
        ("downloading", 11, 21, 0.5, 5, False),
        ("downloading", 3, 10, 0.1, 2, True),
        ("forcedDL", 11, 26, 0.1, 2, False),
        ("metaDL", 11, 26, 0.1, 2, False),
    ],
)
def test_racing_unchanged(state, download, speed, progress, peers, remove):
    p = load(ROOT / "examples/racing.yml")[0]
    plan = Planner(p)
    t = torrent(
        state=state,
        downloaded=download * GIB,
        average_download_speed=speed << 20,
        progress=progress,
        leecher=peers,
        seeding_time=0,
    )
    for rule in p.rules:
        select(plan, rule, [t])
    assert bool(plan.claimed) == remove


def test_weighted_ranks_not_raw_seconds():
    p = policy(
        tasks={
            "s": dict(
                sort=[
                    dict(sort="SeedTime", weight=2, order="descend"),
                    dict(sort="RPM", weight=6, order="ascend"),
                ],
                actions=["stop"],
            )
        }
    )
    items = [torrent("old", seeding_time=99 * 86400, rpm=1), torrent("young", rpm=0.2)]
    rows = select(Planner(p), p.rules[0], items)
    assert [(r.torrent.name, r.score) for r in rows] == [("young", 6), ("old", 2)]
    assert Policy("copy", p.config).config == p.config


def test_derived_units():
    assert LANG.parse("downloaded / downloading_time > 300MiB/s")(torrent(), FACTS)
    assert LANG.parse("downloaded / avgDlSpeed > 1m")(torrent(), FACTS)
    assert LANG.parse('category_matches("^keep-")')(torrent(category=["keep-MyCase"]), FACTS)
