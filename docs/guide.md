# ATM guide

## Start in preview

Use one example under `examples/` per host, or define multiple named clients in
one file. Edit the WebUI URL, storage paths and categories. Supply
`QBT_USERNAME` and `QBT_PASSWORD` in the environment, or replace both login
lines with `api_key: $(QBT_API_KEY)` on compatible qBittorrent builds.
Run `./atm` instead of `atm` if using the standalone executable from the current directory.

```sh
atm validate -c examples/racing.yml
atm preview -c examples/racing.yml --loop -l ./logs
atm explain -c examples/racing.yml -t early_speed
atm list actions
atm help seed
```

- `validate` checks the whole configuration offline. Preview also checks the
  environment, client, mounts and live candidates. `explain [HASH_OR_NAME]`
  shows filter inputs and results. Without a selector it explains the whole list.
- `preview` and `daemon --view` issue no torrent mutations or exports. They still
  authenticate, read metadata and write logs. `run` runs **live once**, including
  calendar tasks. `daemon` or `run --loop` runs **live continuously**.
- Use `--client NAME` and/or `-t TASK` to restrict execution. Task names may repeat
  across clients. Use `-l DIR` for logs (default: current directory).
- `list counters|filters|conditions|actions|limits` lists built-ins.
  `format -c FILE` prints canonical YAML to stdout without changing the input.
  It expands aliases, flattens structured filters to expressions and drops comments.
  It preserves literal credentials and environment placeholders: treat output as private.
  `schema` emits editor hints for canonical keys, not a replacement for validation.

## Policies

```yaml
my_box:
  client: qbittorrent
  host: http://127.0.0.1:8080
  api_key: $(QBT_API_KEY)
  sample_interval: 15s
  windows: [60s, 120s]
  local_storage: /ssd
  protect: category_matches("^keep-")
  tasks:
    review:
      interval: 15s
      mode: observe
      filters: >
        status("NormalDownloading") and downloaded > 2GiB
        and upload_speed_60s * 5 < download_speed_60s
      actions: [{add_tag: low-efficiency}]

    reclaim:
      interval: 60s
      conditions:
        - free_space: {name: ssd, path: /ssd, below: 50GiB}
      filters:
        all:
          - status: completed
          - category: {include: [disposable, temp], include_uncategorized: true}
      sort: [{seeding_time: desc}]
      limits: [{reclaim: ssd.deficit}, {count: 10}]
      actions:
        - export_torrent: ~/deleted_torrents
        - remove: {delete_data: true}

    audit_old:
      calendar: "0 0 */3 * *"
      mode: observe
      filters: available(rpm) and seeding_time > 30d
      score: 2 * (seeding_time / 30d) - 6 * rpm
      limits: [{count: 20}]
      actions: [{add_tag: review}]
```

A client owns the session and rolling history. Sample interval defaults to 15s.
Each task runs immediately and then at its own fixed interval (default:
sample interval), or at a five-field cron `calendar` in local time. Don't set
both. `*/3` in day-of-month resets each month; `interval: 3d` is elapsed time.
Missed interval ticks are skipped. Coincident ticks share the initial bulk
snapshot. Faster tasks add samples. Action rechecks can require more reads.
Clients run independently. Use only one definition per host and port.

### Writing filters

Keywords ignore case, spaces, hyphens and underscores. Registered aliases
also work: `SeEdingTime`, `seededTime`, `seed_Time` and `seed-time` are identical.
Typos get suggestions, not corrections. Duplicate aliases are errors.
Client/task names, condition identifiers, paths, credentials, category and tag
values, and regular expressions are **not** normalized.

- A list of filters means AND unless `combine_filters: or`. Nest `all:` and
  `any:` lists, or use a text expression. These compile to the same predicates.
- `downloaded > 2GiB`, `downloaded(above=2GiB)`, `{downloaded: {above: 2GiB}}`
  and `{filter: downloaded, above: 2GiB}` are equivalent. `min` and `max` in
  filters are inclusive; `above` and `below` are strict. `equal` tests equality.
