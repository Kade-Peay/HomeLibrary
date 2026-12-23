"""Sending email through Gmail, or printing it to the log when Gmail isn't configured (local development)."""
import logging
import smtplib
from email.message import EmailMessage

from . import config

log = logging.getLogger("homelibrary.mail")

# Every email "sent" without Gmail configured is kept here, so tests (and you) can see what would have gone out.
OUTBOX: list[EmailMessage] = []


def gmail_configured() -> bool:
    return bool(config.GMAIL_ADDRESS and config.GMAIL_APP_PASSWORD)


def send_email(to: str | list[str], subject: str, body: str) -> bool:
    """Returns True if the email was sent (or logged). Never raises: a failed email shouldn't break a checkout."""
    recipients = [to] if isinstance(to, str) else list(to)
    if not recipients:
        return False

    msg = EmailMessage()
    msg["From"] = f"{config.LIBRARY_NAME} <{config.GMAIL_ADDRESS or 'library@localhost'}>"
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = subject
    msg.set_content(body)

    if not gmail_configured():
        OUTBOX.append(msg)
        log.warning("Gmail not configured; email NOT sent:\n%s", msg)
        print(f"\n----- EMAIL (not sent: Gmail not configured) -----\n{msg}\n-----", flush=True)
        return True

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
            smtp.login(config.GMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError):
        log.exception("Couldn't send email %r to %s", subject, recipients)
        return False
