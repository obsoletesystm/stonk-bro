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


def _cronjobs():
    for path in K8S.glob("*.yaml"):
        for doc in re.split(r"^---\s*$", path.read_text(), flags=re.M):
            if re.search(r"^kind: CronJob\s*$", doc, flags=re.M):
                name = re.search(r"^  name: (\S+)", doc, flags=re.M).group(1)
                zone = re.search(r"^  timeZone: (\S+)", doc, flags=re.M)
                yield name, zone.group(1) if zone else None


@pytest.mark.skipif(not K8S.is_dir(), reason="k8s/ is not in this checkout (e.g. inside the image)")
def test_cronjobs_name_their_time_zone_and_market_jobs_follow_new_york():
    zones = dict(_cronjobs())
    assert zones, "found no CronJobs"
    assert [name for name, zone in zones.items() if zone is None] == []
    # The US market hours move against UTC with daylight saving
    for name in ("fetch-daily-data", "check-alerts", "fetch-news"):
        assert zones[name] == "America/New_York", name


@pytest.mark.skipif(not K8S.is_dir(), reason="k8s/ is not in this checkout (e.g. inside the image)")
def test_every_worker_mounts_the_model_volume():
    # Training runs on a worker and saves to /app/ml/artifacts; the api reads models from the same volume.
    # A worker without the mount saves them on its own disk, where the api cannot see them.
    workers = list(K8S.glob("worker*-deployment.yaml"))
    assert len(workers) >= 2, "found no worker manifests: did the file names change?"
    for path in workers:
        text = path.read_text()
        assert "mountPath: /app/ml/artifacts" in text and "claimName: ml-models" in text, path.name
