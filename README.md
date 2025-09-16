
# DevOps Crawler Task (Worker + Redis Queue + Postgres + Metrics)

A minimal implementation of the requested task: a **worker** that mocks page fetch, a **Redis** queue,
a **Postgres** database to store results, and an HTTP server that exposes **/healthz** and **/metrics**.

## What’s inside

- `worker/` Python worker with Flask:
  - **/healthz** – returns `{"status":"ok"}` when Redis + Postgres are reachable
  - **/metrics** – Prometheus format with counters:
    - `crawler_fetch_total`
    - `crawler_success_total`
    - `crawler_error_total`
  - **/enqueue?url=...** – push a URL to the Redis queue (helper for demo)
  - **/quarantine** – list URLs that were auto-quarantined (detected CAPTCHA)

- `docker-compose.yml` – spins up Redis, Postgres, the worker, and optional Prometheus
- `postgres-init.sql` – creates the `crawl_results` table
- `prometheus.yml` – basic config to scrape the worker metrics
- `runbook.md` – short operational runbook (auto-quarantine & auto-replace)

## Quick start

```bash
# 1) Build and start
docker compose up -d --build

# 2) Check health
curl http://localhost:8000/healthz

# 3) Enqueue some demo jobs
curl "http://localhost:8000/enqueue?url=https://example.com/ok"
curl "http://localhost:8000/enqueue?url=https://example.com/fail"
curl "http://localhost:8000/enqueue?url=https://example.com/captcha"

# 4) See metrics
curl http://localhost:8000/metrics

# 5) (Optional) Open Prometheus UI
# http://localhost:9090 — try querying: crawler_fetch_total, crawler_success_total, crawler_error_total
```

### How the mock fetch works

The worker consumes URLs from the Redis list `crawl_queue`.
For each URL:
- Increments `crawler_fetch_total`
- If URL contains `captcha` → increments `crawler_error_total`, stores in `quarantine_urls` (Redis set), writes `status='captcha'`
- If URL contains `fail` → increments `crawler_error_total`, writes `status='error'`
- Otherwise → increments `crawler_success_total`, writes `status='success'`

All results are inserted into the `crawl_results` table in Postgres.

## Clean up

```bash
docker compose down -v
```

## Notes
- Everything runs locally; no external network calls required.
- You can scale workers: `docker compose up -d --scale worker=3`
