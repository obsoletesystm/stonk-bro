"""Indicator maths against values worked out by hand, and the signal thresholds."""
import pandas as pd
import pytest

from app.services.indicator_service import IndicatorService as I


def frame(closes, highs=None, lows=None, volumes=None):
    n = len(closes)
    return pd.DataFrame({
        "close": closes,
        "high": highs or closes,
        "low": lows or closes,
        "volume": volumes or [100] * n,
    })


def test_sma_is_the_rolling_mean_and_empty_without_enough_data():
    out = I.calculate_sma(frame([1, 2, 3, 4, 5]), period=3)
    assert out.isna().tolist() == [True, True, False, False, False]
    assert out.tolist()[2:] == [2, 3, 4]
    assert I.calculate_sma(frame([1, 2]), period=3).empty


def test_ema_starts_at_the_first_close_and_follows_the_span_formula():
    out = I.calculate_ema(frame([10, 20, 30]), period=3)  # alpha = 2 / (3 + 1) = 0.5
    assert out.tolist() == [10, 15, 22.5]


def test_rsi_is_100_for_only_gains_and_0_for_only_losses():
    assert I.calculate_rsi(frame(list(range(1, 20)))).iloc[-1] == 100
    assert I.calculate_rsi(frame(list(range(20, 1, -1)))).iloc[-1] == 0
    assert I.calculate_rsi(frame([1, 2, 3])).empty


def test_rsi_with_equal_gains_and_losses_is_50():
    closes = [10, 11] * 8  # +1, -1, +1 ...
    assert I.calculate_rsi(frame(closes), period=14).iloc[-1] == pytest.approx(50, abs=4)


def test_macd_histogram_is_macd_minus_signal():
    out = I.calculate_macd(frame([float(x) for x in range(1, 40)]))
    assert (out["histogram"] - (out["macd"] - out["signal"])).abs().max() < 1e-9
    assert out["macd"].iloc[-1] > 0  # a steady rise puts the fast average above the slow one
    assert I.calculate_macd(frame([1.0] * 5))["macd"].empty


def test_bollinger_bands_collapse_on_a_flat_price_and_widen_with_movement():
    flat = I.calculate_bollinger_bands(frame([10.0] * 25))
    assert flat["upper"].iloc[-1] == flat["middle"].iloc[-1] == flat["lower"].iloc[-1] == 10
    moving = I.calculate_bollinger_bands(frame([float(x % 5) for x in range(25)]))
    assert moving["upper"].iloc[-1] > moving["middle"].iloc[-1] > moving["lower"].iloc[-1]


def test_obv_adds_volume_on_up_days_subtracts_on_down_days_and_holds_on_flat_days():
    out = I.calculate_obv(frame([10, 11, 10, 10], volumes=[100, 200, 300, 400]))
    assert out.tolist() == [100, 300, 0, 0]
    assert I.calculate_obv(frame([])).empty


def test_atr_is_the_average_true_range():
    # every day: high - low = 2, and closes do not gap, so the true range is 2
    df = frame([10.0] * 16, highs=[11.0] * 16, lows=[9.0] * 16)
    assert I.calculate_atr(df, period=14).iloc[-1] == 2
    assert I.calculate_atr(frame([1, 2]), period=14).empty


def signals(rsi=None, macd=None, signal=None, price=10, upper=None, lower=None, adx=None, sma20=None, sma50=None):
    return I._generate_signals({
        "oscillators": {"rsi_14": rsi},
        "macd": {"macd": macd, "signal": signal},
        "price": {"current": price},
        "bollinger_bands": {"upper": upper, "lower": lower},
        "trend": {"adx_14": adx},
        "moving_averages": {"sma_20": sma20, "sma_50": sma50},
    })


def test_rsi_signal_thresholds_are_strict_at_70_and_30():
    assert signals(rsi=70.1)["rsi"].startswith("Overbought")
    assert signals(rsi=70)["rsi"] == "Neutral"
    assert signals(rsi=29.9)["rsi"].startswith("Oversold")
    assert signals(rsi=30)["rsi"] == "Neutral"
    assert "rsi" not in signals()


def test_macd_bollinger_adx_and_crossover_signals():
    assert signals(macd=2, signal=1)["macd"].startswith("Bullish")
    assert signals(macd=1, signal=2)["macd"].startswith("Bearish")
    assert signals(price=12, upper=12, lower=8)["bollinger"].startswith("Overbought")  # touching counts
    assert signals(price=8, upper=12, lower=8)["bollinger"].startswith("Oversold")
    assert signals(price=10, upper=12, lower=8)["bollinger"] == "Neutral"
    assert signals(adx=25.1)["trend"].startswith("Strong")
    assert signals(adx=19.9)["trend"].startswith("Weak")
    assert signals(adx=22)["trend"] == "Moderate trend"
    assert signals(sma20=11, sma50=10)["ma_crossover"].startswith("Bullish")
    assert signals(sma20=9, sma50=10)["ma_crossover"].startswith("Bearish")


