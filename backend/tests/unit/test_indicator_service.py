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
