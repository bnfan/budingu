"""Transactional email helpers for Budingu."""

from __future__ import annotations

from django.conf import settings
from django.core.mail import EmailMessage
from django.urls import reverse


def send_knock_invite_email(knock, invite, *, base_url: str | None = None) -> tuple[bool, str]:
    """Send an invitation email to an approved KnockRequest applicant.

    Returns (sent_ok, note_or_error).
    """
    welcome_msg = (getattr(knock, "welcome_message", "") or "").strip()
    if not welcome_msg:
        return False, "自定义欢迎语不能为空"

    site_url = (base_url or getattr(settings, "SITE_BASE_URL", "https://budingu.com")).rstrip("/")
    register_url = f"{site_url}{reverse('register')}?code={invite.code}"
    expire_hours = getattr(settings, "KNOCK_INVITE_EXPIRE_HOURS", 72)

    subject = "欢迎来到布丁谷 🍵 你的入谷邀请链接"
    body = (
        "你好，\n\n"
        f"{welcome_msg}\n\n"
        "点击下方链接即可直接注册入谷（已自动填入邀请码）：\n"
        f"{register_url}\n\n"
        f"邀请码：{invite.code}\n"
        f"有效期：{expire_hours} 小时内有效（若超时未注册可再次联系）。\n\n"
        "记得去定制一颗属于自己的 16×16 像素头像 :)\n\n"
        "—— bud · 布丁谷\n"
    )

    reply_to = []
    configured_reply_to = getattr(settings, "EMAIL_REPLY_TO", "").strip()
    if configured_reply_to:
        reply_to = [configured_reply_to]

    msg = EmailMessage(
        subject=subject,
        body=body,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "布丁谷 <bud@budingu.com>"),
        to=[knock.email],
        reply_to=reply_to,
    )
    try:
        msg.send(fail_silently=False)
    except Exception as exc:
        return False, str(exc)

    if getattr(settings, "EMAIL_BACKEND", "") == "django.core.mail.backends.console.EmailBackend":
        return True, "控制台模拟发信（未配置 RESEND_API_KEY）"
    return True, "已发送邮件"
