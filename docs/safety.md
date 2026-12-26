# Protection and storage safety

## Which task wins?

When several tasks are due, ATM first reads the client's torrent list.
A live selection can trigger a fresh read before an action. The order is:

1. **Observation tasks** report matches without reserving torrents or space.
2. **Ordinary tasks** run before tasks that use `free_space` or `reclaim`.
3. **Disk-pressure tasks** see the remaining candidates. A live run measures
   free space again after ordinary removals. A preview credits projected recovery.

Within a group, lower `priority` numbers run first (default 100). YAML order
breaks ties. The first non-observation task to select a torrent reserves it for
the rest of that pass, **even if the action is already satisfied**. This is not
a permanent cooldown. Put compatible actions that must run together in one task.

For example, with 40 GiB free, an ordinary expiry that frees 12 GiB may make
a 50 GiB pressure task unnecessary. An observation-only expiry never does.

## Keep a category safe

Set `protect` on the **client**, alongside `tasks`, not inside a task:

```yaml
protect: category_matches("^keep-")
```

If protection matches or cannot be evaluated, removal is blocked. Protection
does not stop relocation, tagging or bandwidth actions. A filter excluding
`keep-` in one task would not protect against the other tasks.

## Local and remote checks

| Setup | What ATM can check |
|---|---|
| WebUI only | Paths reported by qBittorrent and possible overlap. No reliable hardlink or physical allocation check. |
| Local storage | File identity, filesystem, allocation and overlapping ownership. Required for relocation, reclaim and disk-pressure data deletion. |

Use an absolute `local_storage` directory on the source filesystem. This
identifies a **filesystem, not a directory boundary**. Use a `save_path`
filter too if you only want one folder. All pressure paths must be on the
same device. In containers, match the paths and mount layout seen by
qBittorrent. Disk checks run on the machine running ATM.

ATM skips unresolved ownership, shared files, hardlinks and missing completed
files during local data operations. It skips removal while moving or checking.
For pressure removal ATM selects completed torrents only and refuses trash
mode. It verifies removal from the client and waits up to 30 seconds for
visible local data to disappear. A remote `unverified` result does not
confirm the files are gone.

## Relocating data

The destination must already exist on another filesystem, have enough free
space and have no conflicting top-level entry. ATM requests at most one
move per client pass and waits if qBittorrent reports a move in progress.
It keeps the category but setting the location can disable automatic torrent
management. An `accepted` record means the request was accepted, not that the
copy finished. A pending move does not count as free space.

See the [archive recipe](recipes.md#keep-important-torrents-and-move-them-to-another-disk).
