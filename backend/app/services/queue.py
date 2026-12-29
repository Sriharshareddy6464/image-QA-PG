import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app.config import (
    CV_WORKER_CONCURRENCY,
    JOB_QUEUE_KEY,
    JOB_WORKER_ENABLED,
    REDIS_URL,
)

logger = logging.getLogger("imgqa.jobs")


class JobQueue:
    """Redis-backed job queue with an in-process executor fallback.

    FastAPI only enqueues job ids; every heavy document or computer-vision
    stage runs here, outside the request handler. Redis is used as a real
    queue when configured; without Redis the same executor keeps the app
    usable for local development.
    """

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=CV_WORKER_CONCURRENCY, thread_name_prefix="imgqa-worker"
        )
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._redis = None
        self._redis_failed = False
        self._started = False
        self._lock = threading.Lock()

    # ------------------------------------------------------------- lifecycle

    def start(self) -> None:
        if not JOB_WORKER_ENABLED or self._started:
            return
        with self._lock:
            if self._started:
                return
            self._started = True
        if self._connect():
            for index in range(CV_WORKER_CONCURRENCY):
                thread = threading.Thread(
                    target=self._redis_loop,
                    name=f"imgqa-queue-{index}",
                    daemon=True,
                )
                thread.start()
                self._threads.append(thread)
            logger.info("job queue: Redis workers=%s key=%s", CV_WORKER_CONCURRENCY, JOB_QUEUE_KEY)
        else:
            logger.info("job queue: Redis unavailable, using in-process executor")

    def stop(self) -> None:
        self._stop.set()
        self._executor.shutdown(wait=False, cancel_futures=True)
        client = self._redis
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    def _connect(self) -> bool:
        if not REDIS_URL:
            return False
        try:
            import redis

            client = redis.Redis.from_url(
                REDIS_URL,
                socket_connect_timeout=1.5,
                socket_timeout=2.0,
                decode_responses=True,
            )
            client.ping()
            self._redis = client
            return True
        except Exception as exc:
            self._redis_failed = True
            logger.warning("job queue: Redis connection failed (%s)", exc.__class__.__name__)
            return False

    # ---------------------------------------------------------------- public

    def enqueue(self, job_id: str) -> str:
        if self._redis is not None and not self._stop.is_set():
            try:
                self._redis.lpush(JOB_QUEUE_KEY, job_id)
                return "redis"
            except Exception as exc:
                logger.warning("job queue: push failed, falling back (%s)", exc.__class__.__name__)
                self._redis_failed = True
        self._executor.submit(run_job, job_id)
        return "local"

    def queue_depth(self) -> int | None:
        if self._redis is None:
            return None
        try:
            return int(self._redis.llen(JOB_QUEUE_KEY))
        except Exception:
            return None

    def mode(self) -> str:
        if self._redis is not None:
            return "redis"
        return "local"

    # --------------------------------------------------------------- internal

    def _redis_loop(self) -> None:
        client = self._redis
        while not self._stop.is_set() and client is not None:
            try:
                item = client.brpop(JOB_QUEUE_KEY, timeout=2)
            except Exception:
                time.sleep(1)
                continue
            if not item:
                continue
            _, job_id = item
            run_job(job_id)


def run_job(job_id: str) -> None:
    if job_id.startswith("query-run:"):
        from app.services.query_runs import execute_run

        try:
            execute_run(job_id.removeprefix("query-run:"))
        except Exception:
            logger.exception("query run %s crashed", job_id)
        return
    if job_id.startswith("query-recheck:"):
        from app.services.query_redo import execute_recheck

        try:
            execute_recheck(job_id.removeprefix("query-recheck:"))
        except Exception:
            logger.exception("query recheck %s crashed", job_id)
        return
    # Imported lazily: processing imports stores and the CV engine, which are
    # intentionally not loaded at FastAPI import time.
    from app.services.batch_processing import execute_job

    try:
        execute_job(job_id)
    except Exception:
        logger.exception("job %s crashed", job_id)


queue = JobQueue()
