from collections import Counter
from datetime import timedelta
import hashlib
import ipaddress
import json
import logging
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Prefetch, Q
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .avatar import (
    get_avatar_editor_spec,
    normalize_avatar_config,
    render_avatar_svg,
)
from .emotes import EMOTE_VERSION, is_valid_emote, render_emote_svg
from .game_optimal import get_game_optimal_score
from .forms import (
    CommentForm,
    InviteRegisterForm,
    KnockRequestForm,
    PostEditForm,
    PostForm,
    ProfileEditForm,
    ProjectTreeArchiveForm,
    ProjectTreeEditForm,
    ProjectTreePlantForm,
    ProjectTreeStageForm,
    SandboxNoteForm,
    TreeNoteForm,
)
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
    SandboxThank,
    TreeLog,
    TreeNote,
    TreeWater,
    User,
    email_is_registered,
    normalize_email_address,
)
from .trees import (
    MYSTIC_TREE_SPECIES,
    PUBLIC_TREE_SPECIES,
    TREE_SPECIES,
    TREE_SPECIES_MAP,
    TREE_STAGE_MAP,
    TREE_STAGES,
    is_mystic_species,
    render_tree_svg,
)


logger = logging.getLogger(__name__)
_KNOCK_TS_SIGNER = TimestampSigner(salt="budingu-knock-ts")
_KNOCK_TS_MAX_AGE = 7200  # 2 hours


def _parse_valid_ip(raw: str) -> str | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        return str(ipaddress.ip_address(cleaned))
    except ValueError:
        return None


def _get_client_ip(request) -> str | None:
    if getattr(settings, "TRUST_CLOUDFLARE_HEADERS", False):
        cf_ip = _parse_valid_ip(request.META.get("HTTP_CF_CONNECTING_IP") or "")
        if cf_ip:
            return cf_ip
    xff = (request.META.get("HTTP_X_FORWARDED_FOR") or "").strip()
    if xff:
        first_ip = _parse_valid_ip(xff.split(",")[0])
        if first_ip:
            return first_ip
    return _parse_valid_ip(request.META.get("REMOTE_ADDR") or "")


def _make_knock_ts_token(now_ts: int | None = None) -> str:
    return _KNOCK_TS_SIGNER.sign(str(int(time.time() if now_ts is None else now_ts)))


def _verify_knock_ts_token(token: str, min_seconds: int) -> tuple[bool, str]:
    """Validate signed knock form timestamp and enforce minimum human fill time."""
    if min_seconds <= 0:
        return True, ""
    if not (token or "").strip():
        return False, "invalid"
    try:
        issued_at = int(_KNOCK_TS_SIGNER.unsign(token.strip(), max_age=_KNOCK_TS_MAX_AGE))
    except (BadSignature, SignatureExpired, ValueError):
        return False, "invalid"
    elapsed = time.time() - issued_at
    if elapsed < min_seconds:
        return False, "too_fast"
    return True, ""


