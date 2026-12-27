from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db import transaction
from django.utils import timezone

from .mail_utils import send_knock_invite_email
from .models import (
    Comment,
    CommentThank,
    GameDailyScore,
    InviteCode,
    KnockRequest,
    Post,
    PostFlag,
    ProjectTree,
    Reaction,
    SandboxNote,
    TreeLog,
    TreeNote,
    TreeWater,
    User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = (
        "username",
        "role",
        "invited_by",
        "invite_quota",
        "invite_unlocked",
        "invite_strikes",
        "invite_revoked",
        "is_active",
        "date_joined",
    )
    list_filter = ("role", "is_staff", "is_active", "invite_unlocked", "invite_revoked")
    search_fields = ("username", "email", "working_on", "website_url")
    raw_id_fields = ("invited_by",)
    actions = ["ban_with_soft_accountability", "revoke_invites", "unfreeze_invites"]
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "布丁谷资料与邀请树",
            {
                "fields": (
                    "role",
                    "invited_by",
                    "invite_quota",
                    "invite_unlocked",
                    "invite_rewarded_inviter",
                    "invite_strikes",
                    "invite_frozen_until",
                    "last_invite_refill_at",
                    "invite_revoked",
                    "avatar_config",
                    "working_on",
                    "website_url",
                    "showcase_name",
                    "showcase_tagline",
                    "showcase_url",
                )
            },
        ),
    )

    @admin.action(description="封禁违规账号（入谷 30 天内违规触发邀请人 30 天自动冷静期）")
    def ban_with_soft_accountability(self, request, queryset):
        notes = []
        for target in queryset.exclude(is_superuser=True).exclude(pk=request.user.pk):
            notes.append(target.ban_with_soft_accountability())
        if notes:
            self.message_user(request, " | ".join(notes), level=messages.WARNING)
        else:
            self.message_user(request, "没有可封禁的非管理员账号。", level=messages.INFO)

    @admin.action(description="收回邀请权（恶意放水 / 倒卖邀请码）")
    def revoke_invites(self, request, queryset):
        now = timezone.now()
        targets = queryset.exclude(is_superuser=True).exclude(pk=request.user.pk)
        updated = targets.update(invite_revoked=True, invite_quota=0)
        InviteCode.objects.filter(created_by__in=targets, used_by__isnull=True, expires_at__gt=now).update(
            expires_at=now
        )
        self.message_user(request, f"已收回 {updated} 位成员的邀请权限。", level=messages.WARNING)

    @admin.action(description="解除邀请冷静期 / 恢复邀请权")
    def unfreeze_invites(self, request, queryset):
        updated = queryset.filter(is_active=True).update(
            invite_revoked=False,
            invite_frozen_until=None,
        )
        self.message_user(request, f"已为 {updated} 位成员恢复邀请功能。", level=messages.SUCCESS)


@admin.register(InviteCode)
class InviteCodeAdmin(admin.ModelAdmin):
    list_display = ("code", "created_by", "used_by", "is_valid_flag", "expires_at", "note", "created_at")
    list_filter = ("used_at", "created_at")
    search_fields = ("code", "note", "created_by__username", "used_by__username")
    readonly_fields = ("used_by", "used_at", "created_at")
    actions = ["generate_five_codes"]

    @admin.display(boolean=True, description="当前有效")
    def is_valid_flag(self, obj: InviteCode) -> bool:
        return obj.is_valid

    @admin.action(description="批量生成 5 枚新邀请码")
    def generate_five_codes(self, request, queryset):
        codes = []
        for _ in range(5):
            invite = InviteCode.objects.create(created_by=request.user, note="后台批量发放")
            codes.append(invite.code)
        self.message_user(
            request,
            f"已生成 5 枚邀请码：{', '.join(codes)}",
            level=messages.SUCCESS,
        )


class KnockRequestAdminForm(forms.ModelForm):
    welcome_message = forms.CharField(
        required=True,
        max_length=500,
        label="自定义欢迎语",
        help_text="必填，不能为空；会放在邀请邮件「你好，」下方。默认：欢迎入住布丁谷",
        error_messages={"required": "自定义欢迎语不能为空。"},
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "cols": 72,
                "placeholder": "欢迎入住布丁谷",
            }
        ),
    )

    class Meta:
        model = KnockRequest
        fields = "__all__"

    def clean_welcome_message(self):
        value = (self.cleaned_data.get("welcome_message") or "").strip()
        if not value:
            raise forms.ValidationError("自定义欢迎语不能为空。")
        return value


