# Troubleshooting

## Why didn't my task select anything?

Run `atm explain "Exact name" -c config.yml -t TASK` or use a torrent hash.
Omit the name to inspect the whole client. Start with `result`, then check
`tests` and `values` where present. The values use [ATM units](reference.md#expressions-and-units),
not necessarily the display units in qBittorrent.

| Result or symptom | Check |
|---|---|
| Conditions not met | Check the disk or client threshold first. No torrents were filtered. |
| Filter false | Check status, case-sensitive category/tag names and strict comparisons. |
| Filter or sort value unavailable | Wait for a full [measurement window](metrics.md) or check optional RPM support. |
| Protected or protection unknown | Inspect the client's `protect` rule. |
| Claimed by earlier task | Check priority and task order in a preview of **all** tasks. |
| Busy, unsafe or unavailable storage | Check qBittorrent state, mounts, file ownership and hardlinks. |
| Over budget | A cap may exclude a large torrent. Compare [size and reclaim](writing/limits.md). |

`-t` isolates the task; it cannot show competition from omitted tasks.
A one-shot explanation has no rolling history. Use `--snapshot` with a
[recording](replay.md) for historical counters.

## Why did a task match but nothing changed?

Check `mode: observe`, `--view` and whether you used `preview`. ATM also
skips changes already satisfied, such as adding a tag that is already there.
Check the decision log for a failed prerequisite or post-export recheck.

## Why does validation pass but login fail?

Validation runs offline. Preview with the same environment as the service.
Check the WebUI URL, port, scheme, variable names and permissions. Don't
embed credentials in the URL. Rejected logins cause a backoff in daemon mode.

## Why didn't the move or cleanup free space?

Check that the destination is mounted on another device, has enough space
and has no conflicting files. Look for a pending move, trash mode or a
failed data check. A client record disappearing is not proof of freed disk
space. See [storage safety](safety.md).

## I don't remember a keyword

Try `atm help seed`, `atm list actions` or the [counter finder](counters.md).
ATM suggests similar names but never silently corrects a typo.
