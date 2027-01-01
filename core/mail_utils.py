"""Transactional email helpers for Budingu."""

from __future__ import annotations

from datetime import timedelta
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)


def send_knock_admin_notify_email(knock, *, base_url: str | None = None) -> tuple[bool, str]:
    """Notify the site owner by email whenever a new KnockRequest is submitted.

    Returns (sent_ok, note_or_error). Never raises so knock submission cannot fail.
    """
    raw_recipients = getattr(settings, "KNOCK_NOTIFY_EMAIL", "") or ""
    recipients = [addr.strip() for addr in raw_recipients.split(",") if addr.strip()]
    if not recipients:
        return False, "未配置通知邮箱"

    site_url = (base_url or getattr(settings, "SITE_BASE_URL", "https://budingu.com")).rstrip("/")
    review_url = f"{site_url}{reverse('admin:core_knockrequest_change', args=[knock.pk])}"
    admin_index_url = f"{site_url}{reverse('admin:index')}"
    created_bj = (knock.created_at or timezone.now()) + timedelta(hours=8)
    created_str = created_bj.strftime("%Y-%m-%d %H:%M")
    profile_line = (knock.profile_url or "").strip() or "（未填写）"
    ip_line = knock.submit_ip or "（未知）"

    subject = f"🚪 布丁谷新敲门申请：{knock.email}"
    body = (
        "布丁谷收到一条新的入谷申请：\n\n"
        f"申请人邮箱：{knock.email}\n"
        f"个人公开信息：{profile_line}\n"
        f"提交时间：{created_str} (UTC+8)\n"
        f"提交 IP：{ip_line}\n\n"
        "自我介绍：\n"
        f"{knock.intro}\n\n"
        "快捷审核入口：\n"
        f"{review_url}\n"
        f"全部待审列表：{admin_index_url}\n"
    )

    msg = EmailMessage(
        subject=subject,
        body=body,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "布丁谷 <bud@budingu.com>"),
        to=recipients,
        reply_to=[knock.email],
    )
    try:
        msg.send(fail_silently=False)
    except Exception as exc:
        logger.warning("Failed to send knock admin notify email for knock #%s: %s", knock.pk, exc)
        return False, str(exc)

    if getattr(settings, "EMAIL_BACKEND", "") == "django.core.mail.backends.console.EmailBackend":
        return True, "控制台模拟发信（未配置 RESEND_API_KEY）"
    return True, "已发送提醒邮件"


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
