"""Backend email Django yang mengirim lewat HTTP API Mailgun.

Dipakai supaya email sistem berangkat dari no-reply@dompetkilat.co.id melalui
domain mg.dompetkilat.co.id yang sudah terverifikasi, menggantikan SMTP Gmail
dengan akun pribadi.

Memakai HTTP API dan bukan SMTP karena yang tersedia di konfigurasi adalah API
key; kredensial SMTP Mailgun terpisah dan tidak kita punya.
"""

import logging

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

TIMEOUT = 15


class MailgunBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = getattr(settings, "MAILGUN_API_KEY", "")
        self.domain = getattr(settings, "MAILGUN_DOMAIN", "")
        self.api_base = getattr(settings, "MAILGUN_API_BASE", "https://api.mailgun.net")

    def _endpoint(self):
        return f"{self.api_base}/v3/{self.domain}/messages"

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        if not self.api_key or not self.domain:
            logger.error("Mailgun belum dikonfigurasi; email tidak dikirim.")
            if not self.fail_silently:
                raise ValueError("MAILGUN_API_KEY / MAILGUN_DOMAIN kosong")
            return 0

        sent = 0
        for message in email_messages:
            if self._send(message):
                sent += 1
        return sent

    def _send(self, message):
        recipients = list(message.to or [])
        if not recipients:
            return False

        data = {
            "from": message.from_email or getattr(settings, "DEFAULT_FROM_EMAIL", ""),
            "to": recipients,
            "subject": message.subject or "",
            "text": message.body or "",
        }
        if message.cc:
            data["cc"] = list(message.cc)
        if message.bcc:
            data["bcc"] = list(message.bcc)
        if getattr(message, "reply_to", None):
            data["h:Reply-To"] = ", ".join(message.reply_to)

        # send_mail(html_message=...) menghasilkan EmailMultiAlternatives, jadi
        # bagian HTML-nya diambil dari alternatives.
        for content, mimetype in getattr(message, "alternatives", []) or []:
            if mimetype == "text/html":
                data["html"] = content
                break
        if message.content_subtype == "html" and "html" not in data:
            data["html"] = message.body

        try:
            resp = requests.post(
                self._endpoint(),
                auth=("api", self.api_key),
                data=data,
                timeout=TIMEOUT,
            )
        except requests.RequestException as exc:
            logger.error("Gagal menghubungi Mailgun: %s", exc)
            if not self.fail_silently:
                raise
            return False

        if resp.status_code >= 300:
            logger.error(
                "Mailgun menolak email ke %s (HTTP %s): %s",
                recipients,
                resp.status_code,
                resp.text[:300],
            )
            if not self.fail_silently:
                raise RuntimeError(f"Mailgun HTTP {resp.status_code}")
            return False

        return True
