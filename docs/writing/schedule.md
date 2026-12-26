# 1. Schedule

**When should the task run?** Use an interval for elapsed time or a calendar
for a time of day. These snippets are fields of one task under `tasks`.

| Goal | Task field | First daemon run |
|---|---|---|
| Check every minute | `interval: 1m` | Immediately |
| Check every 72 hours | `interval: 3d` | Immediately |
| Check daily at 09:00 | `calendar: "0 9 * * *"` | Next matching local time |
| Follow the client | Omit both | Immediately |

Use **one** of `interval` and `calendar`. Intervals are positive whole seconds
after conversion. Calendar fields are minute, hour, day of month, month and
day of week. `"0 0 */3 * *"` restarts its day count each month, unlike `3d`.

## Sampling is not scheduling

A client with `sample_interval: 15s` samples its torrents every 15 seconds.
A task with `interval: 1m` can use those samples without running four times.

| Elapsed | Client sample | 15s task | 1m task |
|---|---|---|---|
| 0s | Yes | Run | Run |
| 15s, 30s, 45s | Each tick | Run | Wait |
| 60s | Yes | Run | Run |

The default sample interval is 15 seconds. Faster tasks add samples.
Tasks on one client run serially. Slow passes skip missed interval ticks
rather than queueing catch-up runs. Clients run independently.

**One-shot commands ignore the schedule**, even for calendar tasks. To see
when a rule will actually run, use `atm daemon --view`. To see what it would
match right now, use `atm preview`.

Next: [Decide whether to proceed](conditions.md).
