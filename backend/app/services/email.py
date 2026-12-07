"""Outgoing email. No mail provider is configured yet, so messages are written
to the log. Swap the body of send_email for SMTP / a provider API later; the
callers do not change."""
import logging

log = logging.getLogger("eventpass.email")


def send_email(to: str, subject: str, body: str) -> None:
    log.info("EMAIL to=%s subject=%s\n%s", to, subject, body)
