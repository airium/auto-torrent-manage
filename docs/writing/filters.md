# 3. Filters

**Which torrents qualify?** A filter runs once per torrent. Unlike a
condition, it can accept one torrent and reject the next.

```yaml
filters: status("completed") and category("disposable")
```

Read this as “both completed **and** disposable.” It does not select
unfinished downloads or any other category. A list expresses the same rule:

```yaml
filters:
  all:
    - status: completed
    - category: disposable
```

## Combine alternatives

Use `any` for alternatives. This task fragment selects completed torrents
that either have the tag `review` or have seeded for over 30 days:

```yaml
filters:
  all:
    - status: completed
    - any:
        - tag: review
        - seeding_time: {above: 30d}
```

A plain list means `all` unless `combine_filters: or` is set.
In text, **AND binds more tightly than OR**. Use parentheses when mixing
them: `status("completed") and (tag("review") or seeding_time > 30d)`.

## Match names without surprises

```yaml
filters:
  - category:
      include: [temp, downloads]
      include_uncategorized: true
      ignore_case: true
  - tag: {exclude: [keep]}
```

Names match exactly by default. Exclusions win. Use `include_regex` or
`exclude_regex` for patterns. To select only uncategorized torrents use
`category(include_all=false, include_uncategorized=true)`. A tag filter
matches a single tag, not a comma-separated string.

## Compare numbers

`downloaded > 2GiB`, `downloaded(above=2GiB)`,
`{downloaded: {above: 2GiB}}` and `{filter: downloaded, above: 2GiB}` are
equivalent. Use `min` for ≥ and `max` for ≤, or `above` and `below` for strict
comparisons. See [expressions and units](../reference.md#expressions-and-units).

**No filter means all torrents.** An unconditional remove or relocate task
without conditions must explicitly say `filters: all`. A client's
[protection rule](../safety.md) still blocks removal.

Next: [Choose which torrents come first](sorting.md).
