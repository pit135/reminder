"""Pengiriman notifikasi ke grup Telegram.

Grup IFT 3.0 memakai fitur forum/topic, sehingga tiap divisi punya ruang
sendiri. Pesan diarahkan ke topic yang sesuai lewat `message_thread_id`,
dipetakan dari `Entity.code` pada laporan. Entity tanpa topic khusus jatuh
ke topic default.
"""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

API_URL = "https://api.telegram.org/bot{token}/sendMessage"
TIMEOUT = 10


def is_configured():
    """Telegram hanya aktif kalau token dan chat id terisi."""
    return bool(getattr(settings, "TELEGRAM_BOT_TOKEN", "")) and bool(
        getattr(settings, "TELEGRAM_CHAT_ID", "")
    )


def topic_for_entity(entity_code):
    """ID topic untuk sebuah entity, atau topic default kalau tidak dipetakan."""
    mapping = getattr(settings, "TELEGRAM_TOPIC_BY_ENTITY", {}) or {}
    default = getattr(settings, "TELEGRAM_DEFAULT_TOPIC_ID", None)
    if not entity_code:
        return default
    return mapping.get(entity_code, default)


def send_message(text, thread_id=None):
    """Kirim satu pesan. Mengembalikan True bila terkirim.

    Sengaja tidak melempar exception: pengingat yang gagal terkirim tidak boleh
    menggagalkan seluruh proses check_deadlines.
    """
    if not is_configured():
        logger.warning("Telegram belum dikonfigurasi, pesan dilewati.")
        return False

    payload = {
        "chat_id": settings.TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if thread_id:
        payload["message_thread_id"] = thread_id

    try:
        resp = requests.post(
            API_URL.format(token=settings.TELEGRAM_BOT_TOKEN),
            data=payload,
            timeout=TIMEOUT,
        )
        body = resp.json()
    except requests.RequestException as exc:
        logger.error("Gagal menghubungi Telegram: %s", exc)
        return False
    except ValueError:
        logger.error("Jawaban Telegram bukan JSON (HTTP %s)", resp.status_code)
        return False

    if not body.get("ok"):
        logger.error(
            "Telegram menolak pesan (thread=%s): %s",
            thread_id,
            body.get("description"),
        )
        return False

    return True