- Operators, strongest first: parentheses, `* /`, `+ -`, comparisons
  `< <= = != >= >`, `and`, `or`. **AND precedes OR.**
  Use spaces around subtraction for readability. Only defined names and
  operations are allowed. Write negative thresholds as `0 - 2`.
- Use explicit `KiB MiB GiB TiB`, `B/s KiB/s MiB/s GiB/s`, `s m h d w`, `%`.
  Bare values use GiB, KiB/s, seconds and percentage points, respectively.
  Ratios and counts are dimensionless. Divide sizes by time to get speed,
  or like units for a scalar. Unknown values and zero divisors do not match,
  even with `!=`. A separate OR branch can still match. Test availability
  with `available(rpm)`. `last_activity = never` is also supported.
- `category`, `tag`, `name`, `save_path` and `tracker` take exact strings, lists
  or `include`, `exclude`, `include_regex`, `exclude_regex`, `include_all`,
  `ignore_case` and (category only) `include_uncategorized`. Exclusions win.
  Quote values in text, e.g. `category(include=["One","Two"], ignore_case=true)`.
  Tracker matching reads tracker URLs lazily and can add requests per torrent;
  match domains with regex, never embed private announce credentials in a rule.
- `status("NormalDownloading")` matches downloading and stalledDL, excluding
  forced and metadata downloads. Other statuses include downloading, uploading,
  seeding, completed, paused, queued, stopped, checking, stalled_up, stalled_down,
  error and unknown. `status: {exclude: [paused, error]}` is also valid.
- Rolling metrics: `download_speed_60s`, `upload_speed_60s`, `ratio_60s`,
  `progress_rate_60s` (our percentage points/s), `seeder_delta_60s` and
  `leecher_delta_60s`. Use the window length in seconds as suffix; e.g. a
  configured `5m` window uses `_300s`. Keep sampling at least as frequent as
  the shortest window. Rates use cumulative byte differences over elapsed time.
  No downloads means no window ratio. One-shot runs have no history. Allow
  a full window after reload, reconnect, a long gap or a counter reset.
- `rpm` and `session_rpm` use the optional custom qBittorrent counters.
  Missing or negative RPM is unknown, not zero. Other rules work on stock builds.

### Gates, ordering and limits

Task-level `conditions` default to AND; use `combine_conditions: or` for OR.
They test `free_space` (local path), `torrent_count`, `active_downloads` (positive
download speed), `category_size` (specify `category`), `download_speed` or
`upload_speed` (client totals). Use one `below` or `above` threshold. Here
`min` means a floor breached, `max` a ceiling exceeded. Give each gate a
unique name to access `name.value`, `name.threshold`, `name.deficit` and
`name.excess`. Disk gates also expose `name.free` and `name.total`.
`return: size-diff` names the positive deficit or excess for use in limits.

- `sort: [{seeding_time: desc}, {rpm: asc}]` is lexicographic, with hash
  breaking ties. An explicit numeric `score` defaults to descending order.
  Alternatively specify `{sort: rpm, order: asc, weight: 6}` for each key.
  Weighted sorts sum ranks across distinct values from zero to each weight;
  the preferred end receives the largest contribution. Missing ranks are skipped.
- Limits combine. `count`, `size` (selected data) and `bandwidth` (current
  download speed) are hard caps. `remaining_count` and `remaining_size` stop
  once the matching set is reduced to the target. `reclaim` stops **after**
  reaching the requested physical allocation, so the last torrent may overshoot.
  Example: one 18 GiB torrent can cover a 10 GiB deficit.
- `protect` is a client-wide removal veto, including when the protection result
  is unknown. It does not prohibit relocation. Observations run first without
  claiming torrents or space. Then ordinary tasks precede disk-pressure tasks;
  within each group smaller `priority` wins (default 100), then YAML order.
  First selected task claims the hash for that pass. Put related actions in
  one task. Claiming a hash is not a persistent cooldown.
