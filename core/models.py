from datetime import timedelta
import hashlib
from pathlib import Path
import secrets
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from .avatar import avatar_config_hash, normalize_avatar_config
from .markdown_utils import render_markdown
from .trees import (
    TREE_ICON_VERSION,
    TREE_SPECIES_CHOICES,
    TREE_STAGE_CHOICES,
    TREE_STAGE_FRUIT,
    TREE_STAGE_GROWN,
    TREE_STAGE_SAPLING,
    TREE_STAGE_SEED,
    TREE_STAGE_SPROUT,
    TREE_STAGE_WITHERED,
    TREE_STAGES,
    is_mystic_species,
)


def generate_invite_code() -> str:
    """Generate a 48-bit random invite code (BDG-XXXX-XXXX-XXXX)."""
    part1 = secrets.token_hex(2).upper()
    part2 = secrets.token_hex(2).upper()
    part3 = secrets.token_hex(2).upper()
    return f"BDG-{part1}-{part2}-{part3}"


def default_invite_expiry():
    hours = getattr(settings, "INVITE_EXPIRE_HOURS", 24)
    return timezone.now() + timedelta(hours=hours)


def normalize_email_address(email: str) -> str:
    """Normalize email for anti-spam deduplication (strips +tag aliases)."""
    cleaned = (email or "").strip().lower()
    if "@" not in cleaned:
        return cleaned
    local, domain = cleaned.rsplit("@", 1)
    if "+" in local:
        local = local.split("+", 1)[0]
    if domain in ("gmail.com", "googlemail.com"):
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def email_is_registered(email: str) -> bool:
    """Return True if any User already holds this email (case, +alias, and Gmail-dot normalized)."""
    cleaned = (email or "").strip().lower()
    if not cleaned:
        return False
    if User.objects.filter(email__iexact=cleaned).exists():
        return True
    norm = normalize_email_address(cleaned)
    if "@" not in norm:
        return False
    _, domain = norm.rsplit("@", 1)
    if domain == "gmail.com":
        candidates = User.objects.filter(
            Q(email__iendswith="@gmail.com") | Q(email__iendswith="@googlemail.com")
        ).values_list("email", flat=True)
    else:
        candidates = User.objects.filter(email__iendswith=f"@{domain}").values_list("email", flat=True)
    return any(normalize_email_address(existing) == norm for existing in candidates)


