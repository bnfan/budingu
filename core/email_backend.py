"""Zero-dependency Django email backend using Resend's HTTPS API (port 443).

Avoids VPS outbound SMTP port-25 blocks and requires no extra Python packages.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


class ResendEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = getattr(settings, "RESEND_API_KEY", "").strip()
        self.timeout = getattr(settings, "EMAIL_TIMEOUT", 10) or 10

    def send_messages(self, email_messages) -> int:
        if not email_messages:
            return 0
        if not self.api_key:
            if not self.fail_silently:
                raise RuntimeError("RESEND_API_KEY is not configured.")
            return 0

        sent_count = 0
        for message in email_messages:
            if not message.to:
                continue
            try:
                self._send_one(message)
                sent_count += 1
            except Exception as exc:
                logger.warning("Resend send failed for %s: %s", message.to, exc)
                if not self.fail_silently:
                    raise
        return sent_count

    def _send_one(self, message) -> dict:
        from_email = message.from_email or getattr(
            settings, "DEFAULT_FROM_EMAIL", "布丁谷 <bud@budingu.com>"
        )
        payload: dict = {
            "from": from_email,
            "to": list(message.to),
            "subject": message.subject or "",
        }
        if message.cc:
            payload["cc"] = list(message.cc)
        if message.bcc:
            payload["bcc"] = list(message.bcc)

        reply_to = list(message.reply_to or [])
        default_reply_to = getattr(settings, "EMAIL_REPLY_TO", "").strip()
        if not reply_to and default_reply_to:
            reply_to = [default_reply_to]
        if reply_to:
            payload["reply_to"] = reply_to

        if getattr(message, "content_subtype", "plain") == "html":
            payload["html"] = message.body
        else:
            payload["text"] = message.body
            for content, mimetype in getattr(message, "alternatives", []):
                if mimetype == "text/html":
                    payload["html"] = content
                    break

        req = urllib.request.Request(
            RESEND_API_URL,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": "budingu-mail/1.0 (+https://budingu.com)",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Resend API HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Resend network error: {exc}") from exc
