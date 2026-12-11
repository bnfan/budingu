from datetime import timedelta
import secrets
from urllib.parse import urlparse

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from .markdown_utils import render_markdown

PIXEL_ICON_CHOICES = [
    ("sprout", "嫩芽"),
    ("coffee", "咖啡"),
    ("terminal", "终端"),
    ("cat", "像素猫"),
    ("lantern", "灯笼"),
    ("spark", "火花"),
    ("book", "小书"),
    ("cloud", "云朵"),
]


def generate_invite_code() -> str:
    part1 = secrets.token_hex(2).upper()
    part2 = secrets.token_hex(2).upper()
    return f"BDG-{part1}-{part2}"


def default_invite_expiry():
    return timezone.now() + timedelta(days=14)


class User(AbstractUser):
    invited_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invitees",
        verbose_name="邀请人",
    )
    invite_quota = models.PositiveIntegerField(default=2, verbose_name="剩余邀请额度")
    pixel_icon = models.CharField(
        max_length=32,
        choices=PIXEL_ICON_CHOICES,
        default="sprout",
        verbose_name="像素信物",
    )
    working_on = models.CharField(
        max_length=140,
        blank=True,
        verbose_name="最近在折腾",
    )
    github_url = models.URLField(blank=True, verbose_name="GitHub 主页")
    blog_url = models.URLField(blank=True, verbose_name="个人博客")

    class Meta:
        verbose_name = "成员"
        verbose_name_plural = "成员"

    @property
    def pixel_icon_path(self) -> str:
        return f"icons/{self.pixel_icon}.svg"

    def invite_chain(self, max_depth: int = 16):
        """Return Lobsters-style invite lineage from root inviter to this user."""
        chain = []
        seen = set()
        curr = self
        while curr is not None and curr.pk not in seen and len(chain) < max_depth:
            seen.add(curr.pk)
            chain.append(curr)
            curr = curr.invited_by
        chain.reverse()
        return chain


class InviteCode(models.Model):
    code = models.CharField(
        max_length=32,
        unique=True,
        default=generate_invite_code,
        verbose_name="邀请码",
    )
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_invites",
        verbose_name="生成者",
    )
    used_by = models.OneToOneField(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="used_invite",
        verbose_name="使用者",
    )
    used_at = models.DateTimeField(null=True, blank=True, verbose_name="使用时间")
    expires_at = models.DateTimeField(
        default=default_invite_expiry,
        null=True,
        blank=True,
        verbose_name="过期时间",
    )
    note = models.CharField(max_length=120, blank=True, verbose_name="备注")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "邀请码"
        verbose_name_plural = "邀请码"

    def __str__(self) -> str:
        status = "已使用" if self.used_by_id else ("有效" if self.is_valid else "已过期")
        return f"{self.code} ({status})"

    @property
    def is_valid(self) -> bool:
        if self.used_by_id is not None:
            return False
        if self.expires_at and self.expires_at <= timezone.now():
            return False
        return True


class KnockRequest(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"

    STATUS_CHOICES = [
        (STATUS_PENDING, "待审核"),
        (STATUS_APPROVED, "已通过"),
        (STATUS_REJECTED, "已婉拒"),
    ]

    email = models.EmailField(verbose_name="联系邮箱")
    handle = models.CharField(max_length=32, blank=True, verbose_name="期望 ID")
    profile_url = models.URLField(verbose_name="GitHub / 博客链接")
    intro = models.TextField(max_length=400, verbose_name="两句自我介绍")
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
        verbose_name="审核状态",
    )
    invite_code = models.OneToOneField(
        InviteCode,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="knock_request",
        verbose_name="发放的邀请码",
    )
    reviewed_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_knocks",
        verbose_name="审核人",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name="审核时间")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="申请时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "敲门申请"
        verbose_name_plural = "敲门申请"

    def __str__(self) -> str:
        label = self.handle or self.email
        return f"{label} [{self.get_status_display()}]"


