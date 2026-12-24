from types import SimpleNamespace

import pytest

from atm.rolling import METRICS, WINDOWS, History


def sample(second, **overrides):
    fields = dict(
        downloaded=second * 10240,
        uploaded=second * 2048,
        progress=second / 200,
        seeder=second,
        leecher=200 - second,
    )
    return SimpleNamespace(hash="same_hash", size=1 << 30, create_time=1, **dict(fields, **overrides))


def test_two_windows_and_catchup_burst():
    history = History(15)
    for now in range(0, 121, 15):
        t = sample(now, downloaded=0 if not now else now * 10240 + 120 * 10240)
        history.observe([t], now)
        if now < 60:
            assert t.rolling == {}
        elif now < 120:
            assert "ratio_120s" not in t.rolling
    assert t.rolling.keys() == {f"{k}_{w}s" for k in METRICS for w in WINDOWS}
    for seconds, rate in [(60, 10), (120, 20)]:
        assert t.rolling[f"download_speed_{seconds}s"] == rate
        assert t.rolling[f"upload_speed_{seconds}s"] == 2
        assert t.rolling[f"ratio_{seconds}s"] == 2 / rate
        assert t.rolling[f"progress_rate_{seconds}s"] == pytest.approx(0.5)
        assert t.rolling[f"leecher_delta_{seconds}s"] == -seconds
        assert t.rolling[f"seeder_delta_{seconds}s"] == seconds


def test_irregular_samples_interpolate_bytes_not_peer_counts():
    history = History(15)
    for now in (0, 16, 29, 57, 70):
        t = sample(now)
        history.observe([t], now)
    assert t.rolling["download_speed_60s"] == 10
    assert t.rolling["ratio_60s"] == 0.2
    assert t.rolling["leecher_delta_60s"] == -54


@pytest.mark.parametrize(
    "reset", ["missing", "readded", "size", "downloaded", "uploaded", "progress", "gap", "clock"]
)
def test_history_invalidated(reset):
    history = History(15)
    for now in range(0, 61, 15):
        t = sample(now)
        history.observe([t], now)
    assert t.rolling
    if reset == "missing":
        history.observe([], 70)
        assert not history.samples
    t = sample(75)
    if reset == "readded":
        t.create_time += 1
    elif reset in ("size", "downloaded", "uploaded", "progress"):
        setattr(t, reset, 0)
    history.observe([t], {"clock": 60, "gap": 120}.get(reset, 75))
    assert not t.rolling


def test_no_download_is_not_a_zero_ratio_and_samples_are_bounded():
    history = History(15)
    for now in range(0, 1500, 15):
        t = sample(0, uploaded=now * 1024)
        history.observe([t], now)
    assert len(history.samples[t.hash]) == 9
    assert t.rolling["ratio_60s"] is None
    assert t.rolling["download_speed_60s"] == 0
    assert t.rolling["upload_speed_60s"] == 1


def test_slow_poll_cannot_invent_short_window():
    history = History(90)
    for now in (0, 90, 180):
        t = sample(now)
        history.observe([t], now)
    assert "ratio_60s" not in t.rolling and t.rolling["ratio_120s"] == 0.2