@admin.register(KnockRequest)
class KnockRequestAdmin(admin.ModelAdmin):
    form = KnockRequestAdminForm
    list_display = (
        "email",
        "profile_url",
        "short_welcome_message",
        "status",
        "invite_code",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("email", "profile_url", "intro", "welcome_message")
    readonly_fields = ("invite_code", "reviewed_by", "reviewed_at", "created_at")
    fieldsets = (
        (
            "敲门申请信息",
            {
                "fields": ("email", "profile_url", "intro", "submit_ip", "created_at"),
            },
        ),
        (
            "审核与邀请邮件",
            {
                "fields": ("welcome_message", "status", "invite_code", "reviewed_by", "reviewed_at"),
            },
        ),
    )
    actions = ["approve_and_issue_invite", "resend_invite_email", "reject_knocks"]

    @admin.display(description="自定义欢迎语")
    def short_welcome_message(self, obj: KnockRequest) -> str:
        text = (obj.welcome_message or "").strip()
        return text if len(text) <= 24 else f"{text[:24]}…"

    def save_model(self, request, obj, form, change):
        approve_clicked = "_approve_and_send" in request.POST
        resend_clicked = "_resend_invite" in request.POST
        should_issue = (
            (approve_clicked or obj.status == KnockRequest.STATUS_APPROVED)
            and obj.invite_code_id is None
        )

        issued_invite = None
        knock_hours = getattr(settings, "KNOCK_INVITE_EXPIRE_HOURS", 72)

        if should_issue:
            with transaction.atomic():
                already_issued = (
                    change
                    and KnockRequest.objects.filter(pk=obj.pk, invite_code__isnull=False).exists()
                )
                if not already_issued:
                    now = timezone.now()
                    issued_invite = InviteCode.objects.create(
                        created_by=request.user,
                        expires_at=now + timedelta(hours=knock_hours),
                        note=f"敲门通过: {obj.email}",
                    )
                    obj.status = KnockRequest.STATUS_APPROVED
                    obj.invite_code = issued_invite
                    obj.reviewed_by = request.user
                    obj.reviewed_at = now
                super().save_model(request, obj, form, change)
        else:
            if obj.status == KnockRequest.STATUS_REJECTED and obj.reviewed_at is None:
                obj.reviewed_by = request.user
                obj.reviewed_at = timezone.now()
            super().save_model(request, obj, form, change)

        if issued_invite is not None:
            ok, note = send_knock_invite_email(obj, issued_invite)
            if ok:
                self.message_user(
                    request,
                    f"已通过审核并发送邀请邮件（{knock_hours} 小时有效）：{obj.email} -> {issued_invite.code}（{note}）",
                    level=messages.SUCCESS,
                )
            else:
                self.message_user(
                    request,
                    f"已通过并生成邀请码 {issued_invite.code}，但邮件发送失败：{note}（可点击重发邀请邮件或手动发送）",
                    level=messages.ERROR,
                )
        elif resend_clicked:
            if obj.status == KnockRequest.STATUS_APPROVED and obj.invite_code and obj.invite_code.is_valid:
                ok, note = send_knock_invite_email(obj, obj.invite_code)
                if ok:
                    self.message_user(
                        request,
                        f"已使用最新自定义欢迎语重发邀请邮件：{obj.email} -> {obj.invite_code.code}（{note}）",
                        level=messages.SUCCESS,
                    )
                else:
                    self.message_user(
                        request,
                        f"重发邀请邮件失败：{obj.email}（{note}）",
                        level=messages.ERROR,
                    )
            else:
                self.message_user(
                    request,
                    "仅「已通过且邀请码仍有效」的申请可重发邀请邮件。",
                    level=messages.WARNING,
                )

    @admin.action(description="通过审核并一键发码 + 自动发送邀请邮件（72 小时有效）")
    def approve_and_issue_invite(self, request, queryset):
        issued = []
        failed = []
        skipped_empty = []
        now = timezone.now()
        knock_hours = getattr(settings, "KNOCK_INVITE_EXPIRE_HOURS", 72)
        expires_at = now + timedelta(hours=knock_hours)
        for knock in queryset.filter(status=KnockRequest.STATUS_PENDING):
            if not (knock.welcome_message or "").strip():
                skipped_empty.append(knock.email)
                continue
            invite = InviteCode.objects.create(
                created_by=request.user,
                expires_at=expires_at,
                note=f"敲门通过: {knock.email}",
            )
            knock.status = KnockRequest.STATUS_APPROVED
            knock.invite_code = invite
            knock.reviewed_by = request.user
            knock.reviewed_at = now
            knock.save(update_fields=["status", "invite_code", "reviewed_by", "reviewed_at"])

            ok, note = send_knock_invite_email(knock, invite)
            if ok:
                issued.append(f"{knock.email} -> {invite.code}（{note}）")
            else:
                failed.append(f"{knock.email} -> {invite.code}（邮件发送失败：{note}）")

        if issued:
            self.message_user(
                request,
                f"已通过并生成邀请码（{knock_hours} 小时有效）：" + " | ".join(issued),
                level=messages.SUCCESS,
            )
        if failed:
            self.message_user(
                request,
                "邀请码已生成但以下邮件发送失败（可稍后选中「重发邀请邮件」或手动发送）：" + " | ".join(failed),
                level=messages.ERROR,
            )
        if skipped_empty:
            self.message_user(
                request,
                "以下申请因「自定义欢迎语」为空而被跳过，请点进详情页填写后再通过：" + "、".join(skipped_empty),
                level=messages.ERROR,
            )
        if not issued and not failed and not skipped_empty:
            self.message_user(request, "所选记录中没有待审核申请。", level=messages.WARNING)

    @admin.action(description="重发邀请邮件（仅已通过且邀请码仍有效）")
    def resend_invite_email(self, request, queryset):
        resent = []
        failed = []
        for knock in queryset.filter(
            status=KnockRequest.STATUS_APPROVED, invite_code__isnull=False
        ).select_related("invite_code"):
            invite = knock.invite_code
            if not invite.is_valid:
                continue
            ok, note = send_knock_invite_email(knock, invite)
            if ok:
                resent.append(f"{knock.email} -> {invite.code}（{note}）")
            else:
                failed.append(f"{knock.email}（{note}）")

        if resent:
            self.message_user(
                request,
                "已重发邀请邮件：" + " | ".join(resent),
                level=messages.SUCCESS,
            )
        if failed:
            self.message_user(
                request,
                "以下邀请邮件重发失败：" + " | ".join(failed),
                level=messages.ERROR,
            )
        if not resent and not failed:
            self.message_user(
                request,
                "所选记录中没有「已通过且邀请码仍有效」的申请。",
                level=messages.WARNING,
            )

    @admin.action(description="标记为已婉拒")
    def reject_knocks(self, request, queryset):
        updated = queryset.filter(status=KnockRequest.STATUS_PENDING).update(
            status=KnockRequest.STATUS_REJECTED,
            reviewed_by=request.user,
            reviewed_at=timezone.now(),
        )
        self.message_user(request, f"已婉拒 {updated} 条敲门申请。", level=messages.INFO)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "kind",
        "author",
        "is_draft",
        "thanks_count",
        "bookmark_count",
        "flags_count",
        "flag_exempt",
        "created_at",
    )
    list_filter = ("kind", "is_draft", "flag_exempt", "created_at")
    list_editable = ("is_draft", "flag_exempt")
    search_fields = ("title", "url", "body_md", "author__username")
    raw_id_fields = ("author", "tree")
    actions = ["publish_drafts", "exempt_from_auto_filter"]

    def save_model(self, request, obj, form, change):
        if change and not obj.is_draft and Post.objects.filter(pk=obj.pk, is_draft=True).exists():
            obj.created_at = timezone.now()
        super().save_model(request, obj, form, change)

    @admin.action(description="发布草稿（is_draft=False，刷新发布时间）")
    def publish_drafts(self, request, queryset):
        now = timezone.now()
        updated = queryset.filter(is_draft=True).update(is_draft=False, created_at=now)
        self.message_user(request, f"已发布：{updated} 篇草稿帖子。", level=messages.SUCCESS)

    @admin.action(description="免除自动过滤降权/隐藏（flag_exempt=True）")
    def exempt_from_auto_filter(self, request, queryset):
        updated = queryset.update(flag_exempt=True)
        self.message_user(request, f"已为 {updated} 篇帖子恢复正常展示。", level=messages.INFO)


