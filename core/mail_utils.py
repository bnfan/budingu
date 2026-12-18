"""Transactional email helpers for Budingu."""

from __future__ import annotations

from django.conf import settings
from django.core.mail import EmailMessage
from django.urls import reverse


def send_knock_invite_email(knock, invite, *, base_url: str | None = None) -> tuple[bool, str]:
    """Send an invitation email to an approved KnockRequest applicant.

    Returns (sent_ok, note_or_error).
    """
    site_url = (base_url or getattr(settings, "SITE_BASE_URL", "https://budingu.com")).rstrip("/")
    register_url = f"{site_url}{reverse('register')}?code={invite.code}"
    expire_hours = getattr(settings, "KNOCK_INVITE_EXPIRE_HOURS", 72)

    subject = "欢迎来到布丁谷 🍵 你的入谷邀请链接"
    body = (
        "你好，\n\n"
        "守谷人已经认真看过你的敲门介绍了，欢迎来到布丁谷——一个用 AI 技术开发产品、交流真实实践经验的小社区。\n\n"
        "茶已沏好，点击下方链接即可直接注册入谷（已自动填入邀请码）：\n"
        f"{register_url}\n\n"
        f"邀请码：{invite.code}\n"
        f"有效期：{expire_hours} 小时内有效（若超时未注册可再次联系）。\n\n"
        "入谷后可以先去「编辑资料」定制一颗属于自己的 16×16 像素头像，也欢迎聊聊你最近在折腾的产品或 AI 工具。\n\n"
        "—— bud · 布丁谷 (https://budingu.com)\n"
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
