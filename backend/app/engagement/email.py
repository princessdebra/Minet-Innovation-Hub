"""Email delivery behind a small provider abstraction.

EMAIL_PROVIDER=log       (default) write each message to var/outbox/*.eml and the log.
                         Safe for development: nothing leaves the machine.
EMAIL_PROVIDER=smtp      send through SMTP_HOST / SMTP_PORT / SMTP_USERNAME / SMTP_PASSWORD
                         (STARTTLS unless SMTP_STARTTLS=false). Works with Amazon SES SMTP,
                         SendGrid SMTP, Microsoft 365 and most relays.
EMAIL_PROVIDER=disabled  never send; deliveries are recorded as suppressed.

Credentials only ever come from the environment.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

from .. import config

log = logging.getLogger("minet.engagement.email")

APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:5173").rstrip("/")
EMAIL_FROM = os.getenv("EMAIL_FROM", "Minet Innovation Hub <innovation-hub@localhost>")


def provider_name() -> str:
    name = (os.getenv("EMAIL_PROVIDER") or "log").strip().lower()
    if name == "smtp" and os.getenv("SMTP_USERNAME") and not os.getenv("SMTP_PASSWORD"):
        # Configured for SMTP but the password has not been added yet: keep writing to the
        # local outbox rather than failing every delivery.
        return "log"
    return name


def redirect_address() -> str | None:
    """EMAIL_REDIRECT_TO: send every email to this one address (testing only)."""
    value = (os.getenv("EMAIL_REDIRECT_TO") or "").strip()
    return value or None


@dataclass
class OutgoingEmail:
    to: str
    subject: str
    text: str
    html: str
    unsubscribe_url: str


class EmailError(RuntimeError):
    pass


def _message(mail: OutgoingEmail) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = EMAIL_FROM
    msg["To"] = mail.to
    msg["Subject"] = mail.subject
    msg["Message-ID"] = f"<{uuid.uuid4().hex}@minet-innovation-hub>"
    msg["List-Unsubscribe"] = f"<{mail.unsubscribe_url}>"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(mail.text)
    msg.add_alternative(mail.html, subtype="html")
    return msg


def _masked(address: str) -> str:
    """j***@example.com: enough to tell messages apart without keeping the address in the log."""
    name, _, domain = (address or "").partition("@")
    return f"{name[:1]}***@{domain}" if domain else "***"


def send(mail: OutgoingEmail) -> str:
    """Send one message. Returns the provider message id. Raises EmailError on failure."""
    name = provider_name()
    redirect = redirect_address()
    if redirect and redirect.lower() != mail.to.lower():
        mail = OutgoingEmail(to=redirect, subject=f"[Test for {mail.to}] {mail.subject}",
                             text=mail.text, html=mail.html, unsubscribe_url=mail.unsubscribe_url)
    msg = _message(mail)
    if name == "log":
        outbox = config.BACKEND_ROOT / "var" / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        path = Path(outbox) / f"{msg['Message-ID'].strip('<>').split('@')[0]}.eml"
        path.write_bytes(bytes(msg))
        log.info("Email (log provider) to %s: %s -> %s", _masked(mail.to), mail.subject, path.name)
        return msg["Message-ID"]
    if name == "smtp":
        host = os.getenv("SMTP_HOST")
        if not host:
            raise EmailError("EMAIL_PROVIDER=smtp but SMTP_HOST is not set.")
        port = int(os.getenv("SMTP_PORT") or 587)
        try:
            with smtplib.SMTP(host, port, timeout=30) as smtp:
                if (os.getenv("SMTP_STARTTLS") or "true").lower() != "false":
                    smtp.starttls(context=ssl.create_default_context())
                if os.getenv("SMTP_USERNAME"):
                    smtp.login(os.getenv("SMTP_USERNAME"), os.getenv("SMTP_PASSWORD") or "")
                smtp.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            raise EmailError(f"SMTP send failed: {exc}") from exc
        return msg["Message-ID"]
    raise EmailError(f"Email provider '{name}' is disabled or unknown.")


def compose(*, to: str, name: str, subject: str, body: str, link: str | None,
            action: str | None, unsubscribe_token: str) -> OutgoingEmail:
    from html import escape
    url = f"{APP_BASE_URL}{link}" if link and link.startswith("/") else (link or APP_BASE_URL)
    unsubscribe = f"{APP_BASE_URL}/api/engagement/unsubscribe/{unsubscribe_token}"
    prefs = f"{APP_BASE_URL}/notifications/preferences"
    first = (name or "there").split()[0]
    text = (f"Hi {first},\n\n{body}\n\n{action or 'Open Minet Innovation Hub'}: {url}\n\n"
            f"Change which emails you get: {prefs}\nStop optional emails: {unsubscribe}\n")
    html = (
        "<div style=\"font-family:Segoe UI,Arial,sans-serif;max-width:520px;color:#111827\">"
        f"<p style=\"color:#E21A22;font-weight:600;margin:0 0 16px\">Minet Innovation Hub</p>"
        f"<p>Hi {escape(first)},</p><p>{escape(body)}</p>"
        f"<p><a href=\"{escape(url)}\" style=\"display:inline-block;background:#E21A22;"
        f"color:#fff;padding:10px 16px;border-radius:6px;text-decoration:none\">"
        f"{escape(action or 'Open Minet Innovation Hub')}</a></p>"
        f"<p style=\"font-size:12px;color:#6b7280\"><a href=\"{escape(prefs)}\">Email preferences</a>"
        f" &middot; <a href=\"{escape(unsubscribe)}\">Stop optional emails</a></p></div>")
    return OutgoingEmail(to=to, subject=subject, text=text, html=html,
                         unsubscribe_url=unsubscribe)
