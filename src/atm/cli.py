"""Auto Torrent Manage command line. Offline commands never instantiate a client."""

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

from . import __version__
from .audit import configure
from .config import load
from .replay import Recorder, compare, evaluate
from .runner import serve
from .runtime import Client
from .vocabulary import (
    ACTION,
    CLIENT,
    CONDITION,
    DESCRIPTIONS,
    LIMIT,
    MATCH,
    TASK,
    fold,
    vocabulary,
    whole,
)

COUNTERS, KINDS = vocabulary([60, 120])
GROUPS = {
    "counters": COUNTERS,
    "filters": MATCH,
    "actions": ACTION,
    "conditions": CONDITION,
    "limits": LIMIT,
    "client": CLIENT,
    "task": TASK,
}


def discover(group, search):
    found = False
    for key, registry in GROUPS.items():
        if group and group != key:
            continue
        for name, aliases in registry.entries.items():
            if search and not any(fold(search) in fold(s) for s in (name, *aliases)):
                continue
            info = DESCRIPTIONS.get(name, "")
            kind = KINDS.get(name, key)
            print(f"{name:27} {kind:12} {info}", (" — " + ", ".join(aliases)) if aliases else "")
            found = True
    if not found:
        raise ValueError(f"No keyword matching {search!r}")


def schema():
    """Editor hints for canonical spellings. Runtime validation is authoritative."""
    client = {k: {"type": "string"} for k in CLIENT.entries}
    task = {k: {} for k in TASK.entries}
    action = {"type": "object", "properties": {"action": {"enum": list(ACTION.entries)}}}
    task.update(
        actions={
            "oneOf": [
                action,
                {"type": "string", "enum": list(ACTION.entries)},
                {"type": "array", "items": {"anyOf": [action, {"type": "string"}]}},
            ]
        },
        calendar={"type": "string"},
        mode={"enum": ["live", "observe"]},
        filters={"description": "Counters: " + ", ".join(COUNTERS.entries)},
    )
    client.update(
        sample_interval={},
        windows={},
        protect={},
        tasks={
            "type": "object",
            "additionalProperties": {"type": "object", "required": ["actions"], "properties": task},
        },
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": {
            "type": "object",
            "required": ["client", "host", "tasks"],
            "properties": client,
        },
    }


