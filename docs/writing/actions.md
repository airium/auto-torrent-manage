# 6. Actions

**What should happen to the selection?** List actions in execution order.
For example, give selected torrents a tag and limit each one's download rate:

```yaml
actions:
  - add_tag: slow-lane
  - download_limit: 2MiB/s
```

This is a per-torrent speed limit, not a shared 2 MiB/s pool.
`{action: add_tag, tags: [slow-lane]}` is the long form. Each action type
can occur only once per task. Rechecking or reannouncing can happen every
time a task runs, so choose the schedule carefully.

## Removing a torrent vs. deleting its data

| Action | Torrent in qBittorrent | Files |
|---|---|---|
| `stop` | Kept, stopped | Kept |
| `remove` | Removed | Kept |
| `remove: {delete_data: true}` | Removed | Deleted |
| `relocate: /mnt/archive` | Kept | Moved |

## Export first

```yaml
mode: observe
filters: category("disposable") and seeding_time > 7d
actions:
  - export_torrent: ~/deleted_torrents
  - remove: {delete_data: true}
```

Removal or relocation **must be last**. Only `export_torrent` and
`save_metadata` can precede them. ATM writes hash-named files on the runner,
checks that the exported torrent matches the requested hash, and rechecks
eligibility after archiving.

A failed export blocks that torrent's removal unless you explicitly set
`on_error: continue` on the export. A `.torrent` is **not a backup of the
payload** and can contain private tracker credentials.

See [all actions](../reference.md#actions) and [storage safety](../safety.md)
before enabling destructive tasks.
