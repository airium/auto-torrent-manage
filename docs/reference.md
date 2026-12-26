# Configuration keys

The top level maps names you choose to clients. Each client has a `tasks`
mapping of task names to instructions. See [a complete first task](start.md).

Keywords ignore case, hyphens, underscores and spaces. `SeedingTime`,
`seeded time`, `seed_Time` and `seed-time` mean the same thing.
A typo produces a suggestion, not an automatic correction. Repeating a key
under a different spelling or alias is an error.

Client/task names, condition identifiers, paths, credentials and regular
expressions are data, not keywords. Category and tag values are case-sensitive
unless you set `ignore_case: true`.

<!-- KEYS -->

## Expressions and units

| Value | Explicit units | Bare number |
|---|---|---|
| Duration | `s`, `m`, `h`, `d`, `w` | Seconds |
| Size | `B`, `KiB`, `MiB`, `GiB`, `TiB` | GiB |
| Speed | `B/s`, `KiB/s`, `MiB/s`, `GiB/s`, `TiB/s` | KiB/s |
| Progress | `%` | Percentage points, 0–100 |
| Count or ratio | None | Number |

An alias doesn't change units. Even `downloaded_bytes` uses GiB for a bare
comparison value. Write explicit units: `downloaded > 2GiB`.

Precedence, highest first:

1. Parentheses
2. `*`, `/`
3. `+`, `-`
4. `<`, `<=`, `=`, `!=`, `>=`, `>`
5. `and`
6. `or`

Write nonnegative literals; use `0 - 2` for a negative threshold. Put spaces
around subtraction to distinguish it from keyword hyphens. Comparisons need
a counter or condition output. Divide like units for a scalar, size by time
for speed, or size by speed for duration.

Unknown inputs and dynamic division by zero do not match, even with `!=`.
An independent `or` branch can still match. A constant zero divisor is rejected
when loading. Use `available(rpm)` to test a measurement or
`last_activity = never` to match no recorded activity.

See also [torrent counters](counters.md) and [command-line tools](cli.md).