class User(AbstractUser):
    ROLE_CREATOR = "creator"
    ROLE_PLAYER = "player"
    ROLE_CHOICES = [
        (ROLE_CREATOR, "种树人"),
        (ROLE_PLAYER, "试玩官"),
    ]

    role = models.CharField(
        max_length=16,
        choices=ROLE_CHOICES,
        default=ROLE_CREATOR,
        db_index=True,
        verbose_name="社区身份",
    )
    invited_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invitees",
        verbose_name="邀请人",
    )
    invite_quota = models.PositiveIntegerField(default=0, verbose_name="剩余邀请额度")
    invite_unlocked = models.BooleanField(default=False, verbose_name="已晋升 L2")
    invite_rewarded_inviter = models.BooleanField(default=False, verbose_name="已触发伯乐返码")
    invite_frozen_until = models.DateTimeField(null=True, blank=True, verbose_name="发码冻结截止")
    last_invite_refill_at = models.DateTimeField(null=True, blank=True, verbose_name="上次保底补码时间")
    invite_revoked = models.BooleanField(default=False, verbose_name="已永久收回邀请权")
    invite_strikes = models.PositiveIntegerField(default=0, verbose_name="受邀人违规累计次数")
    avatar_config = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="16×16 像素头像配置",
    )
    working_on = models.CharField(
        max_length=30,
        blank=True,
        verbose_name="最近在折腾",
    )
    website_url = models.URLField(blank=True, verbose_name="个人主页")
    showcase_name = models.CharField(max_length=60, blank=True, verbose_name="展柜作品名")
    showcase_tagline = models.CharField(max_length=120, blank=True, verbose_name="展柜作品简介")
    showcase_url = models.URLField(blank=True, verbose_name="展柜作品链接")
    notifications_read_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="上次已读提醒时间",
    )

    class Meta:
        verbose_name = "成员"
        verbose_name_plural = "成员"

    def save(self, *args, **kwargs):
        if self._state.adding and self.is_superuser and self.invite_quota == 0:
            self.invite_quota = getattr(settings, "FOUNDER_DEFAULT_INVITE_QUOTA", 100)
        if not self.avatar_config:
            self.avatar_config = normalize_avatar_config(None, seed=self.username or "budingu")
        else:
            self.avatar_config = normalize_avatar_config(self.avatar_config, seed=self.username or "budingu")
        super().save(*args, **kwargs)

    @property
    def normalized_avatar_config(self) -> dict[str, str]:
        return normalize_avatar_config(self.avatar_config, seed=self.username or "budingu")

    @property
    def avatar_hash(self) -> str:
        return avatar_config_hash(self.normalized_avatar_config)

    @property
    def avatar_url(self) -> str:
        return f"{reverse('user_avatar', args=[self.username])}?v={self.avatar_hash}"

    @property
    def website_display(self) -> str:
        if not self.website_url:
            return ""
        parsed = urlparse(self.website_url)
        host = parsed.netloc[4:] if parsed.netloc.lower().startswith("www.") else parsed.netloc
        path = parsed.path.rstrip("/")
        return f"{host}{path}" if host else self.website_url

    @property
    def is_creator(self) -> bool:
        return True

    @property
    def is_player(self) -> bool:
        return False

    @property
    def role_label(self) -> str:
        return "谷民"

    @property
    def staff_role_label(self) -> str:
        if not self.is_active:
            return ""
        if self.is_superuser:
            return "站长"
        if self.is_staff:
            return "管理员"
        return ""

    @property
    def tier_level(self) -> int:
        """Numeric trust ladder level (0=silent, 1=L1, 2=L2, 3=L3, 4=L4, 5=L5)."""
        if not self.is_active:
            return 0
        if self.is_in_silent_period:
            return 0
        if self.is_l5_keeper():
            return 5
        if self.is_l4_elder():
            return 4
        if self.is_l3_cultivator():
            return 3
        if self.is_staff or self.is_superuser:
            return 2 if self.is_l2_qualified() else 1
        if self.invite_unlocked and not self.invite_revoked and not self.is_invite_frozen:
            return 2
        return 1

    @property
    def member_tier_label(self) -> str:
        """Unified 5-tier member ladder for all Budingu residents:
        布丁小农 (L1) -> 布丁耕者 (L2) -> 布丁老农 (L3) -> 布丁长者 (L4) -> 守谷人 (L5).
        """
        if not self.is_active:
            return "已封禁"
        if self.is_in_silent_period:
            return "见习新客"
        lvl = self.tier_level
        if lvl >= 5:
            return "守谷人"
        if lvl == 4:
            return "布丁长者"
        if lvl == 3:
            return "布丁老农"
        if lvl == 2:
            return "布丁耕者"
        return "布丁小农"

    @property
    def member_type_label(self) -> str:
        if self.staff_role_label:
            return f"{self.staff_role_label} · {self.member_tier_label}"
        return self.member_tier_label

    @property
    def silent_until(self):
        hours = getattr(settings, "NEW_MEMBER_SILENT_HOURS", 24)
        return self.date_joined + timedelta(hours=hours)

    @property
    def is_in_silent_period(self) -> bool:
        if self.is_staff or self.is_superuser:
            return False
        hours = getattr(settings, "NEW_MEMBER_SILENT_HOURS", 24)
        if hours <= 0:
            return False
        return timezone.now() < self.silent_until

    @property
    def settled_days(self) -> float:
        """Full days elapsed since graduating from the 24h L0 silent period."""
        delta = timezone.now() - self.silent_until
        return max(0.0, delta.total_seconds() / 86400.0)

    @property
    def can_give_thanks(self) -> bool:
        """L0 布丁新客 (first 24h) cannot give 热茶, but can still bookmark."""
        if not self.is_active:
            return False
        return not self.is_in_silent_period

    @property
    def silent_remaining_text(self) -> str:
        delta = self.silent_until - timezone.now()
        total_minutes = max(0, int(delta.total_seconds() // 60))
        hours, minutes = divmod(total_minutes, 60)
        if hours > 0:
            return f"{hours} 小时 {minutes} 分钟"
        return f"{max(1, minutes)} 分钟"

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

    @property
    def is_invite_frozen(self) -> bool:
        return bool(self.invite_frozen_until and timezone.now() < self.invite_frozen_until)

    def unique_thankers_count(self) -> int:
        """Number of distinct non-self members who gave 热茶 to this user's posts or comments."""
        post_thankers = set(
            Reaction.objects.filter(
                post__author_id=self.pk,
                post__is_draft=False,
                kind=Reaction.KIND_THANK,
            )
            .exclude(user_id=self.pk)
            .values_list("user_id", flat=True)
        )
        comment_thankers = set(
            CommentThank.objects.filter(
                comment__author_id=self.pk,
                comment__is_folded=False,
                comment__post__is_draft=False,
            )
            .exclude(user_id=self.pk)
            .values_list("user_id", flat=True)
        )
        return len(post_thankers | comment_thankers)

    def total_received_thanks(self) -> int:
        """Cumulative non-self '热茶' thanks across published posts and non-folded comments."""
        post_thanks = (
            Reaction.objects.filter(
                post__author_id=self.pk,
                post__is_draft=False,
                kind=Reaction.KIND_THANK,
            )
            .exclude(user_id=self.pk)
            .count()
        )
        comment_thanks = (
            CommentThank.objects.filter(
                comment__author_id=self.pk,
                comment__is_folded=False,
                comment__post__is_draft=False,
            )
            .exclude(user_id=self.pk)
            .count()
        )
        return post_thanks + comment_thanks

    def total_given_thanks(self) -> int:
        """Cumulative non-self '热茶' given by this member to others' posts and comments."""
        post_given = (
            Reaction.objects.filter(
                user_id=self.pk,
                post__is_draft=False,
                kind=Reaction.KIND_THANK,
            )
            .exclude(post__author_id=self.pk)
            .count()
        )
        comment_given = (
            CommentThank.objects.filter(
                user_id=self.pk,
                comment__is_folded=False,
                comment__post__is_draft=False,
            )
            .exclude(comment__author_id=self.pk)
            .count()
        )
        return post_given + comment_given

    def adopted_feedback_count(self) -> int:
        """Number of non-self TreeNotes authored by this user and adopted by tree owners."""
        return (
            TreeNote.objects.filter(author_id=self.pk, is_folded=False, is_adopted=True)
            .exclude(tree__owner_id=self.pk)
            .count()
        )

    def watered_trees_count(self) -> int:
        """Distinct trees watered by this user."""
        return TreeWater.objects.filter(user_id=self.pk).values("tree_id").distinct().count()

    def unique_waterers_count(self) -> int:
        """Distinct non-self members who watered this user's trees."""
        return (
            TreeWater.objects.filter(tree__owner_id=self.pk)
            .exclude(user_id=self.pk)
            .values("user_id")
            .distinct()
            .count()
        )

    def total_received_waters(self) -> int:
        """Cumulative non-self waters received across all of this user's trees."""
        return TreeWater.objects.filter(tree__owner_id=self.pk).exclude(user_id=self.pk).count()

    def unique_supporters_count(self) -> int:
        """Distinct non-self supporters across 热茶 and tree watering (Creator progression)."""
        post_thankers = set(
            Reaction.objects.filter(
                post__author_id=self.pk,
                post__is_draft=False,
                kind=Reaction.KIND_THANK,
            )
            .exclude(user_id=self.pk)
            .values_list("user_id", flat=True)
        )
        comment_thankers = set(
            CommentThank.objects.filter(
                comment__author_id=self.pk,
                comment__is_folded=False,
                comment__post__is_draft=False,
            )
            .exclude(user_id=self.pk)
            .values_list("user_id", flat=True)
        )
        waterers = set(
            TreeWater.objects.filter(tree__owner_id=self.pk)
            .exclude(user_id=self.pk)
            .values_list("user_id", flat=True)
        )
        return len(post_thankers | comment_thankers | waterers)

    def total_received_support(self) -> int:
        """Cumulative non-self 热茶 + tree waters received (Creator progression)."""
        return self.total_received_thanks() + self.total_received_waters()

    def active_interaction_days(self) -> int:
        """Count of distinct local calendar days with positive site interactions."""
        timestamps = []
        timestamps.extend(
            Reaction.objects.filter(user_id=self.pk, kind=Reaction.KIND_THANK)
            .exclude(post__author_id=self.pk)
            .values_list("created_at", flat=True)
        )
        timestamps.extend(
            CommentThank.objects.filter(user_id=self.pk)
            .exclude(comment__author_id=self.pk)
            .values_list("created_at", flat=True)
        )
        timestamps.extend(
            Post.objects.filter(author_id=self.pk, is_draft=False).values_list("created_at", flat=True)
        )
        timestamps.extend(
            Comment.objects.filter(author_id=self.pk, is_folded=False).values_list("created_at", flat=True)
        )
        timestamps.extend(
            TreeWater.objects.filter(user_id=self.pk).values_list("created_at", flat=True)
        )
        timestamps.extend(
            TreeNote.objects.filter(author_id=self.pk, is_folded=False).values_list("created_at", flat=True)
        )
        return len({timezone.localtime(ts).date() for ts in timestamps if ts is not None})

    def has_moderation_violation(self) -> bool:
        """True if this member has any auto-hidden post or folded comment."""
        hide_threshold = getattr(settings, "FLAG_HIDE_THRESHOLD", 3)
        has_hidden_post = Post.objects.filter(
            author_id=self.pk, is_draft=False, flag_exempt=False, flags_count__gte=hide_threshold
        ).exists()
        if has_hidden_post:
            return True
        return Comment.objects.filter(author_id=self.pk, is_folded=True).exists()

    def is_active_member(self) -> bool:
        """
        Backend active-member qualification (triggers 伯乐返码):
        1. Active, past silent period, settled >= 7 days, active on >= 3 distinct calendar days
        2. Given >= 3 non-self 热茶
        3. Clean record: not revoked/frozen, no auto-hidden posts, no folded comments
        """
        if not self.is_active or self.is_in_silent_period or self.invite_revoked or self.is_invite_frozen:
            return False
        min_settled = getattr(settings, "ACTIVE_MEMBER_SETTLED_DAYS", 7)
        min_days = getattr(settings, "ACTIVE_MEMBER_MIN_DAYS", 3)
        min_given = getattr(settings, "ACTIVE_MEMBER_MIN_THANKS_GIVEN", 3)
        if self.settled_days < min_settled or self.active_interaction_days() < min_days:
            return False
        if self.has_moderation_violation():
            return False
        return self.total_given_thanks() >= min_given

    def graduated_invitees_count(self) -> int:
        """Count of active direct invitees who became L2 布丁耕者 or 活跃谷民."""
        direct = User.objects.filter(invited_by_id=self.pk, is_active=True)
        count = 0
        for child in direct:
            if child.invite_unlocked or child.is_active_member():
                count += 1
        return count

    def has_banned_invitee(self) -> bool:
        return self.invite_strikes > 0

    def is_l2_qualified(self) -> bool:
        if not self.is_active or self.is_in_silent_period or self.invite_revoked or self.is_invite_frozen:
            return False
        min_days = getattr(settings, "L2_SETTLED_DAYS", 10)
        if self.settled_days < min_days:
            return False
        min_thankers = getattr(settings, "L2_UNIQUE_THANKERS", 5)
        min_adopted = getattr(settings, "PLAYER_L2_ADOPTED_FEEDBACK", 5)
        return (
            self.unique_supporters_count() >= min_thankers
            or self.adopted_feedback_count() >= min_adopted
        )

    def is_l3_cultivator(self) -> bool:
        """Unified L3 布丁老农 qualification (30d settled + clean record):
        >=30 thanks/waters from >=10 unique supporters OR >=15 adopted feedbacks.
        """
        if not self.is_active or self.is_in_silent_period or self.invite_revoked or self.is_invite_frozen:
            return False
        min_days = getattr(settings, "L3_SETTLED_DAYS", 30)
        if self.settled_days < min_days or self.has_moderation_violation():
            return False
        min_thanks = getattr(settings, "L3_MIN_THANKS", 30)
        min_thankers = getattr(settings, "L3_UNIQUE_THANKERS", 10)
        min_adopted = getattr(settings, "PLAYER_L3_ADOPTED_FEEDBACK", 15)
        return (
            (
                self.total_received_support() >= min_thanks
                and self.unique_supporters_count() >= min_thankers
            )
            or self.adopted_feedback_count() >= min_adopted
        )

    def has_recent_activity(self, days: int = 30) -> bool:
        since = timezone.now() - timedelta(days=days)
        return (
            Reaction.objects.filter(
                user_id=self.pk, kind=Reaction.KIND_THANK, created_at__gte=since
            )
            .exclude(post__author_id=self.pk)
            .exists()
            or CommentThank.objects.filter(user_id=self.pk, created_at__gte=since)
            .exclude(comment__author_id=self.pk)
            .exists()
            or Post.objects.filter(author_id=self.pk, is_draft=False, created_at__gte=since).exists()
            or Comment.objects.filter(author_id=self.pk, is_folded=False, created_at__gte=since).exists()
            or TreeWater.objects.filter(user_id=self.pk, created_at__gte=since).exists()
            or TreeNote.objects.filter(author_id=self.pk, is_folded=False, created_at__gte=since).exists()
        )

    def try_fallback_refill_invite(self) -> bool:
        """
        15-day fallback refill: if an L2/L3 member has 0 quota (e.g. their invitee stayed quiet),
        refill 1 code once >= 15 days have passed since their last used invite & last refill,
        provided they were active in the last 15 days and are not frozen/revoked.
        """
        if (
            not self.is_active
            or self.is_staff
            or self.is_superuser
            or not self.invite_unlocked
            or self.invite_revoked
            or self.is_invite_frozen
            or self.invite_quota > 0
        ):
            return False

        refill_days = getattr(settings, "INVITE_FALLBACK_REFILL_DAYS", 15)
        now = timezone.now()
        cutoff = now - timedelta(days=refill_days)

        if self.last_invite_refill_at and self.last_invite_refill_at > cutoff:
            return False

        last_used = (
            InviteCode.objects.filter(created_by_id=self.pk, used_by__isnull=False)
            .order_by("-used_at")
            .first()
        )
        if last_used and last_used.used_at and last_used.used_at > cutoff:
            return False

        if not self.has_recent_activity(days=refill_days):
            return False

        cap = self.invite_cap
        with transaction.atomic():
            locked = User.objects.select_for_update().get(pk=self.pk)
            if (
                locked.invite_quota > 0
                or locked.invite_revoked
                or locked.is_invite_frozen
                or (locked.last_invite_refill_at and locked.last_invite_refill_at > cutoff)
            ):
                return False
            locked.invite_quota = min(cap, locked.invite_quota + 1)
            locked.last_invite_refill_at = now
            locked.save(update_fields=["invite_quota", "last_invite_refill_at"])
            self.invite_quota = locked.invite_quota
            self.last_invite_refill_at = now
            return True

    def invited_l3_count(self) -> int:
        """Count of active direct invitees who have reached L3 布丁老农 or above."""
        direct = list(User.objects.filter(invited_by_id=self.pk, is_active=True))
        if not direct:
            return 0
        return sum(1 for child in direct if child.is_l3_cultivator())

    def is_l4_elder(self) -> bool:
        """L4 布丁长者: clean L3 布丁老农 who invited >10 L3 布丁老农 members."""
        if not self.is_l3_cultivator():
            return False
        threshold = getattr(settings, "L4_MIN_INVITED_L3", 10)
        if User.objects.filter(invited_by_id=self.pk, is_active=True).count() <= threshold:
            return False
        return self.invited_l3_count() > threshold

    def is_l5_keeper(self) -> bool:
        """L5 守谷人: clean L3 布丁老农 who invited >100 L3 布丁老农 members."""
        if not self.is_l3_cultivator():
            return False
        threshold = getattr(settings, "L5_MIN_INVITED_L3", 100)
        if User.objects.filter(invited_by_id=self.pk, is_active=True).count() <= threshold:
            return False
        return self.invited_l3_count() > threshold

    @property
    def invite_cap(self) -> int:
        if self.is_staff or self.is_superuser:
            return max(getattr(settings, "FOUNDER_DEFAULT_INVITE_QUOTA", 100), self.invite_quota)
        if self.is_l5_keeper():
            return getattr(settings, "L5_INVITE_CAP", 10)
        if self.is_l4_elder():
            return getattr(settings, "L4_INVITE_CAP", 3)
        if self.is_l3_cultivator():
            return getattr(settings, "L3_INVITE_CAP", 1)
        return getattr(settings, "L2_INVITE_CAP", 1)

    @property
    def can_flag_posts(self) -> bool:
        """L3 布丁老农 and staff can use community flagging."""
        if not self.is_active:
            return False
        if self.is_staff or self.is_superuser:
            return True
        return self.is_l3_cultivator()

    @property
    def can_showcase_project(self) -> bool:
        """L3 布丁老农 and staff unlock the 1-project profile showcase."""
        if not self.is_active:
            return False
        if self.is_staff or self.is_superuser:
            return True
        return self.is_l3_cultivator()

    @property
    def max_active_trees(self) -> int:
        """Tiered active game-tree quota for all active residents: L1 布丁小农=3, L2 布丁耕者=6, L3 布丁老农=12."""
        if not self.is_active:
            return 0
        if self.is_l3_cultivator():
            return 12
        if self.invite_unlocked and not self.invite_revoked and not self.is_invite_frozen:
            return 6
        return 3

    def active_trees_count(self) -> int:
        return self.project_trees.exclude(stage=ProjectTree.STAGE_WITHERED).count()

    def can_plant_tree(self) -> bool:
        return self.active_trees_count() < self.max_active_trees

    def grant_invite_quota(self, amount: int = 1) -> int:
        """Atomically add invite quota up to this user's tier cap (unified cap = 1 for L2/L3)."""
        if amount <= 0 or self.invite_revoked or self.is_invite_frozen:
            return 0
        cap = self.invite_cap
        with transaction.atomic():
            locked = User.objects.select_for_update().get(pk=self.pk)
            if locked.invite_revoked or locked.is_invite_frozen:
                return 0
            if not locked.is_staff and locked.invite_quota >= cap:
                return 0
            new_quota = (
                locked.invite_quota + amount
                if locked.is_staff
                else min(cap, locked.invite_quota + amount)
            )
            added = new_quota - locked.invite_quota
            if added > 0:
                locked.invite_quota = new_quota
                locked.save(update_fields=["invite_quota"])
                self.invite_quota = new_quota
            return added

    def reward_inviter_if_eligible(self) -> bool:
        """
        伯乐返码: Once an invitee becomes an 活跃谷民
        (10d + 3 active days + 5 given thanks + no violations), automatically
        return 1 invite code to their inviter (up to inviter's unified cap of 1).
        """
        if not self.invited_by_id or self.invite_rewarded_inviter:
            return False
        if not self.is_active_member():
            return False

        with transaction.atomic():
            updated = User.objects.filter(
                pk=self.pk,
                invite_rewarded_inviter=False,
                invited_by__isnull=False,
            ).update(invite_rewarded_inviter=True)
            if not updated:
                return False
            self.invite_rewarded_inviter = True
            inviter = User.objects.filter(pk=self.invited_by_id, is_active=True).first()
            if inviter is not None:
                inviter.grant_invite_quota(1)
                inviter.try_unlock_invites()
            return True

    def try_unlock_invites(self) -> bool:
        """
        Sync L2 布丁耕者 / L3 布丁老农 progression & 伯乐返码 idempotently:
        - L2 (10 settled days + 5 unique thankers): unlock invite privilege (quota -> 1)
        - 伯乐返码: triggered when invitee becomes 活跃谷民 (7d + 3 active days + 3 given thanks + clean record)
        - L3 布丁老农 (30d + 30 thanks from >=10 thankers + no violations): [标记], 1-project showcase (unified invite cap 1)
        """
        progressed = False
        if not self.invite_unlocked and not self.is_staff and not self.is_superuser:
            if self.is_l2_qualified():
                l2_cap = getattr(settings, "L2_INVITE_CAP", 1)
                with transaction.atomic():
                    locked = User.objects.select_for_update().get(pk=self.pk)
                    if not locked.invite_unlocked and not locked.invite_revoked and not locked.is_invite_frozen:
                        locked.invite_unlocked = True
                        locked.invite_quota = max(locked.invite_quota, l2_cap)
                        locked.save(update_fields=["invite_unlocked", "invite_quota"])
                        self.invite_unlocked = True
                        self.invite_quota = locked.invite_quota
                        progressed = True

        self.reward_inviter_if_eligible()

        if self.try_fallback_refill_invite():
            progressed = True

        return progressed

    def ban_with_soft_accountability(self) -> str:
        """
        Ban an abusive account with fair time-bounded inviter accountability:
        - If banned within INVITE_LIABILITY_WINDOW_DAYS (30d) of joining:
          do NOT ban inviter; place inviter into an automatic 30-day invite cooldown
          (auto-recovers without appeal).
        - If banned after 30d: do NOT penalize inviter.
        - Malicious selling/flooding can still be manually revoked by staff.
        """
        window_days = getattr(settings, "INVITE_LIABILITY_WINDOW_DAYS", 30)
        freeze_days = getattr(settings, "INVITE_COOLDOWN_FREEZE_DAYS", 30)
        now = timezone.now()
        with transaction.atomic():
            self.is_active = False
            self.invite_quota = 0
            self.invite_revoked = True
            self.save(update_fields=["is_active", "invite_quota", "invite_revoked"])
            InviteCode.objects.filter(created_by=self, used_by__isnull=True).update(expires_at=now)

            if not self.invited_by_id:
                return f"已封禁 {self.username}（无上级邀请人）。"

            inviter = User.objects.select_for_update().filter(pk=self.invited_by_id).first()
            if inviter is None or inviter.is_staff or inviter.is_superuser:
                return f"已封禁 {self.username}。"

            joined_age = now - self.date_joined
            if joined_age > timedelta(days=window_days):
                return f"已封禁 {self.username}（入谷已满 {window_days} 天，不株连邀请人 {inviter.username}）。"

            inviter.invite_strikes += 1
            inviter.invite_frozen_until = now + timedelta(days=freeze_days)
            inviter.save(update_fields=["invite_strikes", "invite_frozen_until"])
            InviteCode.objects.filter(
                created_by=inviter, used_by__isnull=True, expires_at__gt=now
            ).update(expires_at=now)
            return f"已封禁 {self.username}；其邀请人 {inviter.username} 已自动进入 {freeze_days} 天邀请冷静期（到期自动恢复）。"

    def reply_notifications_queryset(self):
        """Visible replies to this user's published posts or direct replies to this user."""
        return (
            Comment.objects.filter(is_folded=False, post__is_draft=False)
            .filter(Q(post__author_id=self.pk) | Q(reply_to_user_id=self.pk))
            .exclude(author_id=self.pk)
            .select_related("author", "post", "reply_to_user")
            .order_by("-created_at")
        )

    def tree_note_notifications_queryset(self):
        """Visible feedback notes left by other residents under this user's trees."""
        return (
            TreeNote.objects.filter(is_folded=False, tree__owner_id=self.pk)
            .exclude(author_id=self.pk)
            .select_related("author", "tree")
            .order_by("-created_at")
        )

    def adopted_feedback_notifications_queryset(self):
        """Feedback notes by this user that were adopted by a tree owner."""
        return (
            TreeNote.objects.filter(
                is_folded=False,
                author_id=self.pk,
                is_adopted=True,
                adopted_at__isnull=False,
            )
            .exclude(tree__owner_id=self.pk)
            .select_related("tree", "tree__owner")
            .order_by("-adopted_at")
        )

    def unread_notifications_count(self) -> int:
        reply_qs = self.reply_notifications_queryset()
        tree_qs = self.tree_note_notifications_queryset()
        adopted_qs = self.adopted_feedback_notifications_queryset()
        if self.notifications_read_at:
            reply_qs = reply_qs.filter(created_at__gt=self.notifications_read_at)
            tree_qs = tree_qs.filter(created_at__gt=self.notifications_read_at)
            adopted_qs = adopted_qs.filter(adopted_at__gt=self.notifications_read_at)
        return reply_qs.count() + tree_qs.count() + adopted_qs.count()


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


DEFAULT_KNOCK_WELCOME_MESSAGE = "欢迎入住布丁谷"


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
    normalized_email = models.CharField(
        max_length=254,
        blank=True,
        db_index=True,
        verbose_name="归一化邮箱",
    )
    submit_ip = models.GenericIPAddressField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="提交 IP",
    )
    profile_url = models.CharField(max_length=255, blank=True, verbose_name="个人公开信息")
    intro = models.TextField(max_length=200, verbose_name="三句以内自我介绍")
    welcome_message = models.TextField(
        max_length=500,
        default=DEFAULT_KNOCK_WELCOME_MESSAGE,
        verbose_name="自定义欢迎语",
        help_text="发送邀请邮件时的个性化开场白（必填，不能为空；默认：欢迎入住布丁谷）。",
    )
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
        return f"{self.email} [{self.get_status_display()}]"

    def clean(self):
        super().clean()
        if not (self.welcome_message or "").strip():
            raise ValidationError({"welcome_message": "自定义欢迎语不能为空。"})

    def save(self, *args, **kwargs):
        self.normalized_email = normalize_email_address(self.email)
        if self.welcome_message is not None:
            self.welcome_message = self.welcome_message.strip()
        super().save(*args, **kwargs)


class ProjectTree(models.Model):
    STAGE_SEED = TREE_STAGE_SEED
    STAGE_SPROUT = TREE_STAGE_SPROUT
    STAGE_SAPLING = TREE_STAGE_SAPLING
    STAGE_GROWN = TREE_STAGE_GROWN
    STAGE_FRUIT = TREE_STAGE_FRUIT
    STAGE_WITHERED = TREE_STAGE_WITHERED

    STAGE_CHOICES = TREE_STAGE_CHOICES
    SPECIES_CHOICES = TREE_SPECIES_CHOICES

    GENRE_LOGIC = "logic"
    GENRE_SPATIAL = "spatial"
    GENRE_RULE = "rule"
    GENRE_DEDUCTION = "deduction"
    GENRE_WORD = "word"
    GENRE_MATH = "math"
    GENRE_CASUAL = "casual"
    GENRE_CHOICES = [
        (GENRE_LOGIC, "逻辑推演"),
        (GENRE_SPATIAL, "空间推箱"),
        (GENRE_RULE, "规则探索"),
        (GENRE_DEDUCTION, "推理侦探"),
        (GENRE_WORD, "文字密码"),
        (GENRE_MATH, "数学几何"),
        (GENRE_CASUAL, "轻量脑洞"),
    ]

    PLAY_WEB_HOSTED = "web_hosted"
    PLAY_WEB_EXTERNAL = "web_external"
    PLAY_DESKTOP = "desktop"
    PLAY_MOBILE = "mobile"
    PLAY_CONCEPT = "concept"
    PLAY_MODE_CHOICES = [
        (PLAY_WEB_HOSTED, "站内直玩"),
        (PLAY_WEB_EXTERNAL, "浏览器直玩"),
        (PLAY_DESKTOP, "桌面 / 主机"),
        (PLAY_MOBILE, "移动端"),
        (PLAY_CONCEPT, "开发中原型"),
    ]

    DIFFICULTY_EASY = "easy"
    DIFFICULTY_MEDIUM = "medium"
    DIFFICULTY_HARD = "hard"
    DIFFICULTY_CHOICES = [
        (DIFFICULTY_EASY, "轻松"),
        (DIFFICULTY_MEDIUM, "烧脑"),
        (DIFFICULTY_HARD, "硬核"),
    ]

    SOURCE_ORIGINAL = "original"
    SOURCE_CURATED = "curated"
    SOURCE_CHOICES = [
        (SOURCE_ORIGINAL, "谷民原创"),
        (SOURCE_CURATED, "精选收录"),
    ]

    owner = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="project_trees",
        verbose_name="种树人",
    )
    name = models.CharField(max_length=20, verbose_name="游戏 / 项目名称")
    tagline = models.CharField(max_length=60, verbose_name="一句话玩法简介")
    url = models.URLField(blank=True, verbose_name="试玩 / 项目链接")
    url_locked = models.BooleanField(
        default=False,
        verbose_name="对外隐藏试玩链接（加锁）",
        help_text="勾选后除树主本人外，其他人只能看到「链接已保密」锁标，看不到真实地址。",
    )
    genre = models.CharField(
        max_length=16,
        choices=GENRE_CHOICES,
        default=GENRE_LOGIC,
        db_index=True,
        verbose_name="益智类型",
    )
    play_mode = models.CharField(
        max_length=16,
        choices=PLAY_MODE_CHOICES,
        default=PLAY_WEB_EXTERNAL,
        db_index=True,
        verbose_name="游玩方式",
    )
    play_slug = models.SlugField(
        max_length=40,
        blank=True,
        default="",
        verbose_name="站内直玩标识（slug）",
        help_text="填写后将直通 /play/<slug>/ 站内游乐场（对应 static/games/<slug>/index.html）。",
    )
    difficulty = models.CharField(
        max_length=16,
        choices=DIFFICULTY_CHOICES,
        default=DIFFICULTY_MEDIUM,
        verbose_name="烧脑程度",
    )
    source_kind = models.CharField(
        max_length=16,
        choices=SOURCE_CHOICES,
        default=SOURCE_ORIGINAL,
        db_index=True,
        verbose_name="来源类型",
    )
    species = models.CharField(
        max_length=16,
        choices=SPECIES_CHOICES,
        default="maple",
        verbose_name="树种",
    )
    stage = models.CharField(
        max_length=16,
        choices=STAGE_CHOICES,
        default=STAGE_SEED,
        db_index=True,
        verbose_name="生命阶段",
    )
    started_on = models.DateField(
        default=timezone.localdate,
        verbose_name="播种 · 启动日期",
    )
    archived_on = models.DateField(
        null=True,
        blank=True,
        verbose_name="枯木 · 归档日期",
    )
    epitaph = models.TextField(
        max_length=200,
        blank=True,
        verbose_name="枯木寄语 / 复盘",
    )
    water_count = models.PositiveIntegerField(default=0, verbose_name="累计浇水数")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="记录创建时间")
    stage_updated_at = models.DateTimeField(default=timezone.now, db_index=True, verbose_name="最近生长时间")
    archived_at = models.DateTimeField(null=True, blank=True, verbose_name="归档操作时间")

    class Meta:
        ordering = ["-stage_updated_at", "-created_at"]
        verbose_name = "谷林项目树"
        verbose_name_plural = "谷林项目树"

    def __str__(self) -> str:
        return f"{self.name} ({self.get_stage_display()}) · {self.owner.username}"

    def get_absolute_url(self) -> str:
        return reverse("tree_detail", args=[self.pk])

    @property
    def is_archived(self) -> bool:
        return self.stage == self.STAGE_WITHERED

    @property
    def is_active(self) -> bool:
        return not self.is_archived

    @property
    def is_mystic(self) -> bool:
        return is_mystic_species(self.species)

    @property
    def has_locked_url(self) -> bool:
        return bool(self.url and (self.url_locked or self.is_mystic))

    def can_view_url(self, user) -> bool:
        if not self.url:
            return False
        if not (self.url_locked or self.is_mystic):
            return True
        if user is not None and getattr(user, "is_authenticated", False):
            return user.pk == self.owner_id
        return False

    @property
    def custom_game_icon_url(self) -> str:
        slug = (self.play_slug or "").strip()
        if not slug:
            return ""
        games_root = (Path(settings.BASE_DIR) / "static" / "games").resolve()
        icon_file = (games_root / slug / "icon.png").resolve()
        try:
            if not icon_file.is_relative_to(games_root) or not icon_file.is_file():
                return ""
            digest = hashlib.sha256(icon_file.read_bytes()).hexdigest()[:8]
        except OSError:
            return ""
        return f"{settings.STATIC_URL}games/{slug}/icon.png?v={digest}"

    @property
    def icon_url(self) -> str:
        custom = self.custom_game_icon_url
        if custom:
            return custom
        return f"{reverse('tree_icon_svg', args=[self.species, self.stage])}?v={TREE_ICON_VERSION}"

    @property
    def domain(self) -> str:
        if not self.url:
            return ""
        host = urlparse(self.url).netloc.lower()
        return host[4:] if host.startswith("www.") else host

    @property
    def min_archive_days(self) -> int:
        return max(0, int(getattr(settings, "TREE_MIN_ARCHIVE_DAYS", 7)))

    @property
    def archive_unlock_date(self):
        return self.started_on + timedelta(days=self.min_archive_days)

    @property
    def can_archive(self) -> bool:
        if self.is_archived:
            return False
        return timezone.localdate() >= self.archive_unlock_date

    @property
    def archive_remaining_days(self) -> int:
        return max(0, (self.archive_unlock_date - timezone.localdate()).days)

    @property
    def archive_remaining_text(self) -> str:
        days = self.archive_remaining_days
        if days <= 0:
            return "已可归档"
        return f"{days} 天"

    @property
    def age_label(self) -> str:
        if self.is_archived:
            end_date = self.archived_on or (
                timezone.localdate(self.archived_at) if self.archived_at else timezone.localdate()
            )
            days = max(1, (end_date - self.started_on).days)
            return f"存续 {days} 天"
        days = max(0, (timezone.localdate() - self.started_on).days)
        return f"已生长第 {days + 1} 天"

    @property
    def is_curated(self) -> bool:
        return self.source_kind == self.SOURCE_CURATED

    @property
    def is_web_playable(self) -> bool:
        if self.url_locked or self.is_mystic:
            return False
        if self.play_slug:
            return True
        return self.play_mode in (self.PLAY_WEB_HOSTED, self.PLAY_WEB_EXTERNAL) and bool(self.url)

    @property
    def public_play_href(self) -> str:
        if self.url_locked or self.is_mystic:
            return ""
        if self.play_slug:
            return reverse("play_game", args=[self.play_slug])
        if self.url and self.play_mode != self.PLAY_CONCEPT:
            return self.url
        return ""

    @property
    def play_opens_new_tab(self) -> bool:
        return not bool(self.play_slug)

    @property
    def stage_index(self) -> int:
        order = [item["id"] for item in TREE_STAGES]
        try:
            return order.index(self.stage)
        except ValueError:
            return 0

    def clean(self):
        super().clean()
        if not (self.name or "").strip():
            raise ValidationError({"name": "请填写作品名称。"})
        if not (self.tagline or "").strip():
            raise ValidationError({"tagline": "请用一句话介绍玩法亮点。"})
        if self.owner_id and self.stage != self.STAGE_WITHERED:
            was_already_active = False
            if self.pk:
                was_already_active = (
                    ProjectTree.objects.filter(pk=self.pk)
                    .exclude(stage=self.STAGE_WITHERED)
                    .exists()
                )
            if not was_already_active:
                other_active = (
                    ProjectTree.objects.filter(owner_id=self.owner_id)
                    .exclude(stage=self.STAGE_WITHERED)
                    .exclude(pk=self.pk)
                    .count()
                )
                max_allowed = self.owner.max_active_trees
                if other_active >= max_allowed:
                    raise ValidationError(
                        f"当前等级最多可同时种 {max_allowed} 棵活树（归档一棵即可再补种一棵）。"
                    )
        today = timezone.localdate()
        if self.started_on and self.started_on > today:
            raise ValidationError({"started_on": "播种 · 启动日期不能晚于今天。"})
        if self.archived_on:
            if self.archived_on > today:
                raise ValidationError({"archived_on": "枯木 · 归档日期不能晚于今天。"})
            if self.started_on and (self.archived_on - self.started_on).days < self.min_archive_days:
                earliest = self.started_on + timedelta(days=self.min_archive_days)
                raise ValidationError(
                    {
                        "archived_on": (
                            f"枯木 · 归档日期必须大于等于播种 · 启动日期至少 {self.min_archive_days} 天"
                            f"（最早 {earliest:%Y-%m-%d}）。"
                        )
                    }
                )

    def save(self, *args, **kwargs):
        self.name = (self.name or "").strip()
        self.tagline = (self.tagline or "").strip()
        self.epitaph = (self.epitaph or "").strip()
        self.play_slug = (self.play_slug or "").strip()
        if is_mystic_species(self.species):
            self.url_locked = True
        if self.play_slug and not self.url_locked and self.play_mode == self.PLAY_WEB_EXTERNAL:
            self.play_mode = self.PLAY_WEB_HOSTED
        if self.stage == self.STAGE_WITHERED:
            if self.archived_at is None:
                self.archived_at = timezone.now()
            if self.archived_on is None:
                self.archived_on = timezone.localdate()
        super().save(*args, **kwargs)


