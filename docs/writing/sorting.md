# 4. Sorting and scoring

**Which torrents come first?** Sorting changes the order, not the number of
matches. Pair it with a [limit](limits.md) to select just the first few.

## Sort by one or more counters

```yaml
sort:
  - seeding_time: desc
  - uploaded: asc
limits: [{count: 5}]
```

Start with the longest-seeded torrents. **Only when seeding times tie** does
lower upload win. ATM breaks remaining ties by hash. Without a sort or score
it uses hash order, not the order in the WebUI.

## Give several factors a vote

```yaml
sort:
  - {sort: seeding_time, order: desc, weight: 2}
  - {sort: upload_ratio, order: asc, weight: 6}
```

Here a low upload ratio can outweigh a long seeding time. ATM ranks distinct
values for each key from zero to the key's weight and sums the ranks. Equal
values tie; a constant column contributes zero. Seconds don't dominate ratios
just because the numbers are larger. Use positive weights on **all** keys.

## Supply your own formula

```yaml
score: 2 * (seeding_time / 30d) - 6 * upload_ratio
limits: [{count: 10}]
```

Unlike weighted ranks, this score does not depend on other torrents. Dividing
by 30 days turns seeding time into a number. ATM takes higher scores first by
default. If you specify `sort` with a score, include `score` as a sort key.
Don't combine a formula with weights.

Torrents missing a required sort value are skipped, not ranked as zero.
This matters for [rolling measurements and optional counters](../metrics.md).
