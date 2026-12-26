# 2. Conditions

**Should the task proceed at all?** A condition tests the disk or the client
as a whole. With no conditions, every scheduled run reaches the filters.

For example, only proceed when the SSD has **less than** 50 GiB free:

```yaml
conditions:
  - free_space: {name: ssd, path: /ssd, below: 50GiB}
```

This is a task fragment. For local pressure cleanup, also set
`local_storage: /ssd` on the **client**. Both paths must exist on the same
filesystem seen by ATM and qBittorrent.

## Reuse the measurement

At 40 GiB free, the example provides:

| Output | Value | Meaning |
|---|---:|---|
| `ssd.free` or `ssd.value` | 40 GiB | Current free space |
| `ssd.threshold` | 50 GiB | Desired free space |
| `ssd.deficit` | 10 GiB | Missing space |
| `ssd.excess` | 0 GiB | Space above the threshold |

Pass `ssd.deficit` to a [reclaim limit](limits.md) instead of guessing how
much to remove. Disk checks also expose `ssd.total`. Names are local to the
task. By default the name is the condition keyword. Give repeated checks
different names.

## Combine checks

```yaml
conditions:
  - torrent_count: {above: 1000}
  - active_downloads: {above: 10}
combine_conditions: or
```

Here either check can start selection. The default is `and`. All checks
supply measurements, even if only one passes. A named output such as
`torrent_count.excess` can therefore be zero. The optional `return` key
names the deficit for a floor or the excess for a ceiling.

Use `below` and `above` for clarity. In conditions, `min` means a floor was
breached and `max` means a ceiling was exceeded. In **filters**, they mean
inclusive bounds. See the [condition list](../reference.md#conditions).

Next: [Select individual torrents](filters.md).
