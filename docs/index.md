# Auto Torrent Manage

ATM checks your qBittorrent clients on a schedule. You tell it which torrents
to select and what to do with them. You can see the plan before anything changes.

:::{container} atm-start

[Write your first task](start.md) [Try a disk cleanup](walkthrough.md) [Find a recipe](recipes.md)

:::

## How a task works

A filter and an action are enough to start. Use the other stages when you
need them. For example, here's how to make room on an SSD:

:::{container} atm-flow

1. [**Schedule** · When?](writing/schedule.md) Every minute.
2. [**Conditions** · Should I proceed?](writing/conditions.md) Only below 50 GiB free. Otherwise stop here.
3. [**Filters** · Which torrents?](writing/filters.md) Completed torrents in the disposable category.
4. [**Sorting** · Which first?](writing/sorting.md) Longest seeded first.
5. [**Limits** · How much?](writing/limits.md) Enough to cover the missing space.
6. [**Actions** · Do what?](writing/actions.md) Remove the selected torrents and their data.

:::

**Conditions test the situation. Filters test individual torrents.**
If you only want to tag old torrents, skip the disk check, sorting and limits.

## Where to go next

- **New to ATM?** See how [clients and tasks](guide.md) fit together.
- **Not sure why something matched?** [Explain a decision](troubleshooting.md) or [compare two policies](replay.md).
- **Looking for a keyword?** Search [counters and aliases](counters.md) or the [configuration reference](reference.md).

```{toctree}
:hidden:
:caption: Get started

guide
start
walkthrough
```

```{toctree}
:hidden:
:caption: Write a task

writing/schedule
writing/conditions
writing/filters
writing/sorting
writing/limits
writing/actions
```

```{toctree}
:hidden:
:caption: Use ATM

recipes
safety
metrics
replay
operations
troubleshooting
```

```{toctree}
:hidden:
:caption: Reference

counters
reference
cli
development
```
