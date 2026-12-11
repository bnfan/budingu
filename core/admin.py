from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils import timezone

from .models import Comment, InviteCode, KnockRequest, Post, Reaction, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = (
        "username",
        "pixel_icon",
        "invited_by",
        "invite_quota",
        "working_on",
        "is_staff",
        "date_joined",
    )
    list_filter = ("is_staff", "is_active", "pixel_icon")
    search_fields = ("username", "email", "working_on", "github_url")
    raw_id_fields = ("invited_by",)
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "布丁谷资料与邀请树",
            {
                "fields": (
                    "invited_by",
                    "invite_quota",
                    "pixel_icon",
                    "working_on",
                    "github_url",
                    "blog_url",
                )
            },
        ),
    )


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


@admin.register(KnockRequest)
class KnockRequestAdmin(admin.ModelAdmin):
    list_display = (
        "email",
        "handle",
        "profile_url",
        "status",
        "invite_code",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("email", "handle", "profile_url", "intro")
    readonly_fields = ("invite_code", "reviewed_by", "reviewed_at", "created_at")
    actions = ["approve_and_issue_invite", "reject_knocks"]

    @admin.action(description="通过审核并一键发码")
    def approve_and_issue_invite(self, request, queryset):
        issued = []
        now = timezone.now()
        for knock in queryset.filter(status=KnockRequest.STATUS_PENDING):
            invite = InviteCode.objects.create(
                created_by=request.user,
                note=f"敲门通过: {knock.handle or knock.email}",
            )
            knock.status = KnockRequest.STATUS_APPROVED
            knock.invite_code = invite
            knock.reviewed_by = request.user
            knock.reviewed_at = now
            knock.save(update_fields=["status", "invite_code", "reviewed_by", "reviewed_at"])
            issued.append(f"{knock.email} -> {invite.code}")

        if issued:
            self.message_user(
                request,
                "已通过并生成邀请码：" + " | ".join(issued),
                level=messages.SUCCESS,
            )
        else:
            self.message_user(request, "所选记录中没有待审核申请。", level=messages.WARNING)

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
        "post_type",
        "author",
        "is_draft",
        "is_promoted",
        "thanks_count",
        "bookmark_count",
        "created_at",
    )
    list_filter = ("is_draft", "is_promoted", "post_type", "created_at")
    list_editable = ("is_draft", "is_promoted")
    search_fields = ("title", "url", "body_md", "author__username")
    raw_id_fields = ("author",)
    actions = ["publish_and_promote", "publish_to_latest", "demote_from_home"]

    @admin.action(description="发布草稿并推上首页（is_draft=False, is_promoted=True）")
    def publish_and_promote(self, request, queryset):
        updated = queryset.update(is_draft=False, is_promoted=True)
        self.message_user(request, f"已发布并推上首页：{updated} 篇帖子。", level=messages.SUCCESS)

    @admin.action(description="仅发布到最新流（is_draft=False）")
    def publish_to_latest(self, request, queryset):
        updated = queryset.update(is_draft=False)
        self.message_user(request, f"已发布到最新流：{updated} 篇帖子。", level=messages.SUCCESS)

    @admin.action(description="撤下首页精选（is_promoted=False）")
    def demote_from_home(self, request, queryset):
        updated = queryset.update(is_promoted=False)
        self.message_user(request, f"已撤下首页：{updated} 篇帖子。", level=messages.INFO)


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = (
        "short_body",
        "post",
        "author",
        "parent",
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
