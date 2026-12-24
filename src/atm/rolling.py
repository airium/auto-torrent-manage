"""Per-client counter history. Never retain client objects or past decisions."""

from collections import deque
from typing import NamedTuple

WINDOWS = (60, 120)
METRICS = ("download_speed", "upload_speed", "ratio", "progress_rate", "leecher_delta", "seeder_delta")


class Sample(NamedTuple):
    time: float
    added: int
    size: int
    downloaded: int
    uploaded: int
    progress: float
    leecher: int
    seeder: int


def measure(samples, seconds):
    """Interpolate cumulative counters at the window edge, not instantaneous rates."""
    end = samples[-1]
    target = end.time - seconds
    if samples[0].time > target:
        return {}

    # A late or slightly early tick shouldn't turn a 60s window into 75s.
    before = samples[0]
    for after in samples:
        if after.time >= target:
            break
        before = after
    weight = 0 if before is after else (target - before.time) / (after.time - before.time)
    nearest = before if weight < 0.5 else after

    def delta(current, left, right):
        return (current - right) + (right - left) * (1 - weight)

    down = delta(end.downloaded, before.downloaded, after.downloaded)
    up = delta(end.uploaded, before.uploaded, after.uploaded)
    progress = delta(end.progress, before.progress, after.progress)
    return {
        f"download_speed_{seconds}s": down / seconds / 1024,
        f"upload_speed_{seconds}s": up / seconds / 1024,
        f"ratio_{seconds}s": up / down if down else None,
        f"progress_rate_{seconds}s": progress * 100 / seconds,
        f"leecher_delta_{seconds}s": end.leecher - nearest.leecher,
        f"seeder_delta_{seconds}s": end.seeder - nearest.seeder,
    }


class History:
    def __init__(self, interval, windows=WINDOWS):
        self.windows = sorted(w for w in windows if w >= interval)
        # Allow one missed poll, but don't bridge a gap longer than the
        # shortest measured window (plus one second of scheduling jitter).
        self.max_gap = min(2 * interval, self.windows[0]) + 1 if self.windows else 0
        self.samples = {}

    def metrics(self, torrent):
        series = self.samples.get(torrent.hash)
        if not series or series[-1].added != torrent.create_time:
            return {}
        values = {}
        for seconds in self.windows:
            values.update(measure(series, seconds))
        return values

    def observe(self, torrents, now):
        previous, self.samples = self.samples, {}  # drop missing hashes
        for t in torrents:
            if not self.windows:
                t.rolling = {}
                continue
            sample = Sample(
                now, t.create_time, t.size, t.downloaded, t.uploaded, t.progress, t.leecher, t.seeder
            )
            series = previous.get(t.hash)
            if series:
                prev = series[-1]
                if (
                    not 0 < now - prev.time <= self.max_gap
                    or sample.added != prev.added
                    or sample.size != prev.size
                    or sample.downloaded < prev.downloaded
                    or sample.uploaded < prev.uploaded
                    or sample.progress < prev.progress
                ):
                    series = None
            if not series:
                series = deque()
            series.append(sample)
            # Keep one sample on the far side of the longest window.
            while len(series) > 1 and series[1].time <= now - self.windows[-1]:
                series.popleft()
            self.samples[t.hash] = series
            t.rolling = self.metrics(t)