@admin.register(PostFlag)
class PostFlagAdmin(admin.ModelAdmin):
    list_display = ("post", "user", "created_at")
    list_filter = ("created_at",)
    raw_id_fields = ("post", "user")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = (
        "short_body",
        "post",
        "author",
        "parent",
        "thanks_count",
        "is_helpful",
        "is_folded",
        "created_at",
    )
    list_filter = ("is_folded", "is_helpful", "created_at")
    list_editable = ("is_folded", "is_helpful")
    search_fields = ("body_md", "author__username", "post__title")
    raw_id_fields = ("post", "author", "parent", "reply_to_user")

    @admin.display(description="评论摘要")
    def short_body(self, obj: Comment) -> str:
        return obj.body_md[:50]


@admin.register(Reaction)
class ReactionAdmin(admin.ModelAdmin):
    list_display = ("user", "post", "kind", "created_at")
    list_filter = ("kind", "created_at")
    raw_id_fields = ("user", "post")


@admin.register(CommentThank)
class CommentThankAdmin(admin.ModelAdmin):
    list_display = ("user", "comment", "created_at")
    list_filter = ("created_at",)
    raw_id_fields = ("user", "comment")


@admin.register(SandboxNote)
class SandboxNoteAdmin(admin.ModelAdmin):
    list_display = ("short_preview", "author", "thanks_count", "created_at")
    list_filter = ("created_at",)
    search_fields = ("title", "body_md", "author__username")
    raw_id_fields = ("author",)
    actions = ["purge_expired_notes"]

    @admin.display(description="黑板内容")
    def short_preview(self, obj: SandboxNote) -> str:
        return obj.title or obj.body_md[:50]

    @admin.action(description="立即清理超过 24 小时的沙盒内容")
    def purge_expired_notes(self, request, queryset):
        deleted = SandboxNote.purge_expired()
        self.message_user(request, f"已清理 {deleted} 条过期沙盒留言。", level=messages.SUCCESS)


