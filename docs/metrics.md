# Rolling measurements

**Is this torrent downloading fast right now, or has it been fast for a
minute?** Those are different questions.

| Counter | Meaning |
|---|---|
| `download_speed` | Current client-reported rate while downloading |
| `average_download_speed` | Bytes downloaded divided by accumulated download time |
| `download_speed_60s` | Change in bytes downloaded over the last minute, divided by 60 seconds |

For example, if a torrent downloads 600 MiB and uploads 120 MiB in a minute,
its recent download speed is 10 MiB/s, upload speed is 2 MiB/s and `ratio_60s`
is 0.2. Pauses count as elapsed time. With zero bytes downloaded, the
window ratio is **unknown**, not zero.

## Configure windows

These settings belong on the client. The defaults are `15s` samples and
`[60s, 120s]` windows.

```yaml
sample_interval: 15s
windows: [30s, 60s, 120s, 5m]
```

Use seconds in the counter suffix: `5m` gives `upload_speed_300s`.
A custom list replaces the defaults. Make the sampling period no longer
than the shortest window. The same client history serves all its tasks.

ATM uses cumulative differences, not an average of instantaneous rates.
It interpolates bytes and progress at the window boundary and uses the
nearest peer-count sample. `progress_rate_60s` is **our** progress in percentage
points/s. A change in known leechers is not a count of peers requesting data.

## When no value is available

`run`, `preview` and `explain` without a loop start with no history.
Use `atm daemon --view` or [record samples](replay.md) and allow at least
one full window. History resets on reload or reconnect, on a long sampling
gap, when a torrent disappears or is re-added, when selected size changes
or when progress or cumulative bytes drop.

`rpm` and `session_rpm` depend on optional custom qBittorrent fields.
Stock clients may not provide them. Use `available(rpm)` to test support.
Missing or negative RPM is unknown and does not mean the torrent has a
poor return.

[Look up a counter](counters.md) or [try the efficiency recipe](recipes.md#review-low-return-downloads).
