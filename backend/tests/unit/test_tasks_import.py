"""Catches import errors in app.tasks and CronJobs that call a task name nobody registered."""
import re
from pathlib import Path

import pytest

import app.tasks  # noqa: F401  (a NameError/ImportError here fails the test)
from app.celery_app import celery_app

K8S = Path(__file__).resolve().parents[3] / "k8s"


@pytest.mark.skipif(not K8S.is_dir(), reason="k8s/ is not in this checkout (e.g. inside the image)")
def test_every_cronjob_calls_a_registered_task():
    called = {
        name
        for path in K8S.glob("*.yaml")
        for name in re.findall(r'"call",\s*"([^"]+)"', path.read_text())
    }
    assert called, "found no `celery call` CronJobs: did the manifest format change?"
    missing = called - set(celery_app.tasks)
    assert not missing, f"CronJobs call tasks that are not registered: {sorted(missing)}"