class TreeLogInline(admin.TabularInline):
    model = TreeLog
    extra = 0
    readonly_fields = ("created_at",)


@admin.register(ProjectTree)
class ProjectTreeAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "owner",
        "genre",
        "play_mode",
        "difficulty",
        "source_kind",
        "play_slug",
        "species",
        "url_locked",
        "stage",
        "water_count",
        "started_on",
        "stage_updated_at",
    )
    list_filter = ("genre", "play_mode", "difficulty", "source_kind", "stage", "species", "url_locked", "created_at")
    search_fields = ("name", "tagline", "epitaph", "url", "play_slug", "owner__username")
    raw_id_fields = ("owner",)
    readonly_fields = ("created_at",)
    inlines = [TreeLogInline]


@admin.register(TreeLog)
class TreeLogAdmin(admin.ModelAdmin):
    list_display = ("tree", "from_stage", "to_stage", "note", "created_at")
    list_filter = ("to_stage", "created_at")
    search_fields = ("tree__name", "note")
    raw_id_fields = ("tree",)


@admin.register(TreeWater)
class TreeWaterAdmin(admin.ModelAdmin):
    list_display = ("tree", "user", "watered_on", "created_at")
    list_filter = ("watered_on",)
    search_fields = ("tree__name", "user__username")
    raw_id_fields = ("tree", "user")


@admin.register(TreeNote)
class TreeNoteAdmin(admin.ModelAdmin):
    list_display = ("short_body", "tree", "author", "is_adopted", "is_folded", "created_at")
    list_filter = ("is_adopted", "is_folded", "created_at")
    list_editable = ("is_adopted", "is_folded")
    search_fields = ("body_md", "tree__name", "author__username")
    raw_id_fields = ("tree", "author")

    @admin.display(description="树下留言")
    def short_body(self, obj: TreeNote) -> str:
        return obj.body_md[:50]


@admin.register(GameDailyScore)
class GameDailyScoreAdmin(admin.ModelAdmin):
    list_display = ("slug", "day_key", "user", "guest_token", "score", "steps", "used_undo", "updated_at")
    list_filter = ("slug", "day_key", "used_undo")
    search_fields = ("user__username", "guest_token", "day_key")
    raw_id_fields = ("user",)
