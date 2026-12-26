# Torrent counters

Use these names in [filters](writing/filters.md), [sorting](writing/sorting.md)
and numeric scores. Type a name or alias, e.g. `SeedTime`, `avg dl speed` or
`connected-seeds`. You can also run `atm help seed` in a terminal.

```{raw} html
<div class="atm-lookup" hidden>
<label for="counter-query">Find a counter or alias</label>
<input id="counter-query" type="search" autocomplete="off" placeholder="e.g. seeded time">
<span role="status" id="counter-count"></span>
</div>
```

The first name in each row is the canonical spelling. **pp/s** means percentage points per second.

<!-- COUNTERS -->

For other windows, substitute the configured number of seconds, e.g.
`ratio_300s` for five minutes. [How history works](metrics.md).
