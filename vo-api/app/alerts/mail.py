"""Sending the email. SmtpMailer is the only code that talks to a mail server; tests use FakeMailer and never reach the network."""

import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.config import Settings


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpMailer:
    def __init__(self, host: str, port: int, user: str, password: str, sender: str, starttls: bool):
        self.host, self.port, self.user, self.password, self.sender, self.starttls = host, port, user, password, sender, starttls

    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, to, subject
        msg.set_content(body)
        with smtplib.SMTP(self.host, self.port, timeout=20) as smtp:
            if self.starttls:
                smtp.starttls()
            if self.user:
                smtp.login(self.user, self.password)
            smtp.send_message(msg)


class FakeMailer:
    def __init__(self, fail: Exception | None = None):
        self.sent: list[tuple[str, str, str]] = []
        self.fail = fail

    def send(self, to: str, subject: str, body: str) -> None:
        if self.fail:
            raise self.fail
        self.sent.append((to, subject, body))


def build_mailer(s: Settings) -> Mailer | None:
    """None unless the alert path is switched on AND configured: then nothing is queued and nothing is sent."""
    if not s.alerts_ready:
        return None
    return SmtpMailer(s.smtp_host, s.smtp_port, s.smtp_user, s.smtp_password.get_secret_value(), s.smtp_from, s.smtp_starttls)
