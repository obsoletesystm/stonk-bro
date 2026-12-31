# Stonk Bro - Personal Stock Research Platform

A self-hosted stock research platform for managing a Canadian TFSA portfolio. FastAPI backend, React frontend, PostgreSQL + TimescaleDB, Redis and Celery, running on a single-node k3s server. Sentiment analysis uses a local Ollama model.

## Features

- **Portfolio tracking**: holdings, buy/sell transactions, performance
- **Price and news alerts**: Discord notifications
- **Sentiment pipeline**: Reddit and RSS collected into `raw_content`, scored by Ollama, linked to stocks
- **Company-to-ticker audit queue**: Ollama proposes names; new ones Yahoo's search confirms are approved automatically, you review the rest (`/api/v1/company-aliases`)
- **Technical indicators and ML predictions**
- **Ask about the news**: on a stock's page, a question is answered by Ollama from that stock's news of the last 30 days (`POST /api/v1/news/{symbol}/ask`)

## Deploy (k3s)

Manifests are in `k8s/` and applied with kustomize. Images come from the in-cluster registry at `localhost:30500`.

1. **Secrets:** copy `k8s/secret.example.yaml` to `k8s/secret.yaml` (git-ignored) and fill it in. `DATABASE_URL` must use the same password as `POSTGRES_PASSWORD`. Reddit collection only runs when `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` are set.
2. **Build and push the api image** on the server (it is amd64). Do not pack the source with plain `tar` from macOS: it adds `._*` files (`backend/.dockerignore` excludes them from the image):
   ```bash
   git archive HEAD backend | ssh will@server.local 'rm -rf /tmp/stonk-build && mkdir -p /tmp/stonk-build && tar -x -C /tmp/stonk-build'
   ssh will@server.local 'cd /tmp/stonk-build/backend && docker build --build-arg APP_VERSION=<tag> -t localhost:30500/stonk-bro/api:<tag> . && docker push localhost:30500/stonk-bro/api:<tag>'
   ```
3. **Set the tag** under `images:` in `k8s/kustomization.yaml`, then `kubectl apply -k k8s`. The api pod runs `alembic upgrade head` in an init container on every rollout.
4. **Basic auth (optional, off by default):** create the users file with `htpasswd -nb will 'PASSWORD' > k8s/auth/basic-auth.users`, then uncomment `components: [auth]` in `k8s/kustomization.yaml` and apply.
5. **Roll back a bad rollout:** `kubectl -n stonk-bro rollout undo deploy/api` (the api uses a Recreate strategy, so a failed rollout means downtime).

The site is served at `http://stonks.local` (ingress, port 80). Pods reach Ollama at `http://ollama.ollama.svc.cluster.local:11434`; pods cannot resolve `.local` names.

### Scheduled jobs

Timed jobs are CronJobs in `k8s/scheduled-jobs.yaml`, plus `k8s/collector-cronjob.yaml` (hourly collection) and `k8s/backup-cronjob.yaml` (nightly `pg_dump`, 14 days kept). Each job queues one Celery task and exits; the worker does the work. `tests/unit/test_tasks_import.py` checks every task name a CronJob calls is registered.

### Backups and restore

Dumps are written to the `backups` PVC on the server's own disk. Copy them off the box as well. The restore procedure, tested on 2026-12-11, is in the header of `k8s/backup-cronjob.yaml`.

## Common operations

```bash
kubectl -n stonk-bro get pods
kubectl -n stonk-bro logs -f deploy/api
kubectl -n stonk-bro logs -f deploy/worker
kubectl -n stonk-bro exec deploy/api -- alembic current
kubectl -n stonk-bro create job --from=cronjob/check-alerts check-alerts-now
kubectl -n stonk-bro create job --from=cronjob/backup backup-now
```

## Development

```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
pytest                       # tests/ only; the Postgres integration test skips without a database
```

- New endpoint: add it under `backend/app/api/v1/endpoints/`, register the router in `backend/app/api/v1/api.py`. Use plain `def` for routes that call the database or yfinance, so they run in a thread pool.
- New model: add it in `backend/app/models/`, import it in `backend/app/models/__init__.py`, then `alembic revision --autogenerate -m "description"`.
- API docs: `http://stonks.local/docs`.

## Project structure

```
stonk-bro/
├── backend/             # FastAPI app, Celery tasks, Alembic migrations, tests
│   ├── app/             # api, core, models, schemas, services, tasks, ml
│   ├── alembic/         # database migrations
│   └── tests/
├── frontend/            # React + Vite, served by nginx in its own image
├── k8s/                 # kustomize manifests (deployments, CronJobs, ingress, backup)
├── docs/, bmad/         # planning docs and BMAD config
└── CLAUDE.md            # architecture notes
```

## Resources

- [CLAUDE.md](CLAUDE.md): architecture and development notes
- [stock-research-app-spec.md](stock-research-app-spec.md): feature specification

Personal use only.