class TreeLog(models.Model):
    tree = models.ForeignKey(
        ProjectTree,
        on_delete=models.CASCADE,
        related_name="logs",
        verbose_name="所属项目树",
    )
    from_stage = models.CharField(
        max_length=16,
        choices=ProjectTree.STAGE_CHOICES,
        blank=True,
        verbose_name="变更前阶段",
    )
    to_stage = models.CharField(
        max_length=16,
        choices=ProjectTree.STAGE_CHOICES,
        verbose_name="变更后阶段",
    )
    note = models.CharField(max_length=140, blank=True, verbose_name="里程碑说明")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="记录时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "树轮记录"
        verbose_name_plural = "树轮记录"

    def __str__(self) -> str:
        if self.from_stage:
            return f"{self.tree.name}: {self.get_from_stage_display()} -> {self.get_to_stage_display()}"
        return f"{self.tree.name}: 种下（{self.get_to_stage_display()}）"


class TreeWater(models.Model):
    """Daily watering feedback on an active ProjectTree (max 1/tree/day & max 10 trees/day per user)."""

    tree = models.ForeignKey(
        ProjectTree,
        on_delete=models.CASCADE,
        related_name="waters",
        verbose_name="项目树",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="tree_waters",
        verbose_name="浇水谷民",
    )
    watered_on = models.DateField(
        default=timezone.localdate,
        db_index=True,
        verbose_name="浇水日期",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="浇水时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "谷林浇水"
        verbose_name_plural = "谷林浇水"
        constraints = [
            models.UniqueConstraint(
                fields=["tree", "user", "watered_on"],
                name="unique_tree_water_per_user_day",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user.username} watered {self.tree.name} on {self.watered_on}"

    @classmethod
    def water(cls, user: User, tree: ProjectTree) -> tuple[str, int]:
        """Water an active tree once per calendar day within the user's daily quota.

        Returns (status, daily_used_count), where status is one of:
        'ok', 'already', 'limit', 'self', 'archived', 'silent'.
        """
        today = timezone.localdate()
        daily_limit = max(1, int(getattr(settings, "TREE_WATER_DAILY_LIMIT", 10)))

        if tree.owner_id == user.pk:
            return "self", cls.objects.filter(user=user, watered_on=today).count()
        if tree.is_archived:
            return "archived", cls.objects.filter(user=user, watered_on=today).count()
        if not user.can_give_thanks:
            return "silent", cls.objects.filter(user=user, watered_on=today).count()

        with transaction.atomic():
            if cls.objects.filter(tree=tree, user=user, watered_on=today).exists():
                used = cls.objects.filter(user=user, watered_on=today).count()
                return "already", used
            used = cls.objects.filter(user=user, watered_on=today).count()
            if used >= daily_limit:
                return "limit", used
            cls.objects.create(tree=tree, user=user, watered_on=today)
            ProjectTree.objects.filter(pk=tree.pk).update(water_count=F("water_count") + 1)
            tree.refresh_from_db(fields=["water_count"])
            return "ok", used + 1


class TreeNote(models.Model):
    """Lightweight single-level feedback note left by residents beneath a project tree."""

    tree = models.ForeignKey(
        ProjectTree,
        on_delete=models.CASCADE,
        related_name="notes",
        verbose_name="所属项目树",
    )
    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="tree_notes",
        verbose_name="留言谷民",
    )
    body_md = models.TextField(max_length=300, verbose_name="试玩反馈 / 树下留言 (Markdown)")
    is_adopted = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="树主已采纳为有效反馈",
    )
    adopted_at = models.DateTimeField(null=True, blank=True, verbose_name="采纳时间")
    is_folded = models.BooleanField(default=False, db_index=True, verbose_name="已折叠")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="留言时间")

    class Meta:
        ordering = ["created_at"]
        verbose_name = "树下留言"
        verbose_name_plural = "树下留言"

    def __str__(self) -> str:
        return f"{self.author.username} @ {self.tree.name}: {self.body_md[:30]}"

    @property
    def body_html(self) -> str:
        return render_markdown(self.body_md)


