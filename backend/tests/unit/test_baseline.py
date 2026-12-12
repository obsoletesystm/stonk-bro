"""Whether a model beats predicting no change: a real margin, judged from the saved numbers."""
import pytest

from app.ml.baseline import MIN_IMPROVEMENT, beats_baseline, improvement_over_baseline


@pytest.mark.parametrize("rmse, improvement, beats", [
    (0.97, 0.03, True),
    (0.979, 0.021, True),
    (0.981, 0.019, False),
    (0.99, 0.01, False),
    (1.0, 0.0, False),
    (1.2, -0.2, False),  # worse than the baseline
])
def test_a_model_must_be_at_least_two_percent_below_the_baseline(rmse, improvement, beats):
    metrics = {"rmse": rmse, "baseline_rmse": 1.0}
    assert improvement_over_baseline(metrics) == pytest.approx(improvement)
    assert beats_baseline(metrics) is beats


def test_the_first_lstm_that_was_trained_does_not_count_as_a_win():
    """A 0.04% lower error, with an r2 of 0.00004, was reported as beating the baseline."""
    metrics = {"rmse": 0.009370878423313009, "baseline_rmse": 0.009374377135680817}
    assert beats_baseline(metrics) is False


@pytest.mark.parametrize("metrics", [
    {"rmse": 0.01},                         # no baseline: a price or direction model
    {"rmse": 0.01, "baseline_rmse": 0.0},   # nothing to divide by
    {"baseline_rmse": 0.01},                # no model error
    {},
])
def test_without_a_baseline_there_is_no_verdict(metrics):
    assert improvement_over_baseline(metrics) is None
    assert beats_baseline(metrics) is None


def test_the_verdict_comes_from_the_numbers_not_from_a_saved_flag():
    """A model saved under the old rule has beats_baseline True for any margin."""
    assert beats_baseline({"rmse": 0.9996, "baseline_rmse": 1.0, "beats_baseline": True}) is False
    assert beats_baseline({"rmse": 0.5, "baseline_rmse": 1.0, "beats_baseline": False}) is True


def test_the_threshold_is_two_percent():
    assert MIN_IMPROVEMENT == 0.02