# --- Wilder smoothing: RSI, ATR and ADX against the definition, worked out with plain loops ---
import random

import numpy as np


def wilder_loop(values, n):
    """Wilder's average written out: seed with the mean of the first n, then (prev*(n-1)+x)/n."""
    out = [None] * len(values)
    avg = sum(values[:n]) / n
    out[n - 1] = avg
    for i in range(n, len(values)):
        avg = (avg * (n - 1) + values[i]) / n
        out[i] = avg
    return out


def walk(n, seed=1):
    rng = random.Random(seed)
    close, rows = 100.0, []
    for _ in range(n):
        close += rng.uniform(-2, 2)
        rows.append((close + rng.uniform(0, 1), close - rng.uniform(0, 1), close))
    return frame([r[2] for r in rows], highs=[r[0] for r in rows], lows=[r[1] for r in rows])


def test_rsi_matches_the_published_stockcharts_example():
    # StockCharts' RSI worked example. Their prices carry more decimals than these two, hence the 0.15.
    closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28,
              46.28, 46.00, 46.03, 46.41, 46.22, 45.64, 46.21, 46.25, 45.71, 46.45, 45.78, 45.35, 44.03, 44.18,
              44.22, 44.57, 43.42, 42.66, 43.13]
    rsi = I.calculate_rsi(frame(closes), 14).dropna().tolist()
    published = [70.53, 66.32, 66.55, 69.41, 66.36, 57.97, 62.93, 63.26, 56.06, 62.38, 54.71, 50.42, 39.99, 41.46,
                 41.87, 45.46, 37.30, 33.08, 37.77]
    assert len(rsi) == len(published)
    assert rsi == pytest.approx(published, abs=0.15)


def test_rsi_follows_the_definition_on_random_data():
    df = walk(80)
    closes = df["close"].tolist()
    gains = [max(closes[i] - closes[i - 1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0) for i in range(1, len(closes))]
    ag, al = wilder_loop(gains, 14), wilder_loop(losses, 14)
    want = [100 - 100 / (1 + g / l) for g, l in zip(ag[13:], al[13:])]
    got = I.calculate_rsi(df, 14).dropna().tolist()
    assert got == pytest.approx(want)


def test_atr_follows_the_definition_on_random_data():
    df = walk(60, seed=2)
    h, l, c = df["high"].tolist(), df["low"].tolist(), df["close"].tolist()
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    want = [x for x in wilder_loop(tr, 14) if x is not None]
    assert I.calculate_atr(df, 14).dropna().tolist() == pytest.approx(want)


def test_adx_follows_the_definition_on_random_data():
    df = walk(90, seed=3)
    h, l, c = df["high"].tolist(), df["low"].tolist(), df["close"].tolist()
    n = 14
    tr, pdm, mdm = [], [], []
    for i in range(1, len(c)):
        up, down = h[i] - h[i - 1], l[i - 1] - l[i]
        tr.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))
        pdm.append(up if up > down and up > 0 else 0.0)
        mdm.append(down if down > up and down > 0 else 0.0)
    atr, ps, ms = wilder_loop(tr, n), wilder_loop(pdm, n), wilder_loop(mdm, n)
    dx = []
    for a, p, m in zip(atr[n - 1:], ps[n - 1:], ms[n - 1:]):
        pdi, mdi = 100 * p / a, 100 * m / a
        dx.append(100 * abs(pdi - mdi) / (pdi + mdi))
    want = [x for x in wilder_loop(dx, n) if x is not None]
    got = I.calculate_adx(df, n).dropna().tolist()
    assert got == pytest.approx(want)


def test_adx_is_high_in_a_steady_trend_and_low_when_choppy():
    up = frame([float(i) for i in range(60)], highs=[i + 0.5 for i in range(60)], lows=[i - 0.5 for i in range(60)])
    choppy = frame([10.0 + (i % 2) for i in range(60)], highs=[11.5 + (i % 2) for i in range(60)], lows=[9.5 + (i % 2) for i in range(60)])
    assert I.calculate_adx(up, 14).iloc[-1] > 90
    assert I.calculate_adx(choppy, 14).iloc[-1] < 20


def test_wilder_needs_a_full_window_and_skips_leading_gaps():
    s = pd.Series([np.nan, 1.0, 2.0, 3.0, 4.0])
    out = I._wilder(s, 3)
    assert out.isna().tolist() == [True, True, True, False, False]
    assert out.iloc[3] == pytest.approx(2.0)                      # mean of 1, 2, 3
    assert out.iloc[4] == pytest.approx((2.0 * 2 + 4.0) / 3)      # (prev * (n-1) + new) / n
    assert I._wilder(pd.Series([1.0, 2.0]), 3).isna().all()