class Post(models.Model):
    KIND_DISCUSS = "discuss"
    KIND_PLAYTEST = "playtest"
    KIND_HINT = "hint"
    KIND_DESIGN = "design"
    KIND_REVIEW = "review"
    KIND_CHOICES = [
        (KIND_DISCUSS, "综合讨论"),
        (KIND_PLAYTEST, "求试玩"),
        (KIND_HINT, "无剧透提示"),
        (KIND_DESIGN, "设计拆解"),
        (KIND_REVIEW, "评测安利"),
    ]

    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="posts",
        verbose_name="作者",
    )
    tree = models.ForeignKey(
        ProjectTree,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="posts",
        verbose_name="关联益智游戏树",
    )
    kind = models.CharField(
        max_length=16,
        choices=KIND_CHOICES,
        default=KIND_DISCUSS,
        db_index=True,
        verbose_name="帖子类型",
    )
    title = models.CharField(max_length=160, verbose_name="标题")
    url = models.URLField(blank=True, verbose_name="作品 / 参考链接")
    body_md = models.TextField(verbose_name="正文 (Markdown)")
    is_draft = models.BooleanField(default=False, db_index=True, verbose_name="待审草稿")
    thanks_count = models.PositiveIntegerField(default=0, verbose_name="感谢数")
    bookmark_count = models.PositiveIntegerField(default=0, verbose_name="收藏数")
    flags_count = models.PositiveIntegerField(default=0, db_index=True, verbose_name="社区标记数")
    flag_exempt = models.BooleanField(default=False, verbose_name="免除自动降权")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="创建时间")
    edited_at = models.DateTimeField(null=True, blank=True, verbose_name="编辑时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "帖子"
        verbose_name_plural = "帖子"

    def __str__(self) -> str:
        prefix = "[草稿] " if self.is_draft else ""
        return f"{prefix}{self.title}"

    def clean(self):
        super().clean()
        if not (self.body_md or "").strip():
            raise ValidationError("请写下你的正文内容（分享作品背景、实战经验或具体问题），不支持纯裸链接投稿。")

    @property
    def domain(self) -> str:
        if not self.url:
            return ""
        host = urlparse(self.url).netloc.lower()
        return host[4:] if host.startswith("www.") else host

    @property
    def body_html(self) -> str:
        return render_markdown(self.body_md)

    @property
    def edit_deadline(self):
        minutes = getattr(settings, "EDIT_WINDOW_MINUTES", 15)
        return self.created_at + timedelta(minutes=minutes)

    @property
    def is_within_edit_window(self) -> bool:
        return timezone.now() <= self.edit_deadline

    @property
    def edit_remaining_minutes(self) -> int:
        delta = (self.edit_deadline - timezone.now()).total_seconds()
        if delta <= 0:
            return 0
        return max(1, int((delta + 59) // 60))

    @property
    def is_auto_hidden(self) -> bool:
        if self.flag_exempt:
            return False
        threshold = getattr(settings, "FLAG_HIDE_THRESHOLD", 3)
        return self.flags_count >= threshold

    def gravity_score(self, now=None) -> float:
        """
        Transparent linear tea-rate ranking (一眼懂):
        Score = (thanks_count + 1) / (age_hours + 2)
        - Bookmarks are private and do NOT affect public ranking.
        - Posts reaching FLAG_PENALTY_THRESHOLD community flags automatically sink (x0.2).
        """
        now = now or timezone.now()
        age_hours = max(0.0, (now - self.created_at).total_seconds() / 3600.0)
        score = (self.thanks_count + 1.0) / (age_hours + 2.0)
        if not self.flag_exempt:
            penalty_threshold = getattr(settings, "FLAG_PENALTY_THRESHOLD", 2)
            if self.flags_count >= penalty_threshold:
                score *= 0.2
        return score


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
    thanks_count = models.PositiveIntegerField(default=0, verbose_name="热茶数")
    is_helpful = models.BooleanField(default=False, verbose_name="帮了大忙")
    is_folded = models.BooleanField(default=False, verbose_name="静默折叠")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    edited_at = models.DateTimeField(null=True, blank=True, verbose_name="编辑时间")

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

    @property
    def edit_deadline(self):
        minutes = getattr(settings, "EDIT_WINDOW_MINUTES", 15)
        return self.created_at + timedelta(minutes=minutes)

    @property
    def is_within_edit_window(self) -> bool:
        return timezone.now() <= self.edit_deadline

    @property
    def edit_remaining_minutes(self) -> int:
        delta = (self.edit_deadline - timezone.now()).total_seconds()
        if delta <= 0:
            return 0
        return max(1, int((delta + 59) // 60))


class CommentThank(models.Model):
    """Positive '热茶' appreciation on comments (counts toward cumulative invite unlock)."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="comment_thanks",
        verbose_name="赞赏人",
    )
    comment = models.ForeignKey(
        Comment,
        on_delete=models.CASCADE,
        related_name="thanks",
        verbose_name="评论",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="时间")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "comment"],
                name="uniq_user_comment_thank",
            )
        ]
        verbose_name = "评论热茶"
        verbose_name_plural = "评论热茶"

    @classmethod
    def toggle(cls, user: User, comment: Comment) -> bool:
        with transaction.atomic():
            existing = cls.objects.filter(user=user, comment=comment)
            if existing.exists():
                existing.delete()
                active = False
            else:
                cls.objects.create(user=user, comment=comment)
                active = True
            comment.thanks_count = cls.objects.filter(comment=comment).count()
            comment.save(update_fields=["thanks_count"])
            if active:
                comment.author.try_unlock_invites()
                user.reward_inviter_if_eligible()
            return active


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
                if active:
                    post.author.try_unlock_invites()
                    user.reward_inviter_if_eligible()
            else:
                post.bookmark_count = cls.objects.filter(
                    post=post, kind=cls.KIND_BOOKMARK
                ).count()
                post.save(update_fields=["bookmark_count"])
            return active


class PostFlag(models.Model):
    """HN-style quiet community flagging for automatic spam/AI-slop demotion & hiding."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="post_flags",
        verbose_name="标记人",
    )
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="flags",
        verbose_name="帖子",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="标记时间")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "post"],
                name="uniq_user_post_flag",
            )
        ]
        verbose_name = "社区自动过滤标记"
        verbose_name_plural = "社区自动过滤标记"

    def __str__(self) -> str:
        return f"{self.user.username} flagged #{self.post_id}"

    @classmethod
    def toggle(cls, user: User, post: Post) -> bool:
        with transaction.atomic():
            existing = cls.objects.filter(user=user, post=post)
            if existing.exists():
                existing.delete()
                active = False
            else:
                cls.objects.create(user=user, post=post)
                active = True
            post.flags_count = cls.objects.filter(post=post).count()
            post.save(update_fields=["flags_count"])
            return active


