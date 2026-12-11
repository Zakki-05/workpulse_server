import smtplib
from email.message import EmailMessage

import structlog

from app.core.config import get_settings

logger = structlog.get_logger(__name__)


def send_email_sync(to_email: str, subject: str, body_text: str) -> bool:
    """Send a transactional email via configured SMTP server (or log in dev)."""
    settings = get_settings()
    smtp_host = getattr(settings, "SMTP_HOST", "localhost")
    smtp_port = int(getattr(settings, "SMTP_PORT", 1025))
    from_email = getattr(settings, "SMTP_FROM_EMAIL", "noreply@workpulse.local")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_email
    msg["To"] = to_email
    msg.set_content(body_text)

    if settings.APP_ENV == "development" and smtp_host == "localhost":
        logger.info("email_dev_preview", to=to_email, subject=subject)
        return True

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("email_send_failed", to=to_email, error=str(exc))
        return False
