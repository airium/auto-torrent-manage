# 5. Limits

**How many torrents, or how much data?** A limit tells ATM when to stop.
Without limits, actions generally apply to all eligible torrents.
Relocation is always restricted to one request per client pass.

## A cap is different from a target

Suppose the next torrent occupies 18 GiB and you need 10 GiB.

| Limit | What ATM does |
|---|---|
| `size: 10GiB` | Skips this torrent because it would exceed the cap. Tries smaller candidates. |
| `reclaim: 10GiB` | Selects it, then stops because 18 GiB covers the target. |

This assumes the selected size and recoverable allocation are both 18 GiB.
In reality they can differ: `size` counts selected files at their nominal
size; `reclaim` uses allocated space on the local filesystem. ATM skips
unresolved and shared files rather than assuming their space is recoverable.

## Combine a target and a guardrail

```yaml
limits:
  - reclaim: ssd.deficit
  - count: 10
```

With the named [disk check](conditions.md), this stops when the projected
allocation covers the deficit **or** ten torrents have been selected.
The count cap can leave the disk short of its target. A later pass measures
space again. Pending moves are not credited as freed space.

Other [limit types](../reference.md#limits) can leave a specified count or
size in the matching set, or cap the download rate of selected torrents.

[Experiment with the difference](../walkthrough.md) or continue to [actions](actions.md).
