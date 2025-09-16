
import os
import time
import threading
import logging
from datetime import datetime

from flask import Flask, jsonify, request, Response
import redis
import psycopg2
from psycopg2.extras import RealDictCursor
from prometheus_client import Counter, generate_latest, CollectorRegistry, CONTENT_TYPE_LATEST

# ---------------------- Logging ----------------------
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s"
)
logger = logging.getLogger("worker")

# ---------------------- Config ----------------------
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@postgres:5432/postgres")

# ---------------------- Prometheus Metrics ----------------------
registry = CollectorRegistry()
crawler_fetch_total = Counter("crawler_fetch_total", "Total fetch attempts", registry=registry)
crawler_success_total = Counter("crawler_success_total", "Total successful fetches", registry=registry)
crawler_error_total = Counter("crawler_error_total", "Total failed fetches", registry=registry)

# ---------------------- Flask App ----------------------
app = Flask(__name__)

# Globals for clients (initialized lazily)
r = None
pg_conn = None

def connect_redis(max_retries=30, delay=2):
    global r
    for i in range(max_retries):
        try:
            r = redis.from_url(REDIS_URL, decode_responses=True)
            r.ping()
            logger.info("Connected to Redis.")
            return
        except Exception as e:
            logger.warning(f"Waiting for Redis... ({i+1}/{max_retries}) {e}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Redis.")

def connect_postgres(max_retries=30, delay=2):
    global pg_conn
    for i in range(max_retries):
        try:
            pg_conn = psycopg2.connect(DATABASE_URL)
            pg_conn.autocommit = True
            with pg_conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS crawl_results (
                        id SERIAL PRIMARY KEY,
                        url TEXT NOT NULL,
                        status TEXT NOT NULL,
                        ts TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    );
                """)
            logger.info("Connected to Postgres and ensured table exists.")
            return
        except Exception as e:
            logger.warning(f"Waiting for Postgres... ({i+1}/{max_retries}) {e}")
            time.sleep(delay)
    raise RuntimeError("Could not connect to Postgres.")

def process_url(url: str):
    """Mock fetch logic. Deterministic for demo:
       - 'captcha' in URL -> treated as CAPTCHA; quarantine
       - 'fail' in URL -> simulated error
       - otherwise -> success
       Always increments crawler_fetch_total. Writes result into Postgres.
    """
    crawler_fetch_total.inc()
    url_l = url.lower()

    status = "success"
    if "captcha" in url_l:
        status = "captcha"
        crawler_error_total.inc()
        try:
            r.sadd("quarantine_urls", url)
        except Exception as e:
            logger.error(f"Failed to add to quarantine set: {e}")
    elif "fail" in url_l:
        status = "error"
        crawler_error_total.inc()
    else:
        status = "success"
        crawler_success_total.inc()

    # store into Postgres
    try:
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO crawl_results (url, status, ts) VALUES (%s, %s, %s)",
                (url, status, datetime.utcnow())
            )
    except Exception as e:
        logger.exception(f"DB insert failed: {e}")

    logger.info(f"Processed url={url} status={status}")
    return status

def worker_loop():
    logger.info("Worker loop started. Listening on Redis queue 'crawl_queue'...")
    while True:
        try:
            item = r.brpop("crawl_queue", timeout=5)  # blocking pop
            if item is None:
                continue
            _, url = item
            status = process_url(url)
            # Optional: small sleep to simulate processing
            time.sleep(0.2)
        except Exception as e:
            logger.exception(f"Worker loop error: {e}")
            time.sleep(2)

# ---------------------- Routes ----------------------
@app.route("/healthz")
def healthz():
    try:
        # Basic dependency checks
        r.ping()
        with pg_conn.cursor() as cur:
            cur.execute("SELECT 1")
        return jsonify({"status": "ok"}), 200
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return jsonify({"status": "error", "details": str(e)}), 500

@app.route("/metrics")
def metrics():
    try:
        output = generate_latest(registry)
        return Response(output, mimetype=CONTENT_TYPE_LATEST)
    except Exception as e:
        logger.exception("Metrics generation failed")
        return Response("internal_error 1\n", mimetype="text/plain; version=0.0.4")

@app.route("/enqueue")
def enqueue():
    """Convenience endpoint to add a URL to the queue:
       GET /enqueue?url=https://example.com
    """
    url = request.args.get("url")
    if not url:
        return jsonify({"error": "missing url param"}), 400

    # Mocking logic for "fail" and "captcha"
    if "fail" in url:
        return jsonify({"error": "url failed"}), 400  # Change status to 400 for fail URLs
    elif "captcha" in url:
        r.sadd("quarantine_urls", url)
        return jsonify({"quarantine": url}), 200  # Quarantine success response
    else:
        r.lpush("crawl_queue", url)
        return jsonify({"queued": url}), 200  # Success response for normal URLs


@app.route("/quarantine")
def quarantine_list():
    """List quarantined URLs (detected CAPTCHA)"""
    urls = sorted(list(r.smembers("quarantine_urls")))
    return jsonify({"quarantine_urls": urls})

def start_background_worker():
    t = threading.Thread(target=worker_loop, daemon=True)
    t.start()
    return t

if __name__ == "__main__":
    connect_redis()
    connect_postgres()
    start_background_worker()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")), debug=False)