class Post(models.Model):
    TYPE_LINK = "link"
    TYPE_ASK = "ask"
    TYPE_SHOW = "show"
    TYPE_DISCUSS = "discuss"

    POST_TYPE_CHOICES = [
        (TYPE_LINK, "Link"),
        (TYPE_ASK, "Ask"),
        (TYPE_SHOW, "Show"),
        (TYPE_DISCUSS, "Discuss"),
    ]

    post_type = models.CharField(
        max_length=16,
        choices=POST_TYPE_CHOICES,
        default=TYPE_LINK,
        db_index=True,
        verbose_name="类型",
    )
    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="posts",
        verbose_name="作者",
    )
    title = models.CharField(max_length=160, verbose_name="标题")
    url = models.URLField(blank=True, verbose_name="外链 URL")
    body_md = models.TextField(blank=True, verbose_name="正文 (Markdown)")
    is_promoted = models.BooleanField(default=False, db_index=True, verbose_name="推上首页")
    is_draft = models.BooleanField(default=False, db_index=True, verbose_name="待审草稿")
    thanks_count = models.PositiveIntegerField(default=0, verbose_name="感谢数")
    bookmark_count = models.PositiveIntegerField(default=0, verbose_name="收藏数")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "帖子"
        verbose_name_plural = "帖子"

    def __str__(self) -> str:
        prefix = "[草稿] " if self.is_draft else ""
        return f"{prefix}[{self.get_post_type_display()}] {self.title}"

    def clean(self):
        super().clean()
        if self.post_type == self.TYPE_LINK and not self.url and not self.body_md:
            raise ValidationError("Link 类型的帖子至少需要填写外链 URL 或正文。")
        if self.post_type != self.TYPE_LINK and not self.body_md and not self.url:
            raise ValidationError("请填写正文内容或外链 URL。")

    @property
    def domain(self) -> str:
        if not self.url:
            return ""
        host = urlparse(self.url).netloc.lower()
        return host[4:] if host.startswith("www.") else host

    @property
    def body_html(self) -> str:
        return render_markdown(self.body_md)

    def gravity_score(self, now=None) -> float:
        """
        Rank = (thanks_count + 2 * bookmark_count + 1) / ((AgeHours + 2) ** 1.3)
        """
        now = now or timezone.now()
        age_hours = max(0.0, (now - self.created_at).total_seconds() / 3600.0)
        numerator = self.thanks_count + (2 * self.bookmark_count) + 1
        return numerator / ((age_hours + 2.0) ** 1.3)


class Comment(models.Model):
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="comments",
        verbose_name="帖子",
    )
    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="comments",
        verbose_name="作者",
    )
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="replies",
        verbose_name="主评",
    )
    reply_to_user = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="replied_comments",
        verbose_name="回复对象",
    )
    body_md = models.TextField(verbose_name="内容 (Markdown)")
    is_helpful = models.BooleanField(default=False, verbose_name="帮了大忙")
    is_folded = models.BooleanField(default=False, verbose_name="静默折叠")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        ordering = ["created_at"]
        verbose_name = "评论"
        verbose_name_plural = "评论"

    def __str__(self) -> str:
        return f"{self.author.username} on #{self.post_id}: {self.body_md[:30]}"

    def clean(self):
        super().clean()
        if self.parent_id:
            if self.parent_id == self.pk:
                raise ValidationError("评论不能回复自己。")
            if self.parent.post_id != self.post_id:
                raise ValidationError("父评论必须属于同一篇帖子。")
            if self.parent.parent_id is not None:
                raise ValidationError("评论最多只允许两级嵌套。")

    def save(self, *args, **kwargs):
        # Code-level hard lock: flatten any reply-to-reply to level 2 while keeping reply_to_user.
        if self.parent_id and self.parent.parent_id is not None:
            if not self.reply_to_user_id:
                self.reply_to_user = self.parent.author
            self.parent = self.parent.parent
        if self.parent_id and self.parent.post_id != self.post_id:
            raise ValidationError("父评论必须属于同一篇帖子。")
        super().save(*args, **kwargs)

    @property
    def body_html(self) -> str:
        return render_markdown(self.body_md)


class Reaction(models.Model):
    KIND_THANK = "thank"
    KIND_BOOKMARK = "bookmark"

    KIND_CHOICES = [
        (KIND_THANK, "感谢"),
        (KIND_BOOKMARK, "收藏"),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="reactions",
        verbose_name="用户",
    )
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="reactions",
        verbose_name="帖子",
    )
    kind = models.CharField(
        max_length=16,
        choices=KIND_CHOICES,
        verbose_name="类型",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "post", "kind"],
                name="uniq_user_post_reaction",
            )
        ]
        verbose_name = "正向反馈"
        verbose_name_plural = "正向反馈"

    def __str__(self) -> str:
        return f"{self.user.username} {self.kind} #{self.post_id}"

    @classmethod
    def toggle(cls, user: User, post: Post, kind: str) -> bool:
        """Atomically toggle thank/bookmark and sync Post counter. Returns active state."""
        if kind not in (cls.KIND_THANK, cls.KIND_BOOKMARK):
            raise ValueError(f"Unsupported reaction kind: {kind}")
        with transaction.atomic():
            existing = cls.objects.filter(user=user, post=post, kind=kind)
            if existing.exists():
                existing.delete()
                active = False
            else:
                cls.objects.create(user=user, post=post, kind=kind)
                active = True

            if kind == cls.KIND_THANK:
                post.thanks_count = cls.objects.filter(
                    post=post, kind=cls.KIND_THANK
                ).count()
                post.save(update_fields=["thanks_count"])
            else:
                post.bookmark_count = cls.objects.filter(
                    post=post, kind=cls.KIND_BOOKMARK
                ).count()
                post.save(update_fields=["bookmark_count"])
            return active
