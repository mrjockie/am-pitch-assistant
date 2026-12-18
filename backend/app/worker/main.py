"""Worker process: `python -m app.worker.main`. Polls the jobs table and runs handlers."""
import logging
import signal
import time

from app.config import get_settings
from app.db import SessionLocal
from app.worker import registry  # noqa: F401  (registers all job handlers)
from app.worker.queue import claim_next, run_job

log = logging.getLogger("worker")
_running = True


def _stop(*_):
    global _running
    _running = False


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    poll = get_settings().worker_poll_seconds
    log.info("Worker started")
    while _running:
        try:
            with SessionLocal() as db:
                job = claim_next(db)
                job_id = job.id if job else None
                job_type = job.type if job else None
        except Exception:
            log.exception("Could not claim a job; retrying")
            time.sleep(5)
            continue
        if job_id is None:
            time.sleep(poll)
            continue
        log.info("Running job %s (%s)", job_id, job_type)
        status = run_job(job_id)
        log.info("Job %s finished: %s", job_id, status.value)
    log.info("Worker stopped")


if __name__ == "__main__":
    main()
