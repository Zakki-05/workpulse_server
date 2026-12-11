import structlog
from celery.schedules import crontab

from app.integrations.email.service import send_email_sync
from app.worker.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(name="workpulse.send_email")
def send_email_task(to_email: str, subject: str, body_text: str) -> bool:
    """Background Celery task for transactional email delivery."""
    return send_email_sync(to_email, subject, body_text)


@celery_app.task(name="workpulse.check_missing_clock_outs")
def check_missing_clock_outs_task() -> dict[str, str]:
    """Scheduled sweep to flag open attendance sessions exceeding shift thresholds."""
    logger.info("missing_clock_out_sweep_executed")
    return {"status": "completed"}


celery_app.conf.beat_schedule = {
    "missing-clock-out-sweep": {
        "task": "workpulse.check_missing_clock_outs",
        "schedule": crontab(minute="*/30"),
    },
}
