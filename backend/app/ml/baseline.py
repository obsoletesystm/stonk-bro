"""Whether a model beats predicting no change, judged from its saved test metrics."""
from typing import Any, Dict, Optional

# A model must have an RMSE at least this far below the baseline's. A smaller margin is noise: on a
# test set of a few hundred days, a difference of a few hundredths of a percent says nothing.
MIN_IMPROVEMENT = 0.02


def improvement_over_baseline(test_metrics: Dict[str, Any]) -> Optional[float]:
    """How far the model's RMSE is below the baseline's, as a fraction (0.05 is 5% lower). None without a baseline."""
    rmse, baseline = test_metrics.get('rmse'), test_metrics.get('baseline_rmse')
    if rmse is None or not baseline:
        return None
    return 1 - rmse / baseline


def beats_baseline(test_metrics: Dict[str, Any]) -> Optional[bool]:
    """True when the improvement reaches MIN_IMPROVEMENT, False below it, None when there is no baseline.

    Computed from the saved numbers, not read from a saved flag, so a model saved under an earlier rule is judged by this one.
    """
    improvement = improvement_over_baseline(test_metrics)
    return None if improvement is None else improvement >= MIN_IMPROVEMENT