- Without filters, a task considers all torrents. Unconditional removal or
  relocation needs explicit `filters: all` if no conditions are present.

### Actions and storage

Use a list of names or mappings. `{action: add_tag, tags: [one, two]}` and
`{add_tag: [one, two]}` are equivalent.

| Action | Argument |
|---|---|
| `add_tag`, `remove_tag` | Tag or list |
| `set_category` | Category string (empty clears) |
| `upload_limit`, `download_limit` | Speed; zero removes the cap |
| `start`, `stop`, `force_start`, `recheck`, `reannounce` | None |
| `export_torrent`, `save_metadata` | Destination directory on the runner |
| `relocate` | Existing directory on another filesystem |
| `remove` | `{delete_data: true}` deletes files; default false keeps files |

Actions execute in order. Only export/save may precede removal or relocation,
which must be last. Exports are hash-named and private. A failed prerequisite
blocks that torrent's terminal action unless it explicitly has `on_error: continue`.
Recheck/reannounce can run every tick; schedule deliberately. API acceptance
does not certify completion of asynchronous operations.

For local data deletion, set `local_storage` to a directory on the source
filesystem. Use the same filesystem namespace as qBittorrent. All pressure
paths must be on that filesystem. Shared files, hardlinks, missing completed
files and unresolved ownership are skipped. The runner rechecks candidates
before acting, projects preview recovery and remeasures live space after
ordinary deletions. Pressure removal selects only completed torrents and
refuses trash mode. Without local storage, remote removal only checks client
paths; it cannot verify physical allocation, aliases or hardlinks.
Relocation uses qBittorrent's location API, checks space and collisions,
keeps the category and may disable automatic management. At most one move
is requested per client pass. Pending moves do not count as recovered space.

### Record, replay and compare

```sh
atm snapshot -c config.yml --inspect-files -o sample.jsonl
atm record -c config.yml --duration 5m -o history.jsonl
atm evaluate -c config.yml --snapshot sample.jsonl
atm compare old.yml new.yml --snapshot sample.jsonl
atm explain -c config.yml --snapshot sample.jsonl
```

Recordings are private new files, omit credentials, URLs, torrent names,
hashes and save paths by default, but **retain categories, tags, disk paths
and client names**. Use `--include-identifiers` for name/path matching.
Tracker filters are not replayable. Use `--inspect-files` for pressure rules
on local storage; this can fetch a file list per torrent. Record the same
gate paths and rolling windows you want to evaluate.

Replay never contacts a client, writes actions or inspects recorded paths.
It evaluates every task on each frame, ignoring schedules. It compares
selections, not future effects, export success or actual move feasibility.
Comparison totals describe selected torrents at capture time, not predicted gains.

## Deployment

Install the executable as `/usr/local/bin/atm` and the supplied
`packaging/atm.service` in `/etc/systemd/system/`. Adjust `User=` so the process
can see the same paths as qBittorrent. Put your policy in `/etc/atm/config.yml`
and credentials in a private `/etc/atm/environment` file, one `KEY=value` per
line. PyInstaller needs an executable temporary directory.

**The service runs live.** Preview as the service user first. Stop other
automation enforcing conflicting policies on the same client before enabling it.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now atm
journalctl -fu atm
```

`systemctl reload atm` sends SIGHUP. Invalid replacements leave the active
configuration running. Restart after changing the environment or executable.
SIGINT and SIGTERM let active passes finish. The overlap lock is per endpoint,
OS user and temporary directory.

Operational logs rotate at local midnight (`atm.YYYY-MM-DD.log`).
Decision logs rotate at UTC midnight (`atm.decisions.YYYY-MM-DD.jsonl`).
Each record includes the client/task, torrent, matched rule, measurements,
action, result and whether the action was a preview. Keep logs private.