class SandboxNote(models.Model):
    """Ephemeral 24-hour blackboard note for new-member warm-up & casual testing."""

    author = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="sandbox_notes",
        verbose_name="作者",
    )
    title = models.CharField(max_length=120, blank=True, verbose_name="标题（可选）")
    body_md = models.TextField(max_length=2000, verbose_name="黑板内容 (Markdown)")
    thanks_count = models.PositiveIntegerField(default=0, verbose_name="热茶数")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="创建时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "沙盒黑板留言"
        verbose_name_plural = "沙盒黑板留言"

    def __str__(self) -> str:
        preview = self.title or self.body_md[:36]
        return f"[沙盒] {self.author.username}: {preview}"

    @property
    def body_html(self) -> str:
        return render_markdown(self.body_md)

    @property
    def expires_at(self):
        hours = getattr(settings, "SANDBOX_RETENTION_HOURS", 24)
        return self.created_at + timedelta(hours=hours)

    @property
    def remaining_text(self) -> str:
        delta = self.expires_at - timezone.now()
        total_minutes = max(0, int(delta.total_seconds() // 60))
        hours, minutes = divmod(total_minutes, 60)
        if hours > 0:
            return f"{hours} 小时 {minutes} 分钟后擦除"
        if minutes > 0:
            return f"{minutes} 分钟后擦除"
        return "即将擦除"

    @classmethod
    def active_cutoff(cls):
        hours = getattr(settings, "SANDBOX_RETENTION_HOURS", 24)
        return timezone.now() - timedelta(hours=hours)

    @classmethod
    def purge_expired(cls) -> int:
        deleted, _ = cls.objects.filter(created_at__lt=cls.active_cutoff()).delete()
        return deleted


class SandboxThank(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="sandbox_thanks",
    )
    note = models.ForeignKey(
        SandboxNote,
        on_delete=models.CASCADE,
        related_name="thanks",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "note"],
                name="uniq_user_sandbox_thank",
            )
        ]

    @classmethod
    def toggle(cls, user: User, note: SandboxNote) -> bool:
        with transaction.atomic():
            existing = cls.objects.filter(user=user, note=note)
            if existing.exists():
                existing.delete()
                active = False
            else:
                cls.objects.create(user=user, note=note)
                active = True
            note.thanks_count = cls.objects.filter(note=note).count()
            note.save(update_fields=["thanks_count"])
            return active


