"""Celery application configuration"""
from celery import Celery
from app.core.config import settings

celery_app = Celery(
    "stonk_bro",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL
)

celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    task_track_started=True,
    task_time_limit=30 * 60,  # 30 minutes
    task_soft_time_limit=25 * 60,  # 25 minutes
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=1000,
)

# Tasks that take minutes (waiting on Ollama, training models) go to their own queue and worker (k8s/worker-slow-deployment.yaml),
# so they cannot fill the default worker and delay alert checks and price fetches.
SLOW_TASKS = [
    'process_unprocessed_content',
    'build_trending_digests',
    'watch_scan',
    'app.tasks.news_tasks.score_news_task',
    'app.tasks.ml_tasks.train_model_task',
    'app.tasks.ml_tasks.log_predictions_task',
]
celery_app.conf.task_routes = {name: {'queue': 'slow'} for name in SLOW_TASKS}

# Import tasks
celery_app.autodiscover_tasks(['app.tasks'])

# Timed jobs are k8s CronJobs (k8s/scheduled-jobs.yaml); each runs `celery call <task name>`.
