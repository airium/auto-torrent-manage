# Record and compare policies

Use the same client state to answer “What would change if I used a different
rule?” A recording reads qBittorrent but applies **no actions**. Evaluation
of that recording never contacts the client or opens its recorded paths.

## Capture a sample

```sh
atm snapshot -c config.yml -o snapshot.jsonl
atm evaluate -c config.yml --snapshot snapshot.jsonl
```

Choose a new file each time. For pressure policies, use
`--inspect-files` during capture with `local_storage` set. This can request
file lists for every torrent. Use the same storage and pressure paths for replay.

## Compare a change

Copy your policy to `candidate.yml`, retain the client name and change one
filter. For rolling counters, record several minutes including warm-up:

```sh
atm record -c config.yml --duration 5m -o history.jsonl
atm compare config.yml candidate.yml --snapshot history.jsonl
atm explain -c candidate.yml --snapshot history.jsonl
```

Record all required disk checks and measurement windows **before** comparing.
The output has one JSON object per frame. Inspect `only_before` and
`only_after` for different torrent, action and mode combinations. `common`
counts shared combinations. Each side includes its selected IDs and current
rate totals by task.

**Replay evaluates all tasks on every frame, ignoring their schedules.**
It cannot predict how an earlier deletion or speed limit would change later
measurements. It doesn't prove an export or move would succeed.

## What gets recorded?

Default recordings replace hashes with local IDs and omit names, save
paths, credentials and tracker URLs. They **retain client names, tags,
categories and configured disk paths**. Treat the files as private.
Use `--include-identifiers` if you need names or save paths. Tracker filters
cannot be replayed. Keep recordings made with `--inspect-files` private too.