class GameDailyScore(models.Model):
    """Per-player best daily score for built-in daily puzzle games (higher score is better)."""

    slug = models.SlugField(max_length=60, db_index=True, verbose_name="游戏标识")
    day_key = models.CharField(max_length=10, db_index=True, verbose_name="挑战日期（北京时间）")
    user = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="daily_game_scores",
        verbose_name="谷民",
    )
    guest_token = models.CharField(
        max_length=40,
        blank=True,
        default="",
        db_index=True,
        verbose_name="访客令牌",
    )
    score = models.PositiveSmallIntegerField(verbose_name="最佳成绩（如圈地格数）")
    steps = models.PositiveSmallIntegerField(default=0, verbose_name="用桩/步数")
    used_undo = models.BooleanField(default=False, verbose_name="是否使用悔棋")
    moves_json = models.TextField(blank=True, default="", verbose_name="通关走法坐标")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score", "steps", "used_undo", "updated_at"]
        verbose_name = "每日游戏成绩"
        verbose_name_plural = "每日游戏成绩"
        indexes = [
            models.Index(
                fields=["slug", "day_key", "-score", "steps", "used_undo"],
                name="idx_game_daily_rank",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["slug", "day_key", "user"],
                condition=models.Q(user__isnull=False),
                name="uniq_game_daily_user",
            ),
            models.UniqueConstraint(
                fields=["slug", "day_key", "guest_token"],
                condition=models.Q(user__isnull=True) & ~models.Q(guest_token=""),
                name="uniq_game_daily_guest",
            ),
        ]

    def __str__(self) -> str:
        who = self.user.username if self.user_id else f"guest:{self.guest_token[:6]}"
        return f"{self.slug} [{self.day_key}] {who}: {self.score} ({self.steps})"

    @staticmethod
    def is_better_run(score: int, steps: int, used_undo: bool, other: "GameDailyScore") -> bool:
        if score != other.score:
            return score > other.score
        if steps != other.steps:
            return steps < other.steps
        return (not used_undo) and other.used_undo