def _verify_turnstile_token(token: str, remote_ip: str | None = None) -> bool:
    """Verify Cloudflare Turnstile token via stdlib urllib (zero extra dependencies)."""
    site_key = getattr(settings, "TURNSTILE_SITE_KEY", "").strip()
    secret_key = getattr(settings, "TURNSTILE_SECRET_KEY", "").strip()
    if not (site_key and secret_key):
        return True
    cleaned = (token or "").strip()
    if not cleaned:
        return False
    payload = {"secret": secret_key, "response": cleaned}
    if remote_ip:
        payload["remoteip"] = remote_ip
    req = urllib.request.Request(
        "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        data=urllib.parse.urlencode(payload).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return bool(data.get("success"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        logger.warning("Turnstile verification request failed: %s", exc)
        return False


def _comment_rate_limit_error(user) -> str | None:
    """Invisible anti-flood valve on comments/replies (staff exempt)."""
    if user.is_staff or user.is_superuser:
        return None
    now = timezone.now()
    per_min = getattr(settings, "COMMENT_RATE_PER_MINUTE", 2)
    per_hour = getattr(settings, "COMMENT_RATE_PER_HOUR", 20)
    if Comment.objects.filter(author=user, created_at__gte=now - timedelta(minutes=1)).count() >= per_min:
        return "回复过于频繁，请稍等一分钟后再继续发言。"
    if Comment.objects.filter(author=user, created_at__gte=now - timedelta(hours=1)).count() >= per_hour:
        return "过去一小时内回复次数已达上限，请休息片刻后再继续讨论。"
    return None


def _attach_user_reactions(posts, user):
    """Annotate each post in a list/page with user_thanked and user_bookmarked booleans."""
    if not posts:
        return posts
    if not user.is_authenticated:
        for post in posts:
            post.user_thanked = False
            post.user_bookmarked = False
        return posts

    post_ids = [p.pk for p in posts]
    rows = Reaction.objects.filter(user=user, post_id__in=post_ids).values_list("post_id", "kind")
    thanked = {pid for pid, kind in rows if kind == Reaction.KIND_THANK}
    bookmarked = {pid for pid, kind in rows if kind == Reaction.KIND_BOOKMARK}
    for post in posts:
        post.user_thanked = post.pk in thanked
        post.user_bookmarked = post.pk in bookmarked
    return posts


def _attach_user_comment_thanks(comments, user):
    """Annotate each comment in a list/page with a user_thanked boolean."""
    comments = list(comments)
    if not comments:
        return comments
    if not user.is_authenticated:
        for comment in comments:
            comment.user_thanked = False
        return comments

    thanked_ids = set(
        CommentThank.objects.filter(
            user=user, comment_id__in=[c.pk for c in comments]
        ).values_list("comment_id", flat=True)
    )
    for comment in comments:
        comment.user_thanked = comment.pk in thanked_ids
    return comments


def _base_post_queryset():
    hide_threshold = getattr(settings, "FLAG_HIDE_THRESHOLD", 3)
    return (
        Post.objects.filter(is_draft=False)
        .filter(Q(flag_exempt=True) | Q(flags_count__lt=hide_threshold))
        .select_related("author", "tree")
        .annotate(visible_comment_count=Count("comments", filter=Q(comments__is_folded=False)))
    )


def _render_feed(request, *, feed: str, default_sort: str = "hot"):
    """Shared feed renderer for 首页 (hot) and 最新 (latest)."""
    sort = request.GET.get("sort", default_sort).strip()
    if sort not in ("hot", "latest"):
        sort = default_sort
    q = request.GET.get("q", "").strip()
    kind_filter = request.GET.get("kind", "all").strip()
    valid_kinds = {code for code, _ in Post.KIND_CHOICES}
    if kind_filter not in valid_kinds:
        kind_filter = "all"

    qs = _base_post_queryset()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(body_md__icontains=q))
    if kind_filter != "all":
        qs = qs.filter(kind=kind_filter)

    if sort == "latest":
        items = qs.order_by("-created_at")
    else:
        # Rank recent candidates by transparent linear tea-rate score.
        items = list(qs.order_by("-created_at")[:300])
        now = timezone.now()
        items.sort(key=lambda p: p.gravity_score(now), reverse=True)

    paginator = Paginator(items, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    _attach_user_reactions(page_obj.object_list, request.user)

    featured_playable_trees = []
    if feed == "home" and not q and kind_filter == "all" and page_obj.number == 1:
        candidates = list(
            ProjectTree.objects.select_related("owner")
            .exclude(stage=ProjectTree.STAGE_WITHERED)
            .filter(url_locked=False)
            .filter(
                Q(play_slug__gt="")
                | (
                    Q(play_mode__in=[ProjectTree.PLAY_WEB_HOSTED, ProjectTree.PLAY_WEB_EXTERNAL])
                    & Q(url__gt="")
                )
            )
            .order_by("-stage_updated_at", "-water_count", "-created_at")[:12]
        )
        hosted = [t for t in candidates if t.play_slug and not t.is_mystic]
        external = [t for t in candidates if not t.play_slug and t.is_web_playable]
        featured_playable_trees = (hosted + external)[:4]
        _attach_tree_water_state(featured_playable_trees, request.user)

    return render(
        request,
        "core/index.html",
        {
            "feed": feed,
            "active_sort": sort,
            "kind_filter": kind_filter,
            "post_kind_choices": Post.KIND_CHOICES,
            "page_obj": page_obj,
            "featured_playable_trees": featured_playable_trees,
        },
    )


def home(request):
    """首页：全站帖子按热茶与时间自动排序。"""
    return _render_feed(request, feed="home", default_sort="hot")


def latest(request):
    """最新流：按发布时间倒序平铺全部已发布帖子。"""
    return _render_feed(request, feed="latest", default_sort="latest")


@login_required
def bookmarks(request):
    qs = (
        _base_post_queryset()
        .filter(reactions__user=request.user, reactions__kind=Reaction.KIND_BOOKMARK)
        .order_by("-reactions__created_at")
    )
    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    _attach_user_reactions(page_obj.object_list, request.user)

    return render(
        request,
        "core/index.html",
        {
            "feed": "bookmarks",
            "page_obj": page_obj,
        },
    )


def post_detail(request, pk: int):
    qs = Post.objects.select_related("author", "tree")
    if not request.user.is_staff:
        qs = qs.filter(is_draft=False)
    post = get_object_or_404(qs, pk=pk)

    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect("login")
        if request.user.is_in_silent_period:
            messages.error(
                request,
                f"你目前还在新成员静默期内（剩余约 {request.user.silent_remaining_text}），请先去「谷口沙盒」热身发言。",
            )
            return redirect("sandbox")
        rate_err = _comment_rate_limit_error(request.user)
        if rate_err:
            messages.error(request, rate_err)
            return redirect(request.path)
        form = CommentForm(request.POST)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.post = post
            comment.author = request.user
            comment.save()
            request.user.try_unlock_invites()
            return redirect(f"{request.path}#c-{comment.pk}")
    else:
        form = CommentForm()

    replies_qs = Comment.objects.select_related("author", "reply_to_user").order_by("created_at")
    top_comments = list(
        Comment.objects.filter(post=post, parent__isnull=True)
        .select_related("author")
        .prefetch_related(Prefetch("replies", queryset=replies_qs))
        .order_by("created_at")
    )

    all_comments = []
    for c in top_comments:
        all_comments.append(c)
        all_comments.extend(c.replies.all())
    _attach_user_comment_thanks(all_comments, request.user)

    _attach_user_reactions([post], request.user)
    user_flagged = False
    if request.user.is_authenticated and request.user.can_flag_posts:
        user_flagged = PostFlag.objects.filter(user=request.user, post=post).exists()
    return render(
        request,
        "core/post_detail.html",
        {
            "post": post,
            "top_comments": top_comments,
            "comment_form": form,
            "user_flagged": user_flagged,
        },
    )


@login_required
def post_create(request):
    if request.user.is_in_silent_period:
        messages.info(
            request,
            f"欢迎新谷民！静默期还剩约 {request.user.silent_remaining_text}，期间可以先在「谷口沙盒」自由发帖测试。",
        )
        return redirect("sandbox")

    daily_limit = getattr(settings, "POST_DAILY_LIMIT", 3)
    min_body_chars = getattr(settings, "POST_MIN_BODY_CHARS", 30)
    since = timezone.now() - timedelta(hours=24)
    daily_used = Post.objects.filter(author=request.user, is_draft=False, created_at__gte=since).count()
    limit_reached = (not request.user.is_staff) and (daily_used >= daily_limit)

    if request.method == "POST":
        if limit_reached:
            messages.error(
                request,
                f"为保持高信噪比，普通成员 24 小时内最多发布 {daily_limit} 篇主帖，请明天再来分享吧。",
            )
            return redirect("post_create")
        form = PostForm(request.POST, user=request.user)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.is_draft = False
            post.save()
            if post.tree_id and post.tree.is_active:
                ProjectTree.objects.filter(pk=post.tree_id).update(stage_updated_at=timezone.now())
            request.user.try_unlock_invites()
            messages.success(request, "发布成功。")
            return redirect("post_detail", pk=post.pk)
    else:
        initial = {}
        preselect_tree = request.GET.get("tree", "").strip()
        if preselect_tree.isdigit():
            matched_tree = ProjectTree.objects.filter(
                pk=int(preselect_tree), owner=request.user
            ).first()
            if matched_tree is not None:
                initial["tree"] = matched_tree.pk
        form = PostForm(initial=initial, user=request.user)
    return render(
        request,
        "core/post_form.html",
        {
            "form": form,
            "daily_limit": daily_limit,
            "daily_used": daily_used,
            "daily_remaining": max(0, daily_limit - daily_used),
            "limit_reached": limit_reached,
            "min_body_chars": min_body_chars,
        },
    )


@login_required
def post_edit(request, pk: int):
    qs = Post.objects.select_related("author")
    if not request.user.is_staff:
        qs = qs.filter(is_draft=False)
    post = get_object_or_404(qs, pk=pk)

    if post.author_id != request.user.id and not request.user.is_staff:
        return HttpResponseForbidden("仅帖子作者或管理员可编辑此帖。")

    edit_window = getattr(settings, "EDIT_WINDOW_MINUTES", 15)
    if not request.user.is_staff and not post.is_within_edit_window:
        if request.method == "POST":
            return HttpResponseForbidden(f"发布已超过 {edit_window} 分钟，帖子内容已锁定不可再编辑。")
        messages.error(request, f"发布已超过 {edit_window} 分钟，帖子内容已锁定不可再编辑。")
        return redirect("post_detail", pk=post.pk)

    min_body_chars = getattr(settings, "POST_MIN_BODY_CHARS", 30)
    if request.method == "POST":
        form = PostEditForm(request.POST, instance=post, user=post.author)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.edited_at = timezone.now()
            fields = ["title", "body_md", "url", "edited_at", "updated_at"]
            if "tree" in form.fields:
                fields.append("tree")
            updated.save(update_fields=fields)
            messages.success(request, "帖子修改已保存。")
            return redirect("post_detail", pk=post.pk)
    else:
        form = PostEditForm(instance=post, user=post.author)

    return render(
        request,
        "core/post_form.html",
        {
            "form": form,
            "is_edit": True,
            "post": post,
            "edit_window_minutes": edit_window,
            "min_body_chars": min_body_chars,
            "limit_reached": False,
        },
    )


# ---------------------------------------------------------------------------
# HTMX Interaction #1: Thank / Bookmark buttons
# ---------------------------------------------------------------------------
@login_required
@require_POST
def toggle_reaction(request, pk: int, kind: str):
    if kind not in (Reaction.KIND_THANK, Reaction.KIND_BOOKMARK):
        return HttpResponseForbidden("Invalid reaction kind")
    if kind == Reaction.KIND_THANK and not request.user.can_give_thanks:
        return HttpResponseForbidden("新客在 24 小时静默期内暂不能递热茶，但可以收藏。")
    post = get_object_or_404(Post, pk=pk, is_draft=False)
    if kind == Reaction.KIND_THANK and post.author_id == request.user.id:
        return HttpResponseForbidden("不能给自己发布的帖子递热茶，但可以收藏。")
    Reaction.toggle(request.user, post, kind)
    if kind == Reaction.KIND_THANK:
        request.user.try_unlock_invites()
    _attach_user_reactions([post], request.user)

    if request.htmx:
        if request.POST.get("mode") == "feed":
            return render(
                request,
                "partials/feed_tea_btn.html",
                {"post": post},
            )
        compact = request.POST.get("compact") == "1"
        return render(
            request,
            "partials/reaction_buttons.html",
            {"post": post, "compact": compact},
        )
    return redirect("post_detail", pk=post.pk)


# ---------------------------------------------------------------------------
# HTMX Interaction #2: Inline second-level reply form & submission
# ---------------------------------------------------------------------------
@login_required
@require_GET
def reply_form(request, pk: int):
    target = get_object_or_404(Comment.objects.select_related("author", "post"), pk=pk)
    root = target.parent if target.parent_id else target
    return render(
        request,
        "partials/reply_form.html",
        {
            "target": target,
            "root": root,
            "form": CommentForm(),
        },
    )


@login_required
@require_POST
def create_reply(request, pk: int):
    if request.user.is_in_silent_period:
        return HttpResponseForbidden("新成员静默期内请先在沙盒发言。")
    rate_err = _comment_rate_limit_error(request.user)
    if rate_err:
        return HttpResponse(rate_err, status=429, content_type="text/plain; charset=utf-8")
    target = get_object_or_404(Comment.objects.select_related("author", "post", "parent"), pk=pk)
    root = target.parent if target.parent_id else target
    form = CommentForm(request.POST)
    if not form.is_valid():
        if request.htmx:
            return render(
                request,
                "partials/reply_form.html",
                {"target": target, "root": root, "form": form},
                status=422,
            )
        return redirect("post_detail", pk=target.post_id)

    reply = form.save(commit=False)
    reply.post = target.post
    reply.author = request.user
    reply.parent = root
    reply.reply_to_user = target.author
    reply.save()
    request.user.try_unlock_invites()

    if request.htmx:
        return render(
            request,
            "partials/reply_created.html",
            {
                "comment": reply,
                "post": target.post,
                "root": root,
                "target": target,
                "is_reply": True,
            },
        )
    return redirect(f"/p/{target.post_id}/#c-{reply.pk}")


@login_required
def comment_edit(request, pk: int):
    comment = get_object_or_404(
        Comment.objects.select_related("post", "author", "reply_to_user"),
        pk=pk,
        post__is_draft=False,
    )
    if comment.author_id != request.user.id and not request.user.is_staff:
        return HttpResponseForbidden("仅评论作者或管理员可编辑此评论。")
    if comment.is_folded and not request.user.is_staff:
        return HttpResponseForbidden("已折叠的评论不可编辑。")

    edit_window = getattr(settings, "EDIT_WINDOW_MINUTES", 15)
    if not request.user.is_staff and not comment.is_within_edit_window:
        return HttpResponseForbidden(f"发布已超过 {edit_window} 分钟，评论已锁定不可再编辑。")

    if request.method == "POST":
        form = CommentForm(request.POST, instance=comment)
        if not form.is_valid():
            if request.htmx:
                return render(
                    request,
                    "partials/comment_edit_form.html",
                    {"comment": comment, "form": form, "edit_window_minutes": edit_window},
                    status=422,
                )
            messages.error(request, "评论内容不能为空。")
            return redirect(f"/p/{comment.post_id}/#c-{comment.pk}")

        updated = form.save(commit=False)
        updated.edited_at = timezone.now()
        updated.save(update_fields=["body_md", "edited_at"])
        _attach_user_comment_thanks([updated], request.user)
        if request.htmx:
            return render(
                request,
                "partials/comment_item.html",
                {
                    "comment": updated,
                    "post": comment.post,
                    "is_reply": comment.parent_id is not None,
                },
            )
        messages.success(request, "评论修改已保存。")
        return redirect(f"/p/{comment.post_id}/#c-{comment.pk}")

    form = CommentForm(instance=comment)
    return render(
        request,
        "partials/comment_edit_form.html",
        {"comment": comment, "form": form, "edit_window_minutes": edit_window},
    )


# ---------------------------------------------------------------------------
# HTMX Interaction #3: OP marks a comment as "帮了大忙"
# ---------------------------------------------------------------------------
@login_required
@require_POST
def toggle_helpful(request, pk: int):
    comment = get_object_or_404(Comment.objects.select_related("post", "author"), pk=pk)
    post = comment.post
    if post.author_id != request.user.id:
        return HttpResponseForbidden("仅帖子楼主可以点亮「帮了大忙」。")

    comment.is_helpful = not comment.is_helpful
    comment.save(update_fields=["is_helpful"])
    if comment.is_helpful:
        comment.author.try_unlock_invites()

    if request.htmx:
        return render(
            request,
            "partials/helpful_badge.html",
            {"comment": comment, "post": post},
        )
    return redirect(f"/p/{post.pk}/#c-{comment.pk}")


@login_required
@require_POST
def toggle_comment_thank(request, pk: int):
    if not request.user.can_give_thanks:
        return HttpResponseForbidden("新客在 24 小时静默期内暂不能递热茶。")
    comment = get_object_or_404(
        Comment.objects.select_related("post", "author"),
        pk=pk,
        is_folded=False,
        post__is_draft=False,
    )
    if comment.author_id == request.user.id:
        return HttpResponseForbidden("不能给自己的评论递热茶。")
    comment.user_thanked = CommentThank.toggle(request.user, comment)
    request.user.try_unlock_invites()
    if request.htmx:
        return render(request, "partials/comment_thank_btn.html", {"comment": comment})
    return redirect(f"/p/{comment.post_id}/#c-{comment.pk}")


# ---------------------------------------------------------------------------
# HTMX Interaction #4: HN-style community flagging (L3 布丁老农+) & staff comment fold
# ---------------------------------------------------------------------------
@login_required
@require_POST
def toggle_post_flag(request, pk: int):
    if not request.user.can_flag_posts:
        return HttpResponseForbidden("仅布丁老农与管理员可使用社区自动过滤标记。")
    post = get_object_or_404(Post, pk=pk, is_draft=False)
    if post.author_id == request.user.id:
        return HttpResponseForbidden("不能标记自己的帖子。")

    user_flagged = PostFlag.toggle(request.user, post)
    post.author.try_unlock_invites()
    if request.htmx:
        return render(
            request,
            "partials/flag_button.html",
            {"post": post, "user_flagged": user_flagged},
        )
    return redirect("post_detail", pk=post.pk)


@login_required
@require_POST
def staff_toggle_fold(request, pk: int):
    if not request.user.is_staff:
        return HttpResponseForbidden("仅站长可执行此操作。")
    comment = get_object_or_404(
        Comment.objects.select_related("post", "author", "reply_to_user"),
        pk=pk,
    )
    comment.is_folded = not comment.is_folded
    comment.save(update_fields=["is_folded"])
    comment.author.try_unlock_invites()
    _attach_user_comment_thanks([comment], request.user)

    if request.htmx:
        return render(
            request,
            "partials/comment_item.html",
            {
                "comment": comment,
                "post": comment.post,
                "is_reply": comment.parent_id is not None,
            },
        )
    return redirect(f"/p/{comment.post_id}/#c-{comment.pk}")


# ---------------------------------------------------------------------------
# Dual-track entry: Knock Request & Invite Code Registration
# ---------------------------------------------------------------------------
def knock_request(request):
    knock_open = getattr(settings, "KNOCK_OPEN", True)
    cooldown_days = getattr(settings, "KNOCK_COOLDOWN_DAYS", 30)
    email_cooldown_limit = getattr(settings, "KNOCK_EMAIL_COOLDOWN_LIMIT", 2)
    ip_daily_limit = getattr(settings, "KNOCK_IP_DAILY_LIMIT", 2)
    min_submit_seconds = getattr(settings, "KNOCK_MIN_SUBMIT_SECONDS", 4)
    turnstile_site_key = getattr(settings, "TURNSTILE_SITE_KEY", "").strip()
    turnstile_secret_key = getattr(settings, "TURNSTILE_SECRET_KEY", "").strip()
    turnstile_enabled = bool(turnstile_site_key and turnstile_secret_key)

    submitted = False
    knock_ts = _make_knock_ts_token()

    if request.method == "POST":
        if not knock_open:
            messages.error(request, "当前敲门入谷通道暂时关闭，仅开放老谷民邀请入谷。")
            return redirect("knock")
        if (request.POST.get("website_hp") or "").strip():
            # Invisible honeypot triggered by a bot: silently discard without saving.
            submitted = True
            form = KnockRequestForm()
        else:
            posted_ts = (request.POST.get("knock_ts") or "").strip()
            ts_ok, ts_reason = _verify_knock_ts_token(posted_ts, min_submit_seconds)
            if ts_reason != "invalid" and posted_ts:
                # Preserve valid original timestamp across form errors so humans aren't penalized on retry.
                knock_ts = posted_ts

            form = KnockRequestForm(request.POST)
            if form.is_valid():
                client_ip = _get_client_ip(request)
                if not ts_ok:
                    if ts_reason == "too_fast":
                        form.add_error(
                            None,
                            "提交过快，请认真填写自我介绍后再轻敲谷门。",
                        )
                    else:
                        knock_ts = _make_knock_ts_token()
                        form.add_error(
                            None,
                            "页面表单已过期，请稍候片刻后重新点击提交。",
                        )
                elif turnstile_enabled and not _verify_turnstile_token(
                    request.POST.get("cf-turnstile-response", ""), client_ip
                ):
                    form.add_error(
                        None,
                        "人机验证未通过，请完成下方验证后再提交。",
                    )
                else:
                    email = form.cleaned_data["email"].strip()
                    norm_email = normalize_email_address(email)
                    now = timezone.now()
                    since = now - timedelta(days=cooldown_days)
                    email_knocks = KnockRequest.objects.filter(
                        Q(normalized_email=norm_email) | Q(email__iexact=email)
                    )
                    if email_is_registered(email):
                        form.add_error(
                            "email",
                            "该邮箱已注册过布丁谷账号，请直接登录。",
                        )
                    elif email_knocks.filter(status=KnockRequest.STATUS_PENDING).exists():
                        form.add_error(
                            "email",
                            "该邮箱已有待审核的敲门申请，请耐心等待守谷人处理，无需重复提交。",
                        )
                    elif email_knocks.filter(
                        status=KnockRequest.STATUS_APPROVED,
                        invite_code__isnull=False,
                        invite_code__used_by__isnull=True,
                        invite_code__expires_at__gt=now,
                    ).exists():
                        form.add_error(
                            "email",
                            "该邮箱的敲门申请已通过，邀请码已发往你的邮箱（请顺便检查垃圾箱），可直接前往注册页入谷。",
                        )
                    elif email_knocks.filter(created_at__gte=since).count() >= email_cooldown_limit:
                        form.add_error(
                            "email",
                            f"该邮箱在最近 {cooldown_days} 天内已达到提交上限（{email_cooldown_limit} 次），请勿重复提交，耐心等待审核。",
                        )
                    elif (
                        client_ip
                        and KnockRequest.objects.filter(
                            submit_ip=client_ip,
                            created_at__gte=now - timedelta(hours=24),
                        ).count()
                        >= ip_daily_limit
                    ):
                        form.add_error(
                            None,
                            "当前网络在 24 小时内提交申请次数过多，请明天再试。",
                        )
                    else:
                        knock = form.save(commit=False)
                        knock.normalized_email = norm_email
                        knock.submit_ip = client_ip
                        knock.save()
                        submitted = True
                        form = KnockRequestForm()
                        knock_ts = _make_knock_ts_token()
    else:
        form = KnockRequestForm()
    return render(
        request,
        "core/knock.html",
        {
            "form": form,
            "submitted": submitted,
            "knock_open": knock_open,
            "cooldown_days": cooldown_days,
            "knock_ts": knock_ts,
            "turnstile_site_key": turnstile_site_key if turnstile_enabled else "",
        },
    )


LEGEND_PASS_SIGNER_SALT = "budingu-legend-pass-v1"
LEGEND_PASS_MAX_AGE_SECONDS = 86400  # 24 hours


def _make_legend_pass_token(score_row: GameDailyScore) -> str:
    signer = TimestampSigner(salt=LEGEND_PASS_SIGNER_SALT)
    return signer.sign(f"{score_row.pk}:{score_row.day_key}:{score_row.guest_token}")


def _resolve_legend_pass(token: str) -> GameDailyScore | None:
    raw = (token or "").strip()
    if not raw or len(raw) > 256:
        return None
    signer = TimestampSigner(salt=LEGEND_PASS_SIGNER_SALT)
    try:
        unsigned = signer.unsign(raw, max_age=LEGEND_PASS_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    parts = unsigned.split(":", 2)
    if len(parts) != 3:
        return None
    pk_str, day_key, guest_token = parts
    try:
        row_pk = int(pk_str)
    except ValueError:
        return None
    if not guest_token:
        return None
    row = GameDailyScore.objects.filter(
        pk=row_pk,
        slug="trap-pony",
        day_key=day_key,
        guest_token=guest_token,
        user__isnull=True,
    ).first()
    if row is None:
        return None
    optimal = get_game_optimal_score("trap-pony", day_key)
    if optimal is None or row.score < optimal:
        return None
    return row


def register(request):
    raw_next = (request.POST.get("next") or request.GET.get("next") or "").strip()
    next_url = (
        raw_next
        if raw_next and url_has_allowed_host_and_scheme(raw_next, allowed_hosts={request.get_host()}, require_https=request.is_secure())
        else ""
    )

    if request.user.is_authenticated:
        return redirect(next_url or "home")

    open_registration = getattr(settings, "OPEN_REGISTRATION", False)
    raw_legend = (request.POST.get("legend") or request.GET.get("legend") or "").strip()
    legend_row = _resolve_legend_pass(raw_legend) if raw_legend else None
    legend_invalid = bool(raw_legend and legend_row is None)

    turnstile_site_key = getattr(settings, "TURNSTILE_SITE_KEY", "")
    turnstile_secret_key = getattr(settings, "TURNSTILE_SECRET_KEY", "")
    turnstile_enabled = bool((open_registration or legend_row is not None) and turnstile_site_key and turnstile_secret_key)

    initial = {}
    raw_code = request.GET.get("code", "").strip().upper()
    if raw_code:
        initial["invite_code"] = raw_code
        linked_knock = (
            KnockRequest.objects.select_related("invite_code")
            .filter(
                invite_code__code=raw_code,
                invite_code__used_by__isnull=True,
                invite_code__expires_at__gt=timezone.now(),
            )
            .first()
        )
        if linked_knock and linked_knock.email:
            initial["email"] = linked_knock.email

    if request.method == "POST":
        form = InviteRegisterForm(
            request.POST,
            open_registration=open_registration,
            allow_legend_pass=legend_row is not None,
        )
        if form.is_valid():
            invite_obj = getattr(form, "_invite_obj", None)
            # When registering without an invite code, verify Turnstile if configured.
            if invite_obj is None and turnstile_enabled:
                cf_token = (request.POST.get("cf-turnstile-response") or "").strip()
                if not _verify_turnstile_token(cf_token, _get_client_ip(request)):
                    form.add_error(None, "请完成下方人机验证后再提交注册。")
            if not form.errors:
                now = timezone.now()
                if invite_obj is not None:
                    with transaction.atomic():
                        invite = InviteCode.objects.select_for_update().get(pk=invite_obj.pk)
                        inviter = (
                            User.objects.select_for_update().filter(pk=invite.created_by_id).first()
                            if invite.created_by_id
                            else None
                        )
                        if not invite.is_valid:
                            form.add_error("invite_code", "该邀请码已被使用或已过期。")
                        elif (
                            inviter is not None
                            and not inviter.is_staff
                            and (
                                not inviter.is_active
                                or inviter.invite_revoked
                                or inviter.is_invite_frozen
                                or inviter.invite_quota <= 0
                            )
                        ):
                            form.add_error("invite_code", "该邀请码对应的邀请额度已失效。")
                        else:
                            user = form.save(commit=False)
                            user.role = User.ROLE_CREATOR
                            user.invited_by = inviter
                            user.save()
                            invite.used_by = user
                            invite.used_at = now
                            invite.save(update_fields=["used_by", "used_at"])
                            if inviter is not None and inviter.invite_quota > 0:
                                inviter.invite_quota -= 1
                                inviter.save(update_fields=["invite_quota"])
                                if not inviter.is_staff and inviter.invite_quota == 0:
                                    InviteCode.objects.filter(
                                        created_by=inviter,
                                        used_by__isnull=True,
                                        expires_at__gt=now,
                                    ).update(expires_at=now)
                            login(request, user)
                            messages.success(
                                request,
                                f"欢迎入谷，{user.username}（{user.member_tier_label}）！去谷林玩小游戏、写反馈或种下你的第一棵游戏树吧！",
                            )
                            return redirect(next_url or "home")
                elif legend_row is not None:
                    with transaction.atomic():
                        locked_score = (
                            GameDailyScore.objects.select_for_update()
                            .filter(
                                pk=legend_row.pk,
                                slug="trap-pony",
                                guest_token=legend_row.guest_token,
                                user__isnull=True,
                            )
                            .first()
                        )
                        if locked_score is None:
                            form.add_error(None, "该传奇大牧场入谷密匙已被使用，请凭邀请码注册。")
                        else:
                            legend_inviter = (
                                User.objects.filter(username__iexact="bud", is_active=True).first()
                                or User.objects.filter(is_superuser=True, is_active=True).order_by("id").first()
                            )
                            user = form.save(commit=False)
                            user.role = User.ROLE_CREATOR
                            if legend_inviter is not None:
                                user.invited_by = legend_inviter
                            user.save()
                            # Immediately claim the legend score row so the signed pass is single-use!
                            locked_score.user = user
                            locked_score.guest_token = ""
                            locked_score.save(update_fields=["user", "guest_token", "updated_at"])
                            login(request, user)
                            messages.success(
                                request,
                                f"👑 欢迎传奇牧场主 {user.username}（{user.member_tier_label}）破格入住布丁谷！你的 {locked_score.score} 格满分战绩已自动认领。",
                            )
                            return redirect(next_url or "home")
                else:
                    user = form.save(commit=False)
                    user.role = User.ROLE_CREATOR
                    user.save()
                    login(request, user)
                    messages.success(
                        request,
                        f"欢迎入谷，{user.username}（{user.member_tier_label}）！去谷林玩小游戏、写反馈或种下你的第一棵游戏树吧！",
                    )
                    return redirect(next_url or "home")
    else:
        form = InviteRegisterForm(
            initial=initial,
            open_registration=open_registration,
            allow_legend_pass=legend_row is not None,
        )

    return render(
        request,
        "core/register.html",
        {
            "form": form,
            "open_registration": open_registration,
            "turnstile_site_key": turnstile_site_key if turnstile_enabled else "",
            "next_url": next_url,
            "legend_row": legend_row,
            "legend_token": raw_legend if legend_row is not None else "",
            "legend_invalid": legend_invalid,
        },
    )


def user_avatar(request, username: str):
    """Serve a member's crisp 16x16 pixel SVG avatar with immutable versioned caching."""
    member = get_object_or_404(User, username=username)
    svg = render_avatar_svg(member.avatar_config, seed=member.username)
    response = HttpResponse(svg, content_type="image/svg+xml; charset=utf-8")
    response["X-Content-Type-Options"] = "nosniff"
    if request.GET.get("v") == member.avatar_hash:
        response["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response["Cache-Control"] = "public, max-age=3600"
    return response


# ---------------------------------------------------------------------------
# Profile, Public Invite Tree, & Member Invite Quota
# ---------------------------------------------------------------------------
def profile(request, username: str):
    member = get_object_or_404(User.objects.select_related("invited_by"), username=username)
    member.try_unlock_invites()
    hide_threshold = getattr(settings, "FLAG_HIDE_THRESHOLD", 3)
    posts_count = (
        Post.objects.filter(author=member, is_draft=False)
        .filter(Q(flag_exempt=True) | Q(flags_count__lt=hide_threshold))
        .count()
    )
    comments_count = Comment.objects.filter(
        author=member, is_folded=False, post__is_draft=False
    ).count()
    total_thanks = member.total_received_thanks()
    given_thanks = member.total_given_thanks()
    member_trees = list(member.project_trees.order_by("-stage_updated_at", "-created_at"))
    active_trees = [t for t in member_trees if t.is_active]
    archived_trees = [t for t in member_trees if t.is_archived]
    max_active_trees = member.max_active_trees

    adopted_feedback_count = member.adopted_feedback_count()
    watered_trees_count = member.watered_trees_count()
    adopted_notes = list(
        TreeNote.objects.filter(author=member, is_folded=False, is_adopted=True)
        .exclude(tree__owner=member)
        .select_related("tree", "tree__owner")
        .order_by("-adopted_at", "-created_at")[:6]
    )
    recent_watered_trees = []
    seen_tids = set()
    for row in (
        TreeWater.objects.filter(user=member)
        .select_related("tree", "tree__owner")
        .order_by("-created_at")[:30]
    ):
        if row.tree_id not in seen_tids:
            seen_tids.add(row.tree_id)
            recent_watered_trees.append(row.tree)
            if len(recent_watered_trees) >= 6:
                break

    return render(
        request,
        "core/profile.html",
        {
            "member": member,
            "posts_count": posts_count,
            "comments_count": comments_count,
            "total_thanks": total_thanks,
            "given_thanks": given_thanks,
            "total_received_waters": member.total_received_waters(),
            "active_tree": active_trees[0] if active_trees else None,
            "active_trees": active_trees,
            "archived_trees": archived_trees,
            "max_active_trees": max_active_trees,
            "can_plant_more_trees": len(active_trees) < max_active_trees,
            "adopted_feedback_count": adopted_feedback_count,
            "watered_trees_count": watered_trees_count,
            "adopted_notes": adopted_notes,
            "recent_watered_trees": recent_watered_trees,
        },
    )


def profile_posts(request, username: str):
    member = get_object_or_404(User, username=username)
    qs = _base_post_queryset().filter(author=member).order_by("-created_at")
    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    _attach_user_reactions(page_obj.object_list, request.user)
    is_own_profile = request.user.is_authenticated and request.user.pk == member.pk
    return render(
        request,
        "core/profile_posts.html",
        {
            "member": member,
            "page_obj": page_obj,
            "is_own_profile": is_own_profile,
            "feed": "my_posts" if is_own_profile else "",
        },
    )


def profile_comments(request, username: str):
    member = get_object_or_404(User, username=username)
    qs = (
        Comment.objects.filter(author=member, is_folded=False, post__is_draft=False)
        .select_related("author", "post", "reply_to_user")
        .order_by("-created_at")
    )
    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_obj.object_list = _attach_user_comment_thanks(page_obj.object_list, request.user)
    is_own_profile = request.user.is_authenticated and request.user.pk == member.pk
    return render(
        request,
        "core/profile_comments.html",
        {
            "member": member,
            "page_obj": page_obj,
            "is_own_profile": is_own_profile,
            "feed": "my_comments" if is_own_profile else "",
        },
    )


@login_required
def profile_edit(request):
    request.user.try_unlock_invites()
    can_showcase = request.user.can_showcase_project
    if request.method == "POST":
        form = ProfileEditForm(request.POST, instance=request.user, can_showcase=can_showcase)
        if form.is_valid():
            form.save()
            messages.success(request, "个人资料已更新。")
            return redirect("profile", username=request.user.username)
    else:
        form = ProfileEditForm(instance=request.user, can_showcase=can_showcase)
    avatar_initial = (
        normalize_avatar_config(request.POST.get("avatar_config"), seed=request.user.username)
        if request.method == "POST"
        else request.user.normalized_avatar_config
    )
    return render(
        request,
        "core/profile_edit.html",
        {
            "form": form,
            "avatar_spec": get_avatar_editor_spec(),
            "avatar_initial": avatar_initial,
            "can_showcase": can_showcase,
        },
    )


@login_required
@require_POST
def profile_avatar_update(request):
    """Immediately persist a logged-in member's customized 16x16 pixel avatar."""
    cfg = normalize_avatar_config(
        request.POST.get("avatar_config"),
        seed=request.user.username,
    )
    request.user.avatar_config = cfg
    request.user.save(update_fields=["avatar_config"])
    return JsonResponse(
        {
            "ok": True,
            "avatar_url": request.user.avatar_url,
            "avatar_config": request.user.normalized_avatar_config,
        }
    )


@login_required
def invites(request):
    request.user.try_unlock_invites()
    now = timezone.now()
    expire_hours = getattr(settings, "INVITE_EXPIRE_HOURS", 24)
    invite_cap = request.user.invite_cap
    is_l3 = request.user.is_l3_cultivator()
    is_l4 = request.user.is_l4_elder()
    is_l5 = request.user.is_l5_keeper()
    invited_l3_count = request.user.invited_l3_count() if is_l3 else 0

    all_invites = list(
        InviteCode.objects.filter(created_by=request.user)
        .select_related("used_by")
        .order_by("-created_at")
    )
    registered_invites = [inv for inv in all_invites if inv.used_by_id is not None]
    active_unused_invites = [inv for inv in all_invites if inv.used_by_id is None and inv.is_valid]
    expired_invites = [inv for inv in all_invites if inv.used_by_id is None and not inv.is_valid]

    total_issued_count = len(all_invites)
    registered_count = len(registered_invites)
    active_unused_count = len(active_unused_invites)
    expired_count = len(expired_invites)

    max_active_allowed = (
        request.user.invite_quota
        if request.user.is_staff
        else min(request.user.invite_quota, invite_cap)
    )
    remaining_generatable = max(0, max_active_allowed - active_unused_count)
    can_generate_more = (
        (request.user.is_staff and request.user.invite_quota > 0 and active_unused_count < max_active_allowed)
        or (
            not request.user.is_staff
            and request.user.invite_unlocked
            and not request.user.invite_revoked
            and not request.user.is_invite_frozen
            and request.user.invite_quota > 0
            and active_unused_count < max_active_allowed
        )
    )

    if request.method == "POST":
        note = request.POST.get("note", "").strip()[:120]
        if len(note) < 2:
            messages.error(request, "生成邀请码必须填写备注（至少 2 个字），请说明邀请对象或来源。")
            return redirect("invites")

        if request.user.is_staff:
            if request.user.invite_quota <= 0:
                messages.error(request, "当前剩余邀请额度为 0，如需继续发放请在后台补充额度。")
                return redirect("invites")
            if active_unused_count >= max_active_allowed:
                messages.error(
                    request,
                    f"当前待使用的有效邀请码已达剩余额度上限（{max_active_allowed} 枚），待使用或作废后可继续生成。",
                )
                return redirect("invites")
        else:
            if request.user.invite_revoked:
                messages.error(request, "因存在恶意放水或倒卖邀请码行为，你的邀请权已被收回。")
                return redirect("invites")
            if request.user.is_invite_frozen:
                messages.error(
                    request,
                    f"因受邀账号在入谷 30 天内违规被封，你的邀请功能正处于冷静期，将于 {timezone.localtime(request.user.invite_frozen_until):%Y-%m-%d %H:%M} 自动恢复。",
                )
                return redirect("invites")
            if not request.user.invite_unlocked or request.user.invite_quota <= 0:
                messages.error(request, "你当前没有可用的邀请额度。")
                return redirect("invites")
            if active_unused_count >= max_active_allowed:
                messages.error(
                    request,
                    f"你当前最多同时持有 {max_active_allowed} 枚未使用的有效邀请码，待其使用、作废或 {expire_hours} 小时失效后可再次生成。",
                )
                return redirect("invites")

        # Note: Quota is only consumed when the invitee completes registration,
        # so an expired or voided unused code never wastes the member's quota.
        invite = InviteCode.objects.create(created_by=request.user, note=note)
        messages.success(
            request,
            f"已生成邀请码：{invite.code}（备注：{invite.note} · {expire_hours} 小时内有效，超时未用不扣额度）",
        )
        return redirect("invites")

    status_filter = request.GET.get("status", "all").strip()
    if status_filter == "registered":
        filtered_invites = registered_invites
    elif status_filter == "active":
        filtered_invites = active_unused_invites
    elif status_filter == "expired":
        filtered_invites = expired_invites
    else:
        status_filter = "all"
        filtered_invites = all_invites

    return render(
        request,
        "core/invites.html",
        {
            "user_invites": filtered_invites,
            "status_filter": status_filter,
            "total_issued_count": total_issued_count,
            "registered_count": registered_count,
            "active_unused_invites": active_unused_invites,
            "active_unused_count": active_unused_count,
            "expired_count": expired_count,
            "max_active_allowed": max_active_allowed,
            "remaining_generatable": remaining_generatable,
            "can_generate_more": can_generate_more,
            "invite_cap": invite_cap,
            "expire_hours": expire_hours,
            "is_l3": is_l3,
            "is_l4": is_l4,
            "is_l5": is_l5,
            "invited_l3_count": invited_l3_count,
            "l4_min_invited_l3": getattr(settings, "L4_MIN_INVITED_L3", 10),
            "l4_cap": getattr(settings, "L4_INVITE_CAP", 3),
            "l5_min_invited_l3": getattr(settings, "L5_MIN_INVITED_L3", 100),
            "l5_cap": getattr(settings, "L5_INVITE_CAP", 10),
            "settled_days_int": int(request.user.settled_days),
            "unique_thankers": request.user.unique_thankers_count(),
            "total_thanks": request.user.total_received_thanks(),
            "unique_supporters": request.user.unique_supporters_count(),
            "total_support": request.user.total_received_support(),
            "adopted_feedback_count": request.user.adopted_feedback_count(),
            "player_l2_adopted": getattr(settings, "PLAYER_L2_ADOPTED_FEEDBACK", 5),
            "player_l3_adopted": getattr(settings, "PLAYER_L3_ADOPTED_FEEDBACK", 15),
            "has_violation": request.user.has_moderation_violation(),
            "l2_days": getattr(settings, "L2_SETTLED_DAYS", 10),
            "l2_thankers": getattr(settings, "L2_UNIQUE_THANKERS", 5),
            "l2_cap": getattr(settings, "L2_INVITE_CAP", 1),
            "l3_days": getattr(settings, "L3_SETTLED_DAYS", 30),
            "l3_thanks": getattr(settings, "L3_MIN_THANKS", 30),
            "l3_thankers": getattr(settings, "L3_UNIQUE_THANKERS", 10),
            "l3_cap": getattr(settings, "L3_INVITE_CAP", 1),
            "fallback_refill_days": getattr(settings, "INVITE_FALLBACK_REFILL_DAYS", 15),
            "active_member_settled_days": getattr(settings, "ACTIVE_MEMBER_SETTLED_DAYS", 7),
        },
    )


@login_required
@require_POST
def revoke_invite(request, pk: int):
    """Allow a member to manually void their own unused valid invite code without losing quota."""
    invite = get_object_or_404(InviteCode, pk=pk, created_by=request.user, used_by__isnull=True)
    if invite.is_valid:
        invite.expires_at = timezone.now()
        invite.save(update_fields=["expires_at"])
        messages.info(request, f"已作废邀请码 {invite.code}（不扣除额度，可随时重新生成）。")
    return redirect("invites")


def recent_comments(request):
    """回应：全站最新公开评论时间流 (/comments/)。"""
    qs = (
        Comment.objects.filter(is_folded=False, post__is_draft=False)
        .select_related("author", "post", "reply_to_user")
        .order_by("-created_at")
    )
    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_obj.object_list = _attach_user_comment_thanks(page_obj.object_list, request.user)
    return render(
        request,
        "core/comments.html",
        {
            "feed": "comments",
            "page_obj": page_obj,
        },
    )


@login_required
def notifications(request):
    """极简回应提醒 (/notifications/)：展示他人对你帖子、评论或谷林项目树的留言，打开即标记已读。"""
    prev_read_at = request.user.notifications_read_at
    comment_items = list(request.user.reply_notifications_queryset()[:120])
    tree_note_items = list(request.user.tree_note_notifications_queryset()[:120])
    adopted_items = list(request.user.adopted_feedback_notifications_queryset()[:120])

    merged = []
    for c in comment_items:
        merged.append(
            {
                "kind": "comment",
                "created_at": c.created_at,
                "is_unread": prev_read_at is None or c.created_at > prev_read_at,
                "is_direct_reply": c.reply_to_user_id == request.user.pk,
                "comment": c,
            }
        )
    for n in tree_note_items:
        merged.append(
            {
                "kind": "tree_note",
                "created_at": n.created_at,
                "is_unread": prev_read_at is None or n.created_at > prev_read_at,
                "tree_note": n,
            }
        )
    for a in adopted_items:
        merged.append(
            {
                "kind": "adopted_note",
                "created_at": a.adopted_at or a.created_at,
                "is_unread": prev_read_at is None or (a.adopted_at or a.created_at) > prev_read_at,
                "tree_note": a,
            }
        )
    merged.sort(key=lambda item: item["created_at"], reverse=True)

    paginator = Paginator(merged, 30)
    page_obj = paginator.get_page(request.GET.get("page"))

    page_comments = [item["comment"] for item in page_obj.object_list if item["kind"] == "comment"]
    _attach_user_comment_thanks(page_comments, request.user)

    now = timezone.now()
    User.objects.filter(pk=request.user.pk).update(notifications_read_at=now)
    request.user.notifications_read_at = now

    return render(
        request,
        "core/notifications.html",
        {
            "feed": "notifications",
            "page_obj": page_obj,
        },
    )


def invite_tree(request):
    """布丁谷公开家族树 (/tree/)：展示全谷谷民的邀请与信任传承脉络（L5 守谷人独立单开成脉，违规封禁节点标灰公示）。"""
    members = list(
        User.objects.select_related("invited_by")
        .exclude(username="system_radar")
        .order_by("id")
    )
    by_id = {u.pk: u for u in members}
    children_map = {u.pk: [] for u in members}
    roots = []
    direct_counts = Counter(u.invited_by_id for u in members if u.invited_by_id)
    l5_threshold = getattr(settings, "L5_MIN_INVITED_L3", 100)
    l5_ids = {
        u.pk
        for u in members
        if direct_counts.get(u.pk, 0) > l5_threshold and u.is_l5_keeper()
    }

    for u in members:
        if u.pk in l5_ids:
            # L5 守谷人享「家族树单开」特权，独立成根展示自己的支脉
            roots.append(u)
        elif u.invited_by_id and u.invited_by_id in by_id and u.invited_by_id != u.pk:
            children_map[u.invited_by_id].append(u)
        else:
            roots.append(u)

    def build_node(user_obj, depth=0, visited=None):
        visited = visited or set()
        independent_branch = bool(depth == 0 and user_obj.pk in l5_ids and user_obj.invited_by_id)
        if user_obj.pk in visited or depth > 20:
            return {
                "user": user_obj,
                "children": [],
                "descendant_count": 0,
                "depth": depth,
                "independent_branch": independent_branch,
            }
        next_visited = visited | {user_obj.pk}
        kids = [build_node(child, depth + 1, next_visited) for child in children_map[user_obj.pk]]
        descendants = sum(1 + k["descendant_count"] for k in kids)
        return {
            "user": user_obj,
            "children": kids,
            "descendant_count": descendants,
            "depth": depth,
            "independent_branch": independent_branch,
        }

    tree_roots = [build_node(root) for root in roots]

    return render(
        request,
        "core/tree.html",
        {
            "tree_roots": tree_roots,
            "total_members": len(members),
        },
    )


def sandbox(request):
    """谷口黑板 / 24 小时阅后即焚沙盒区 (/sandbox/)。"""
    SandboxNote.purge_expired()

    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect("login")
        form = SandboxNoteForm(request.POST)
        if form.is_valid():
            note = form.save(commit=False)
            note.author = request.user
            note.save()
            messages.success(request, "已写上谷口黑板（24 小时后自动擦除）。")
            return redirect("sandbox")
    else:
        form = SandboxNoteForm()

    notes = list(
        SandboxNote.objects.filter(created_at__gte=SandboxNote.active_cutoff())
        .select_related("author")
        .order_by("-created_at")[:100]
    )

    if request.user.is_authenticated and notes:
        thanked_ids = set(
            SandboxThank.objects.filter(
                user=request.user, note_id__in=[n.pk for n in notes]
            ).values_list("note_id", flat=True)
        )
        for n in notes:
            n.user_thanked = n.pk in thanked_ids
    else:
        for n in notes:
            n.user_thanked = False

    return render(
        request,
        "core/sandbox.html",
        {
            "feed": "sandbox",
            "notes": notes,
            "form": form,
        },
    )


@login_required
@require_POST
def sandbox_thank(request, pk: int):
    if not request.user.can_give_thanks:
        return HttpResponseForbidden("新客在 24 小时静默期内暂不能递热茶。")
    note = get_object_or_404(
        SandboxNote.objects.filter(created_at__gte=SandboxNote.active_cutoff()),
        pk=pk,
    )
    active = SandboxThank.toggle(request.user, note)
    note.user_thanked = active
    if request.htmx:
        return render(request, "partials/sandbox_thank_btn.html", {"note": note})
    return redirect("sandbox")


@login_required
@require_POST
def sandbox_delete(request, pk: int):
    note = get_object_or_404(SandboxNote, pk=pk)
    if note.author_id != request.user.id and not request.user.is_staff:
        return HttpResponseForbidden("仅作者或站长可擦除该条留言。")
    note.delete()
    messages.info(request, "已擦除该条黑板留言。")
    return redirect("sandbox")


def about(request):
    return render(request, "core/about.html")


# ---------------------------------------------------------------------------
# Valley Forest (谷林): One active project tree per member + full lifecycle
# ---------------------------------------------------------------------------
@require_GET
def tree_icon_svg(request, species: str, stage: str):
    """Serve a crisp 16x16 pixel SVG icon for a tree species and lifecycle stage."""
    if species not in TREE_SPECIES_MAP or stage not in TREE_STAGE_MAP:
        raise Http404("Unknown tree species or stage")
    svg = render_tree_svg(species, stage)
    response = HttpResponse(svg, content_type="image/svg+xml; charset=utf-8")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-cache" if settings.DEBUG else "public, max-age=604800"
    return response


def _attach_tree_water_state(trees, user) -> tuple[int, int]:
    """Annotate each tree with watered_today bool and return (daily_used, daily_limit)."""
    trees = list(trees)
    daily_limit = max(1, int(getattr(settings, "TREE_WATER_DAILY_LIMIT", 10)))
    if not user.is_authenticated:
        for t in trees:
            t.watered_today = False
        return 0, daily_limit

    today = timezone.localdate()
    today_tree_ids = set(
        TreeWater.objects.filter(user=user, watered_on=today).values_list("tree_id", flat=True)
    )
    for t in trees:
        t.watered_today = t.pk in today_tree_ids
    return len(today_tree_ids), daily_limit


def _tree_note_rate_limit_error(user) -> str | None:
    if user.is_staff:
        return None
    now = timezone.now()
    per_min = getattr(settings, "COMMENT_RATE_PER_MINUTE", 2)
    per_hour = getattr(settings, "COMMENT_RATE_PER_HOUR", 20)
    recent_min = TreeNote.objects.filter(author=user, created_at__gte=now - timedelta(minutes=1)).count()
    if recent_min >= per_min:
        return f"留言太快啦，请稍作沉淀再发（每分钟最多 {per_min} 条）。"
    recent_hour = TreeNote.objects.filter(author=user, created_at__gte=now - timedelta(hours=1)).count()
    if recent_hour >= per_hour:
        return f"你过去 1 小时留言较多（上限 {per_hour} 条），休息一下再来逛谷林吧。"
    return None


def forest(request):
    """谷林 (/forest/)：按益智类型、浏览器直玩与生命阶段浏览所有益智游戏树。"""
    hide_threshold = getattr(settings, "FLAG_HIDE_THRESHOLD", 3)
    stage_filter = request.GET.get("stage", "all").strip()
    valid_stages = set(TREE_STAGE_MAP.keys())
    if stage_filter not in valid_stages:
        stage_filter = "all"

    genre_filter = request.GET.get("genre", "all").strip()
    valid_genres = {code for code, _ in ProjectTree.GENRE_CHOICES}
    if genre_filter not in valid_genres:
        genre_filter = "all"

    base_qs = ProjectTree.objects.all()
    if genre_filter != "all":
        base_qs = base_qs.filter(genre=genre_filter)

    raw_counts = dict(
        base_qs.values("stage")
        .annotate(total=Count("id"))
        .values_list("stage", "total")
    )
    total_count = sum(raw_counts.values())
    stage_tabs = [
        {"id": "all", "label": "全部", "count": total_count},
        *[
            {
                "id": item["id"],
                "label": item["label"],
                "count": raw_counts.get(item["id"], 0),
            }
            for item in TREE_STAGES
        ],
    ]

    qs = (
        base_qs.select_related("owner")
        .annotate(
            visible_posts_count=Count(
                "posts",
                filter=Q(posts__is_draft=False)
                & (Q(posts__flag_exempt=True) | Q(posts__flags_count__lt=hide_threshold)),
                distinct=True,
            ),
            visible_notes_count=Count(
                "notes",
                filter=Q(notes__is_folded=False),
                distinct=True,
            ),
            logs_count=Count("logs", distinct=True),
        )
        .order_by("-stage_updated_at", "-created_at")
    )
    if stage_filter != "all":
        qs = qs.filter(stage=stage_filter)

    paginator = Paginator(qs, 24)
    page_obj = paginator.get_page(request.GET.get("page"))
    water_daily_used, water_daily_limit = _attach_tree_water_state(
        page_obj.object_list, request.user
    )

    my_active_trees = []
    my_max_active_trees = 0
    if request.user.is_authenticated:
        request.user.try_unlock_invites()
        my_max_active_trees = request.user.max_active_trees
        if my_max_active_trees > 0:
            my_active_trees = list(
                ProjectTree.objects.filter(owner=request.user)
                .exclude(stage=ProjectTree.STAGE_WITHERED)
                .order_by("-stage_updated_at", "-created_at")
            )
    my_active_tree = my_active_trees[0] if my_active_trees else None
    my_active_trees_count = len(my_active_trees)
    can_plant_more = (
        request.user.is_authenticated
        and my_max_active_trees > 0
        and my_active_trees_count < my_max_active_trees
    )

    return render(
        request,
        "core/forest.html",
        {
            "feed": "forest",
            "page_obj": page_obj,
            "stage_filter": stage_filter,
            "genre_filter": genre_filter,
            "genre_choices": ProjectTree.GENRE_CHOICES,
            "stage_tabs": stage_tabs,
            "my_active_tree": my_active_tree,
            "my_active_trees": my_active_trees,
            "my_active_trees_count": my_active_trees_count,
            "my_max_active_trees": my_max_active_trees,
            "can_plant_more": can_plant_more,
            "min_archive_days": getattr(settings, "TREE_MIN_ARCHIVE_DAYS", 7),
            "water_daily_used": water_daily_used,
            "water_daily_limit": water_daily_limit,
        },
    )


@login_required
def tree_plant(request):
    """种下一棵益智游戏树 (/forest/plant/)：L1 布丁小农=3 / L2 布丁耕者=6 / L3 布丁老农=12 棵活树，归档一棵补一棵。"""
    request.user.try_unlock_invites()

    max_active_trees = request.user.max_active_trees
    existing_trees = list(
        ProjectTree.objects.filter(owner=request.user)
        .exclude(stage=ProjectTree.STAGE_WITHERED)
        .order_by("-stage_updated_at", "-created_at")
    )
    active_count = len(existing_trees)
    if active_count >= max_active_trees:
        messages.info(
            request,
            f"你当前已种满 {active_count} / {max_active_trees} 棵活树（{request.user.member_tier_label}上限，归档一棵即可补种一棵；晋升 L2 布丁耕者可种 6 棵、L3 布丁老农可种 12 棵）。",
        )
        return redirect("forest")

    if request.method == "POST":
        form = ProjectTreePlantForm(request.POST, user=request.user)
        if form.is_valid():
            note = form.cleaned_data.get("note", "")
            with transaction.atomic():
                locked_user = User.objects.select_for_update().get(pk=request.user.pk)
                locked_max = locked_user.max_active_trees
                locked_active = (
                    ProjectTree.objects.filter(owner=locked_user)
                    .exclude(stage=ProjectTree.STAGE_WITHERED)
                    .count()
                )
                if locked_active >= locked_max:
                    messages.warning(
                        request,
                        f"你当前已达同时种树上限（{locked_active} / {locked_max} 棵），归档一棵后即可补种。",
                    )
                    return redirect("forest")
                tree = form.save(commit=False)
                tree.owner = locked_user
                tree.stage_updated_at = timezone.now()
                tree.save()
                TreeLog.objects.create(
                    tree=tree,
                    from_stage="",
                    to_stage=tree.stage,
                    note=note,
                )
            messages.success(request, f"已在谷林种下「{tree.name}」！发帖时可以关联它来记录成长年轮。")
            return redirect("tree_detail", pk=tree.pk)
    else:
        form = ProjectTreePlantForm(user=request.user)

    return render(
        request,
        "core/tree_form.html",
        {
            "feed": "forest",
            "form": form,
            "is_edit": False,
            "tree_species_list": TREE_SPECIES,
            "public_tree_species": PUBLIC_TREE_SPECIES,
            "mystic_tree_species": MYSTIC_TREE_SPECIES,
            "min_archive_days": getattr(settings, "TREE_MIN_ARCHIVE_DAYS", 7),
            "active_trees_count": active_count,
            "max_active_trees": max_active_trees,
        },
    )


def tree_detail(request, pk: int):
    """项目树详情与成长年轮 (/forest/<pk>/)。"""
    tree = get_object_or_404(ProjectTree.objects.select_related("owner"), pk=pk)
    is_owner = request.user.is_authenticated and request.user.pk == tree.owner_id

    logs = list(tree.logs.order_by("-created_at"))
    linked_posts = list(
        _base_post_queryset().filter(tree=tree).order_by("-created_at")
    )
    _attach_user_reactions(linked_posts, request.user)

    timeline = []
    for log in logs:
        timeline.append(
            {
                "kind": "log",
                "created_at": log.created_at,
                "log": log,
            }
        )
    for post in linked_posts:
        timeline.append(
            {
                "kind": "post",
                "created_at": post.created_at,
                "post": post,
            }
        )
    timeline.sort(key=lambda item: item["created_at"], reverse=True)

    stage_form = ProjectTreeStageForm(initial={"stage": tree.stage}) if (is_owner and tree.is_active) else None
    archive_form = ProjectTreeArchiveForm(tree=tree) if (is_owner and tree.is_active) else None

    water_daily_used, water_daily_limit = _attach_tree_water_state([tree], request.user)
    recent_water_rows = (
        TreeWater.objects.filter(tree=tree)
        .select_related("user")
        .order_by("-created_at")[:40]
    )
    recent_waterers = []
    seen_uids = set()
    for row in recent_water_rows:
        if row.user_id not in seen_uids:
            seen_uids.add(row.user_id)
            recent_waterers.append(row.user)
            if len(recent_waterers) >= 8:
                break
    unique_waterers_count = (
        TreeWater.objects.filter(tree=tree).values("user_id").distinct().count()
    )

    tree_notes = list(
        tree.notes.filter(is_folded=False).select_related("author").order_by("created_at")
    )
    note_form = TreeNoteForm()

    return render(
        request,
        "core/tree_detail.html",
        {
            "feed": "forest",
            "tree": tree,
            "is_owner": is_owner,
            "can_view_url": tree.can_view_url(request.user),
            "timeline": timeline,
            "linked_posts_count": len(linked_posts),
            "stage_form": stage_form,
            "archive_form": archive_form,
            "stages_meta": TREE_STAGES,
            "water_daily_used": water_daily_used,
            "water_daily_limit": water_daily_limit,
            "recent_waterers": recent_waterers,
            "unique_waterers_count": unique_waterers_count,
            "tree_notes": tree_notes,
            "note_form": note_form,
        },
    )


@login_required
def tree_edit(request, pk: int):
    """编辑活树的基本信息 (/forest/<pk>/edit/)。"""
    tree = get_object_or_404(ProjectTree.objects.select_related("owner"), pk=pk)
    if tree.owner_id != request.user.id and not request.user.is_staff:
        return HttpResponseForbidden("仅树主或管理员可编辑这棵树。")
    if tree.is_archived and not request.user.is_staff:
        messages.error(request, "已归档的枯木不可再修改。")
        return redirect("tree_detail", pk=tree.pk)

    was_mystic = tree.is_mystic
    prev_species_label = tree.get_species_display()

    if request.method == "POST":
        form = ProjectTreeEditForm(request.POST, instance=tree, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                updated = form.save()
                unveiled = was_mystic and not is_mystic_species(updated.species)
                if unveiled:
                    now = timezone.now()
                    ProjectTree.objects.filter(pk=updated.pk).update(stage_updated_at=now)
                    TreeLog.objects.create(
                        tree=updated,
                        from_stage=updated.stage,
                        to_stage=updated.stage,
                        note=f"揭幕公开：从神秘树（{prev_species_label}）转为「{updated.get_species_display()}」",
                    )
            if was_mystic and not is_mystic_species(updated.species):
                messages.success(
                    request,
                    f"「{updated.name}」已从神秘树揭幕为「{updated.get_species_display()}」，并记入成长年轮！",
                )
            else:
                messages.success(request, "益智游戏树信息已更新。")
            return redirect("tree_detail", pk=tree.pk)
    else:
        form = ProjectTreeEditForm(instance=tree, user=request.user)

    return render(
        request,
        "core/tree_form.html",
        {
            "feed": "forest",
            "form": form,
            "is_edit": True,
            "tree": tree,
            "tree_species_list": TREE_SPECIES,
            "public_tree_species": PUBLIC_TREE_SPECIES,
            "mystic_tree_species": MYSTIC_TREE_SPECIES,
            "min_archive_days": tree.min_archive_days,
        },
    )


@login_required
@require_POST
def tree_update_stage(request, pk: int):
    """更新活树生命阶段或记一笔生长笔记 (/forest/<pk>/stage/)。"""
    tree = get_object_or_404(ProjectTree, pk=pk)
    if tree.owner_id != request.user.id:
        return HttpResponseForbidden("仅树主可以更新生命阶段。")
    if tree.is_archived:
        messages.error(request, "已归档的枯木不能再更新阶段。")
        return redirect("tree_detail", pk=tree.pk)

    form = ProjectTreeStageForm(request.POST)
    if not form.is_valid():
        messages.error(request, "请检查你选择的阶段或生长笔记。")
        return redirect("tree_detail", pk=tree.pk)

    new_stage = form.cleaned_data["stage"]
    note = form.cleaned_data["note"]
    if new_stage == tree.stage and not note:
        messages.info(request, "阶段没有变化，如需记录进展请填写一句生长笔记。")
        return redirect("tree_detail", pk=tree.pk)

    prev_stage = tree.stage
    now = timezone.now()
    with transaction.atomic():
        tree.stage = new_stage
        tree.stage_updated_at = now
        tree.save(update_fields=["stage", "stage_updated_at"])
        TreeLog.objects.create(
            tree=tree,
            from_stage=prev_stage,
            to_stage=new_stage,
            note=note,
        )

    if new_stage != prev_stage:
        messages.success(request, f"「{tree.name}」已进入「{tree.get_stage_display()}」阶段。")
    else:
        messages.success(request, f"已为「{tree.name}」记下一圈新的成长年轮。")
    return redirect("tree_detail", pk=tree.pk)


@login_required
@require_POST
def tree_archive(request, pk: int):
    """将活树归档为「枯木 · 归档」(/forest/<pk>/archive/)，归档日期需大于等于播种日期 7 天。"""
    tree = get_object_or_404(ProjectTree, pk=pk)
    if tree.owner_id != request.user.id:
        return HttpResponseForbidden("仅树主可以归档这棵树。")
    if tree.is_archived:
        messages.info(request, "这棵树已经是「枯木 · 归档」状态。")
        return redirect("tree_detail", pk=tree.pk)

    if not tree.can_archive:
        messages.error(
            request,
            f"距离播种 · 启动日期（{tree.started_on:%Y-%m-%d}）未满 {tree.min_archive_days} 天，"
            f"最早 {tree.archive_unlock_date:%Y-%m-%d} 才可归档（还剩 {tree.archive_remaining_text}）。",
        )
        return redirect("tree_detail", pk=tree.pk)

    form = ProjectTreeArchiveForm(request.POST, tree=tree)
    if not form.is_valid():
        for err_list in form.errors.values():
            for err in err_list:
                messages.error(request, err)
        return redirect("tree_detail", pk=tree.pk)

    archived_on = form.cleaned_data["archived_on"]
    epitaph = form.cleaned_data["epitaph"]
    prev_stage = tree.stage
    now = timezone.now()
    with transaction.atomic():
        tree.stage = ProjectTree.STAGE_WITHERED
        tree.archived_on = archived_on
        tree.epitaph = epitaph
        tree.archived_at = now
        tree.stage_updated_at = now
        tree.save(
            update_fields=["stage", "archived_on", "epitaph", "archived_at", "stage_updated_at"]
        )
        TreeLog.objects.create(
            tree=tree,
            from_stage=prev_stage,
            to_stage=ProjectTree.STAGE_WITHERED,
            note=epitaph[:140],
        )

    messages.success(
        request,
        f"「{tree.name}」已于 {archived_on:%Y-%m-%d} 归档为枯木，永久留在谷林。你现在可以种下一棵新树了。",
    )
    return redirect("tree_detail", pk=tree.pk)


@login_required
@require_POST
def tree_water(request, pk: int):
    """给活树浇水 (/forest/<pk>/water/)：每人每天每树 1 次，且每天最多给 10 棵树浇水。"""
    tree = get_object_or_404(ProjectTree, pk=pk)
    status, daily_used = TreeWater.water(request.user, tree)
    daily_limit = max(1, int(getattr(settings, "TREE_WATER_DAILY_LIMIT", 10)))

    if status == "self":
        return HttpResponseForbidden("不能给自己的项目树浇水。")
    if status == "archived":
        return HttpResponseForbidden("已归档的枯木不能再浇水。")
    if status == "silent":
        return HttpResponseForbidden("新客静默期内暂不能浇水。")

    if status == "ok":
        tree.owner.try_unlock_invites()
        request.user.try_unlock_invites()

    tree.watered_today = status in ("ok", "already")
    mode = request.POST.get("mode", "detail").strip()
    water_notice = ""
    if status == "limit":
        water_notice = f"今日已给 {daily_limit} 棵树浇过水，明天再来谷林逛逛吧。"

    if request.htmx:
        return render(
            request,
            "partials/tree_water_btn.html",
            {
                "tree": tree,
                "mode": mode,
                "water_daily_used": daily_used,
                "water_daily_limit": daily_limit,
                "water_notice": water_notice,
            },
        )

    if status == "ok":
        messages.success(
            request,
            f"已为「{tree.name}」浇了一瓢水（今日已浇 {daily_used} / {daily_limit} 棵）。",
        )
    elif status == "already":
        messages.info(request, f"你今天已经给「{tree.name}」浇过水啦，明天可以再来。")
    elif status == "limit":
        messages.warning(request, water_notice)
    return redirect("tree_detail", pk=tree.pk)


@login_required
@require_POST
def tree_note_create(request, pk: int):
    """在项目树下发布单层反馈留言 (/forest/<pk>/note/)。"""
    tree = get_object_or_404(ProjectTree, pk=pk)
    if request.user.is_in_silent_period:
        messages.error(
            request,
            f"你目前还在新成员静默期内（剩余约 {request.user.silent_remaining_text}），请先去「谷口 · 沙盒」热身发言。",
        )
        return redirect("sandbox")

    rate_err = _tree_note_rate_limit_error(request.user)
    if rate_err:
        messages.error(request, rate_err)
        return redirect(f"{tree.get_absolute_url()}#notes")

    form = TreeNoteForm(request.POST)
    if not form.is_valid():
        for err_list in form.errors.values():
            for err in err_list:
                messages.error(request, err)
        return redirect(f"{tree.get_absolute_url()}#notes")

    note = form.save(commit=False)
    note.tree = tree
    note.author = request.user
    note.save()
    messages.success(request, "已在树下留下一条反馈。")
    return redirect(f"{tree.get_absolute_url()}#note-{note.pk}")


@login_required
@require_POST
def tree_note_adopt(request, pk: int):
    """树主将一条非本人的试玩反馈采纳为「有效反馈」（计入谷民成长路线）。"""
    note = get_object_or_404(TreeNote.objects.select_related("tree", "author"), pk=pk)
    if note.tree.owner_id != request.user.id:
        return HttpResponseForbidden("仅该作品树的作者可以采纳试玩反馈。")
    if note.author_id == request.user.id:
        return HttpResponseForbidden("不能采纳自己发布的留言。")
    if note.is_folded:
        return HttpResponseForbidden("已折叠的留言不能采纳。")

    now = timezone.now()
    if note.is_adopted:
        note.is_adopted = False
        note.adopted_at = None
        note.save(update_fields=["is_adopted", "adopted_at"])
    else:
        note.is_adopted = True
        note.adopted_at = now
        note.save(update_fields=["is_adopted", "adopted_at"])
        note.author.try_unlock_invites()

    if request.htmx:
        return render(
            request,
            "partials/tree_note_adopt_btn.html",
            {"note": note, "is_owner": True},
        )
    return redirect(f"{note.tree.get_absolute_url()}#note-{note.pk}")


@login_required
@require_POST
def tree_note_delete(request, pk: int):
    """删除树下留言（仅留言作者或站长可操作）。"""
    note = get_object_or_404(TreeNote, pk=pk)
    if note.author_id != request.user.id and not request.user.is_staff:
        return HttpResponseForbidden("仅留言作者或管理员可删除此条留言。")
    tree_pk = note.tree_id
    note.delete()
    messages.info(request, "已删除该条树下留言。")
    return redirect(f"/forest/{tree_pk}/#notes")


def _compute_game_version(game_index: Path) -> str:
    try:
        return hashlib.sha256(game_index.read_bytes()).hexdigest()[:8]
    except OSError:
        return "1"


def _find_hosted_game_index(slug: str) -> Path | None:
    games_root = (Path(settings.BASE_DIR) / "static" / "games").resolve()
    game_index = (games_root / slug / "index.html").resolve()
    try:
        is_safe = game_index.is_relative_to(games_root)
    except ValueError:
        is_safe = False
    if not is_safe or not game_index.is_file():
        return None
    return game_index


@ensure_csrf_cookie
@require_GET
def play_game(request, slug: str):
    """站内直玩游乐场 (/play/<slug>/)：左主栏直玩 + 右侧常驻 Sidebar + 下方试玩反馈与解法讨论。"""
    game_index = _find_hosted_game_index(slug)
    if not game_index:
        raise Http404("未找到对应的站内益智小游戏")

    tree = (
        ProjectTree.objects.select_related("owner")
        .filter(play_slug=slug, url_locked=False)
        .first()
    )
    if tree and tree.is_mystic:
        tree = None

    hint_post = None
    tree_notes = []
    note_form = TreeNoteForm()
    is_owner = False
    water_daily_used = 0
    water_daily_limit = max(1, int(getattr(settings, "TREE_WATER_DAILY_LIMIT", 10)))

    if tree:
        is_owner = request.user.is_authenticated and request.user.pk == tree.owner_id
        water_daily_used, water_daily_limit = _attach_tree_water_state([tree], request.user)
        tree_notes = list(
            tree.notes.filter(is_folded=False).select_related("author").order_by("-created_at")[:50]
        )
        hint_post = (
            _base_post_queryset()
            .filter(tree=tree, kind=Post.KIND_HINT)
            .order_by("-created_at")
            .first()
        )

    start_fullscreen = request.GET.get("fullscreen", "").strip().lower() in {"1", "true", "yes"}
    supports_shell_sound = slug in {"trap-pony", "cat-territory"}
    staff_preview_tomorrow_key = ""
    if request.user.is_authenticated and request.user.is_staff and slug in {"trap-pony", "cat-territory"}:
        tomorrow_bj = (timezone.now() + timedelta(hours=8)).date() + timedelta(days=1)
        staff_preview_tomorrow_key = tomorrow_bj.strftime("%Y-%m-%d")

    return render(
        request,
        "core/play_game.html",
        {
            "feed": "forest",
            "slug": slug,
            "game_iframe_src": f"{settings.STATIC_URL}games/{slug}/index.html?v={_compute_game_version(game_index)}",
            "tree": tree,
            "is_owner": is_owner,
            "tree_notes": tree_notes,
            "note_form": note_form,
            "water_daily_used": water_daily_used,
            "water_daily_limit": water_daily_limit,
            "hint_post": hint_post,
            "start_fullscreen": start_fullscreen,
            "supports_shell_sound": supports_shell_sound,
            "staff_preview_tomorrow_key": staff_preview_tomorrow_key,
        },
    )


def _beijing_day_keys() -> tuple[str, str]:
    now_bj = timezone.now() + timedelta(hours=8)
    today = now_bj.date()
    return today.strftime("%Y-%m-%d"), (today - timedelta(days=1)).strftime("%Y-%m-%d")


def _clean_guest_token(raw: str) -> str:
    token = (raw or "").strip()
    if not token or len(token) > 40:
        return ""
    if not all(ch.isalnum() or ch in "-_" for ch in token):
        return ""
    return token


LOWER_IS_BETTER_GAME_SLUGS = {"cat-territory"}


def _game_rank_order(slug: str) -> tuple[str, ...]:
    if slug in LOWER_IS_BETTER_GAME_SLUGS:
        return ("score", "used_undo", "steps", "updated_at", "id")
    return ("-score", "steps", "used_undo", "updated_at", "id")


def _is_better_game_run(slug: str, score: int, steps: int, used_undo: bool, other: GameDailyScore) -> bool:
    if slug in LOWER_IS_BETTER_GAME_SLUGS:
        if score != other.score:
            return score < other.score
        if used_undo != other.used_undo:
            return (not used_undo) and other.used_undo
        return steps < other.steps
    return GameDailyScore.is_better_run(score, steps, used_undo, other)


def _normalize_game_moves(slug: str, raw_moves, expected_steps: int) -> str:
    """Validate and serialize move list into compact JSON [[r,c], ...] for next-day replay."""
    if not isinstance(raw_moves, list):
        return ""
    if slug == "trap-pony":
        if len(raw_moves) != expected_steps or not (1 <= len(raw_moves) <= 12):
            return ""
        cleaned = []
        seen = set()
        for idx, item in enumerate(raw_moves):
            if isinstance(item, dict):
                r, c = item.get("r"), item.get("c")
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                r, c = item[0], item[1]
            else:
                return ""
            if not isinstance(r, int) or not isinstance(c, int) or isinstance(r, bool) or isinstance(c, bool):
                return ""
            if not (0 <= r < 9 and 0 <= c < 9):
                return ""
            # Pony starts at (4, 4) so only the very first move is forbidden on center;
            # on turn 2+ the pony has moved off (4, 4) and players may legally fence it.
            if idx == 0 and r == 4 and c == 4:
                return ""
            if (r, c) in seen:
                return ""
            seen.add((r, c))
            cleaned.append([r, c])
        return json.dumps(cleaned, separators=(",", ":"))
    if slug == "cat-territory":
        if len(raw_moves) != 7:
            return ""
        cleaned = []
        seen = set()
        for item in raw_moves:
            if isinstance(item, dict):
                r, c = item.get("r"), item.get("c")
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                r, c = item[0], item[1]
            else:
                return ""
            if not isinstance(r, int) or not isinstance(c, int) or isinstance(r, bool) or isinstance(c, bool):
                return ""
            if not (0 <= r < 7 and 0 <= c < 7):
                return ""
            if (r, c) in seen:
                return ""
            seen.add((r, c))
            cleaned.append([r, c])
        return json.dumps(cleaned, separators=(",", ":"))
    return ""


def _parse_moves_json(moves_json: str) -> list:
    if not moves_json:
        return []
    try:
        parsed = json.loads(moves_json)
    except ValueError:
        return []
    if not isinstance(parsed, list):
        return []
    return parsed


def _claim_guest_daily_score(slug: str, day_key: str, user: User, guest_token: str) -> None:
    if not user.is_authenticated or not guest_token:
        return
    with transaction.atomic():
        guest_row = (
            GameDailyScore.objects.select_for_update()
            .filter(slug=slug, day_key=day_key, user__isnull=True, guest_token=guest_token)
            .first()
        )
        if not guest_row:
            return
        user_row = (
            GameDailyScore.objects.select_for_update()
            .filter(slug=slug, day_key=day_key, user=user)
            .first()
        )
        if not user_row:
            guest_row.user = user
            guest_row.guest_token = ""
            guest_row.save(update_fields=["user", "guest_token", "updated_at"])
        else:
            if _is_better_game_run(slug, guest_row.score, guest_row.steps, guest_row.used_undo, user_row):
                user_row.score = guest_row.score
                user_row.steps = guest_row.steps
                user_row.used_undo = guest_row.used_undo
                if guest_row.moves_json:
                    user_row.moves_json = guest_row.moves_json
                user_row.save(update_fields=["score", "steps", "used_undo", "moves_json", "updated_at"])
            elif not user_row.moves_json and guest_row.moves_json and (
                guest_row.score,
                guest_row.steps,
                guest_row.used_undo,
            ) == (user_row.score, user_row.steps, user_row.used_undo):
                user_row.moves_json = guest_row.moves_json
                user_row.save(update_fields=["moves_json", "updated_at"])
            guest_row.delete()


def _build_daily_stats_payload(
    request,
    slug: str,
    day_key: str,
    guest_token: str = "",
    run_score: int | None = None,
    run_steps: int | None = None,
    run_used_undo: bool = False,
) -> dict:
    all_rows = list(
        GameDailyScore.objects.filter(slug=slug, day_key=day_key)
        .select_related("user")
        .order_by(*_game_rank_order(slug))
    )
    total_players = len(all_rows)

    my_row = None
    my_rank = None
    for idx, row in enumerate(all_rows, start=1):
        if request.user.is_authenticated and row.user_id == request.user.id:
            my_row = row
            my_rank = idx
            break
        if not request.user.is_authenticated and guest_token and row.user_id is None and row.guest_token == guest_token:
            my_row = row
            my_rank = idx
            break

    def _calc_percentile(sc: int, st: int, undo: bool, exclude_pk: int | None) -> int:
        others = [r for r in all_rows if r.pk != exclude_pk]
        if not others:
            return 100
        beaten = sum(1 for r in others if _is_better_game_run(slug, sc, st, undo, r))
        return int(round(beaten * 100 / len(others)))

    my_best = None
    if my_row is not None and my_rank is not None:
        my_best = {
            "score": my_row.score,
            "steps": my_row.steps,
            "used_undo": my_row.used_undo,
            "rank": my_rank,
            "percentile": _calc_percentile(my_row.score, my_row.steps, my_row.used_undo, my_row.pk),
        }

    run_percentile = None
    if run_score is not None and run_steps is not None:
        run_percentile = _calc_percentile(
            run_score,
            run_steps,
            run_used_undo,
            my_row.pk if my_row is not None else None,
        )

    def _serialize_rank_row(rank_num: int, row: GameDailyScore, is_divider: bool = False) -> dict:
        return {
            "rank": rank_num,
            "name": row.user.username if row.user_id else "匿名旅人",
            "profile_url": f"/u/{row.user.username}/" if row.user_id else "",
            "is_guest": row.user_id is None,
            "score": row.score,
            "steps": row.steps,
            "used_undo": row.used_undo,
            "is_me": bool(my_row is not None and row.pk == my_row.pk),
            "is_divider": is_divider,
        }

    leaderboard = [
        _serialize_rank_row(idx, row, is_divider=False)
        for idx, row in enumerate(all_rows[:10], start=1)
    ]
    if my_row is not None and my_rank is not None and my_rank > 10:
        leaderboard.append(_serialize_rank_row(my_rank, my_row, is_divider=True))

    _, yesterday_key = _beijing_day_keys()
    yesterday_replay_available = GameDailyScore.objects.filter(
        slug=slug,
        day_key=yesterday_key,
    ).exclude(moves_json="").exists()

    optimal_score = get_game_optimal_score(slug, day_key)
    score_histogram = []
    if slug == "trap-pony" and all_rows:
        counts = Counter(r.score for r in all_rows)
        score_histogram = [
            {"score": sc, "count": counts[sc]}
            for sc in sorted(counts.keys())
        ]

    next_target = urllib.parse.quote(f"/play/{slug}/?fullscreen=1", safe="")
    legend_pass_url = ""
    if (
        not request.user.is_authenticated
        and slug == "trap-pony"
        and my_row is not None
        and my_row.user_id is None
        and my_row.guest_token
        and optimal_score is not None
        and my_row.score >= optimal_score
    ):
        legend_tok = _make_legend_pass_token(my_row)
        legend_pass_url = (
            f"/register/?legend={urllib.parse.quote(legend_tok, safe='')}&next={next_target}"
        )

    return {
        "day_key": day_key,
        "total_players": total_players,
        "top_score": all_rows[0].score if all_rows else 0,
        "top_holder": (all_rows[0].user.username if all_rows[0].user_id else "匿名旅人") if all_rows else "",
        "optimal_score": optimal_score,
        "score_histogram": score_histogram,
        "is_authenticated": request.user.is_authenticated,
        "username": request.user.username if request.user.is_authenticated else "",
        "register_url": f"/register/?next={next_target}",
        "legend_pass_url": legend_pass_url,
        "knock_url": "/knock/",
        "login_url": f"/login/?next={next_target}",
        "my_best": my_best,
        "run_percentile": run_percentile,
        "leaderboard": leaderboard,
        "yesterday_key": yesterday_key,
        "yesterday_replay_available": yesterday_replay_available,
    }


@ensure_csrf_cookie
@require_GET
def game_daily_stats(request, slug: str):
    if not _find_hosted_game_index(slug):
        raise Http404("游戏不存在")
    today_key, yesterday_key = _beijing_day_keys()
    raw_day = (request.GET.get("day") or "").strip()
    day_key = raw_day if raw_day in (today_key, yesterday_key) else today_key
    guest_token = _clean_guest_token(request.GET.get("guest_token", ""))

    if request.user.is_authenticated and guest_token:
        _claim_guest_daily_score(slug, day_key, request.user, guest_token)

    payload = _build_daily_stats_payload(request, slug, day_key, guest_token=guest_token)
    return JsonResponse(payload)


@require_POST
def game_daily_score_submit(request, slug: str):
    if not _find_hosted_game_index(slug):
        raise Http404("游戏不存在")

    try:
        data = json.loads((request.body or b"{}").decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "无效的请求体"}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"error": "无效的数据格式"}, status=400)

    today_key, yesterday_key = _beijing_day_keys()
    day_key = str(data.get("day_key") or today_key).strip()
    if day_key not in (today_key, yesterday_key):
        return JsonResponse({"error": "挑战日期已过期"}, status=400)

    try:
        score = int(data.get("score"))
        steps = int(data.get("steps", 0))
    except (TypeError, ValueError):
        return JsonResponse({"error": "成绩参数无效"}, status=400)
    used_undo = bool(data.get("used_undo", False))

    if slug == "trap-pony":
        if not (1 <= score <= 69 and 1 <= steps <= 12 and score + steps <= 81):
            return JsonResponse({"error": "成绩超出合理范围"}, status=400)
    elif slug == "cat-territory":
        if not (1 <= score <= 3600 and 0 <= steps <= 500):
            return JsonResponse({"error": "成绩超出合理范围"}, status=400)
    else:
        if not (1 <= score <= 10000 and 0 <= steps <= 10000):
            return JsonResponse({"error": "成绩超出合理范围"}, status=400)

    moves_json = _normalize_game_moves(slug, data.get("moves"), steps)

    guest_token = _clean_guest_token(str(data.get("guest_token") or ""))
    if not request.user.is_authenticated and not guest_token:
        return JsonResponse({"error": "缺少访客标识"}, status=400)

    if request.user.is_authenticated and guest_token:
        _claim_guest_daily_score(slug, day_key, request.user, guest_token)

    with transaction.atomic():
        if request.user.is_authenticated:
            existing = (
                GameDailyScore.objects.select_for_update()
                .filter(slug=slug, day_key=day_key, user=request.user)
                .first()
            )
            if existing is None:
                GameDailyScore.objects.create(
                    slug=slug,
                    day_key=day_key,
                    user=request.user,
                    score=score,
                    steps=steps,
                    used_undo=used_undo,
                    moves_json=moves_json,
                )
            elif _is_better_game_run(slug, score, steps, used_undo, existing):
                existing.score = score
                existing.steps = steps
                existing.used_undo = used_undo
                existing.moves_json = moves_json
                existing.save(update_fields=["score", "steps", "used_undo", "moves_json", "updated_at"])
            elif not existing.moves_json and moves_json and (score, steps, used_undo) == (
                existing.score,
                existing.steps,
                existing.used_undo,
            ):
                existing.moves_json = moves_json
                existing.save(update_fields=["moves_json", "updated_at"])
        else:
            existing = (
                GameDailyScore.objects.select_for_update()
                .filter(slug=slug, day_key=day_key, user__isnull=True, guest_token=guest_token)
                .first()
            )
            if existing is None:
                GameDailyScore.objects.create(
                    slug=slug,
                    day_key=day_key,
                    guest_token=guest_token,
                    score=score,
                    steps=steps,
                    used_undo=used_undo,
                    moves_json=moves_json,
                )
            elif _is_better_game_run(slug, score, steps, used_undo, existing):
                existing.score = score
                existing.steps = steps
                existing.used_undo = used_undo
                existing.moves_json = moves_json
                existing.save(update_fields=["score", "steps", "used_undo", "moves_json", "updated_at"])
            elif not existing.moves_json and moves_json and (score, steps, used_undo) == (
                existing.score,
                existing.steps,
                existing.used_undo,
            ):
                existing.moves_json = moves_json
                existing.save(update_fields=["moves_json", "updated_at"])

    payload = _build_daily_stats_payload(
        request,
        slug,
        day_key,
        guest_token=guest_token,
        run_score=score,
        run_steps=steps,
        run_used_undo=used_undo,
    )
    return JsonResponse(payload)


@require_GET
def game_yesterday_champion(request, slug: str):
    """Unlock yesterday's #1 champion replay strictly after midnight (never exposes today's moves)."""
    if not _find_hosted_game_index(slug):
        raise Http404("游戏不存在")

    _, yesterday_key = _beijing_day_keys()
    qs = GameDailyScore.objects.filter(slug=slug, day_key=yesterday_key).select_related("user")
    total_players = qs.count()
    champ = (
        qs.exclude(moves_json="")
        .order_by(*_game_rank_order(slug))
        .first()
    )
    if champ is None:
        return JsonResponse(
            {
                "day_key": yesterday_key,
                "has_replay": False,
                "total_players": total_players,
                "champion": None,
            }
        )

    moves = _parse_moves_json(champ.moves_json)
    if not moves:
        return JsonResponse(
            {
                "day_key": yesterday_key,
                "has_replay": False,
                "total_players": total_players,
                "champion": None,
            }
        )

    return JsonResponse(
        {
            "day_key": yesterday_key,
            "has_replay": True,
            "total_players": total_players,
            "champion": {
                "name": champ.user.username if champ.user_id else "匿名旅人",
                "profile_url": f"/u/{champ.user.username}/" if champ.user_id else "",
                "is_guest": champ.user_id is None,
                "score": champ.score,
                "steps": champ.steps,
                "used_undo": champ.used_undo,
                "moves": moves,
            },
        }
    )


@require_GET
def emote_svg(request, emote_id: str):
    """Serve crisp 16x16 pixel community emote SVGs with immutable versioned caching."""
    if not is_valid_emote(emote_id):
        raise Http404("未知表情")
    svg = render_emote_svg(emote_id)
    response = HttpResponse(svg, content_type="image/svg+xml; charset=utf-8")
    response["X-Content-Type-Options"] = "nosniff"
    if request.GET.get("v") == EMOTE_VERSION:
        response["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response["Cache-Control"] = "public, max-age=3600"
    return response


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")