def arguments(argv):
    parser = argparse.ArgumentParser(
        prog="atm",
        allow_abbrev=False,
        description="Auto Torrent Manage · headless qBittorrent policies",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Commands:
  validate, format      Check YAML offline or print normalized rules
  preview, explain      Show planned actions or explain [hash or name]
  run, daemon           Apply live once or continuously (use --view to preview)
  snapshot, record      Capture one sample or a series to a new file (-o FILE)
  evaluate, compare     Replay --snapshot FILE with one policy or OLD.yml NEW.yml
  list, help, schema    Discover keywords, look up an alias or print JSON Schema

Start with: atm preview -c config.yml""",
    )
    parser.add_argument("--version", action="version", version="Auto Torrent Manage (atm) " + __version__)
    parser.add_argument(
        "command",
        metavar="COMMAND",
        choices="validate format list help schema run preview daemon explain snapshot record evaluate compare".split(),
    )
    parser.add_argument("args", nargs="*")
    parser.add_argument(
        "-c", "--conf", "--config", default="config.yml", help="policy file (default: config.yml)"
    )
    parser.add_argument("-t", "--task")
    parser.add_argument("--client")
    parser.add_argument("-v", "--view", action="store_true", help="preview without mutations")
    parser.add_argument("--loop", action="store_true", help="keep running between evaluations")
    parser.add_argument("-l", "--log", default=".")
    parser.add_argument("-d", "--debug", action="store_true")
    parser.add_argument("--snapshot", help="read-only JSONL recording")
    parser.add_argument("-o", "--output")
    parser.add_argument("--duration", default="120s")
    parser.add_argument("--inspect-files", action="store_true")
    parser.add_argument("--include-identifiers", action="store_true")
    return parser.parse_intermixed_args(argv)


def policies(opts, filename):
    result = load(filename)
    if opts.client:
        result = [p for p in result if p.name == opts.client]
    if opts.task:
        for policy in result:
            policy.rules = [r for r in policy.rules if r.name == opts.task]
        result = [p for p in result if p.rules]
    if not result:
        raise ValueError("Client or task not found")
    return result


def command(opts):
    cmd, args = opts.command, opts.args
    if cmd in ("help", "list"):
        return discover(
            args[0] if cmd == "list" and args else None, " ".join(args) if cmd == "help" else None
        )
    if cmd == "schema":
        print(json.dumps(schema(), indent=2))
        return
    if cmd == "compare":
        if len(args) != 2 or not opts.snapshot:
            raise ValueError("compare OLD.yml NEW.yml --snapshot FILE")
        opts.conf = args[0]
    elif len(args) > (1 if cmd == "explain" else 0):
        raise ValueError("Unexpected arguments; use -c FILE for configuration")
    if opts.snapshot and cmd not in ("explain", "evaluate", "compare", "preview"):
        raise ValueError("Recordings can only be evaluated offline")
    explain = (args[0] if args else "*") if cmd == "explain" else None
    if cmd in ("validate", "format"):
        compiled = load(opts.conf)
        if cmd == "format":
            print(
                yaml.safe_dump({p.name: p.config for p in compiled}, sort_keys=False, allow_unicode=True),
                end="",
            )
        else:
            print(f"Valid: {len(compiled)} clients, {sum(len(p.rules) for p in compiled)} tasks")
        return
    if opts.snapshot or cmd == "evaluate":
        if not opts.snapshot:
            raise ValueError("Use --snapshot FILE")
        left = {p.name: p for p in policies(opts, opts.conf)}
        right = {p.name: p for p in policies(opts, args[1])} if cmd == "compare" else {}
        count = 0
        with open(opts.snapshot, encoding="utf8") as stream:
            for line in stream:
                event = json.loads(line)
                key = event["client"]
                if key not in left:
                    continue
                result = evaluate(left[key], event, explain)
                if cmd == "compare":
                    result = compare(result, evaluate(right[key], event))
                print(json.dumps(result))
                count += 1
        if not count:
            raise ValueError("No matching client snapshots")
        return

    Path(opts.log).mkdir(parents=True, exist_ok=True)
    configure(opts.log, opts.debug)
    live = cmd in ("daemon", "run") and not opts.view

    def clients():
        result = [Client(p, live, explain) for p in policies(opts, opts.conf)]
        if len({c.key for c in result}) != len(result):
            raise ValueError("Group tasks for the same endpoint under one client")
        return result

    if cmd in ("snapshot", "record"):
        if not opts.output:
            raise ValueError("Use -o FILE to create a private recording")
        instances = clients()
        duration = whole(opts.duration) if cmd == "record" else 0
        recorder = Recorder(opts.output, opts.include_identifiers, opts.inspect_files)
        try:
            start = time.monotonic()
            deadlines = {c: start for c in instances}
            while deadlines:
                c = min(deadlines, key=deadlines.get)
                due = deadlines.pop(c)
                time.sleep(max(0, due - time.monotonic()))
                c.capture = recorder
                written = recorder.stream.tell()
                if not c.execute(persistent=True) or recorder.stream.tell() == written:
                    raise RuntimeError(f"No snapshot recorded for {c.name}; check the client lock")
                step = c.policy.sample
                next_due = due + (1 + int((time.monotonic() - due) // step)) * step
                if next_due <= start + duration:
                    deadlines[c] = next_due
        finally:
            recorder.stream.close()
            for c in instances:
                c.close()
        return
    if cmd == "daemon" or opts.loop:
        if explain:
            raise ValueError("explain is a one-shot command")
        return serve(clients)
    ok = True
    for client in clients():
        ok &= client.execute()
        if explain:
            print(json.dumps(client.report, indent=2))
    return 0 if ok else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if not argv:
            argv = ["--help"]
        if argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version"):
            argv = ["run", *argv]
        return command(arguments(argv)) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"atm: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
