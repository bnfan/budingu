from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Prefetch, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .forms import (
    CommentForm,
    InviteRegisterForm,
    KnockRequestForm,
    PostForm,
    ProfileEditForm,
)
from .models import Comment, InviteCode, PIXEL_ICON_CHOICES, Post, Reaction, User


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


def _base_post_queryset():
    return (
        Post.objects.filter(is_draft=False)
        .select_related("author")
        .annotate(visible_comment_count=Count("comments", filter=Q(comments__is_folded=False)))
    )


def home(request):
    """Promoted homepage feed ranked by gravity formula."""
    post_type = request.GET.get("type", "").strip()
    q = request.GET.get("q", "").strip()
    qs = _base_post_queryset().filter(is_promoted=True)
    if post_type in dict(Post.POST_TYPE_CHOICES):
        qs = qs.filter(post_type=post_type)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(body_md__icontains=q))

    # Pull recent candidate pool and sort by exact gravity score in Python (SQLite-portable & fast).
    candidates = list(qs.order_by("-created_at")[:300])
    now = timezone.now()
    candidates.sort(key=lambda p: p.gravity_score(now), reverse=True)

    paginator = Paginator(candidates, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    _attach_user_reactions(page_obj.object_list, request.user)

    return render(
        request,
        "core/index.html",
        {
            "feed": "home",
            "active_type": post_type,
            "post_types": Post.POST_TYPE_CHOICES,
            "page_obj": page_obj,
        },
    )


def latest(request):
    """Unfiltered chronological latest feed (all published posts)."""
    post_type = request.GET.get("type", "").strip()
    q = request.GET.get("q", "").strip()
    qs = _base_post_queryset().order_by("-created_at")
    if post_type in dict(Post.POST_TYPE_CHOICES):
        qs = qs.filter(post_type=post_type)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(body_md__icontains=q))

    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    _attach_user_reactions(page_obj.object_list, request.user)

    return render(
        request,
        "core/index.html",
        {
            "feed": "latest",
            "active_type": post_type,
            "post_types": Post.POST_TYPE_CHOICES,
            "page_obj": page_obj,
        },
    )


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
            "active_type": "",
            "post_types": Post.POST_TYPE_CHOICES,
            "page_obj": page_obj,
        },
    )


def post_detail(request, pk: int):
    qs = Post.objects.select_related("author")
    if not request.user.is_staff:
        qs = qs.filter(is_draft=False)
    post = get_object_or_404(qs, pk=pk)

    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect("login")
        form = CommentForm(request.POST)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.post = post
            comment.author = request.user
            comment.save()
            return redirect(f"{request.path}#c-{comment.pk}")
    else:
        form = CommentForm()

    replies_qs = Comment.objects.select_related("author", "reply_to_user").order_by("created_at")
    top_comments = (
        Comment.objects.filter(post=post, parent__isnull=True)
        .select_related("author")
        .prefetch_related(Prefetch("replies", queryset=replies_qs))
        .order_by("created_at")
    )

    _attach_user_reactions([post], request.user)
    return render(
        request,
        "core/post_detail.html",
        {
            "post": post,
            "top_comments": top_comments,
            "comment_form": form,
        },
    )


@login_required
def post_create(request):
    if request.method == "POST":
        form = PostForm(request.POST)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.is_promoted = False  # Dual-stream: lands in Latest first
            post.is_draft = False
            post.save()
            messages.success(request, "已发布到「最新」流。")
            return redirect("post_detail", pk=post.pk)
    else:
        form = PostForm()
    return render(request, "core/post_form.html", {"form": form})


# ---------------------------------------------------------------------------
# HTMX Interaction #1: Thank / Bookmark buttons
# ---------------------------------------------------------------------------
@login_required
@require_POST
def toggle_reaction(request, pk: int, kind: str):
    if kind not in (Reaction.KIND_THANK, Reaction.KIND_BOOKMARK):
        return HttpResponseForbidden("Invalid reaction kind")
    post = get_object_or_404(Post, pk=pk, is_draft=False)
    Reaction.toggle(request.user, post, kind)
    _attach_user_reactions([post], request.user)

    if request.htmx:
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


# ---------------------------------------------------------------------------
# HTMX Interaction #3: OP marks a comment as "帮了大忙" on Ask posts
# ---------------------------------------------------------------------------
@login_required
@require_POST
def toggle_helpful(request, pk: int):
    comment = get_object_or_404(Comment.objects.select_related("post", "author"), pk=pk)
    post = comment.post
    if post.post_type != Post.TYPE_ASK or post.author_id != request.user.id:
        return HttpResponseForbidden("仅 Ask 帖子的楼主可以点亮「帮了大忙」。")

    comment.is_helpful = not comment.is_helpful
    comment.save(update_fields=["is_helpful"])

    if request.htmx:
        return render(
            request,
            "partials/helpful_badge.html",
            {"comment": comment, "post": post},
        )
    return redirect(f"/p/{post.pk}/#c-{comment.pk}")


# ---------------------------------------------------------------------------
# HTMX Interaction #4: Staff invisible quick actions
# ---------------------------------------------------------------------------
@login_required
@require_POST
def staff_toggle_promote(request, pk: int):
    if not request.user.is_staff:
        return HttpResponseForbidden("仅站长可执行此操作。")
    post = get_object_or_404(Post, pk=pk)
    post.is_promoted = not post.is_promoted
    post.save(update_fields=["is_promoted"])

    if request.htmx:
        return render(request, "partials/staff_post_toggle.html", {"post": post})
    return redirect(request.META.get("HTTP_REFERER") or "home")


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
    submitted = False
    if request.method == "POST":
        form = KnockRequestForm(request.POST)
        if form.is_valid():
            form.save()
            submitted = True
            form = KnockRequestForm()
    else:
        form = KnockRequestForm()
    return render(request, "core/knock.html", {"form": form, "submitted": submitted})


def register(request):
    if request.user.is_authenticated:
        return redirect("home")

    initial = {}
    if request.GET.get("code"):
        initial["invite_code"] = request.GET.get("code", "").strip().upper()

    if request.method == "POST":
        form = InviteRegisterForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                invite = InviteCode.objects.select_for_update().get(pk=form._invite_obj.pk)
                if not invite.is_valid:
                    form.add_error("invite_code", "该邀请码已被使用或已过期。")
                else:
                    user = form.save(commit=False)
                    user.invited_by = invite.created_by
                    user.save()
                    invite.used_by = user
                    invite.used_at = timezone.now()
                    invite.save(update_fields=["used_by", "used_at"])
                    login(request, user)
                    messages.success(request, f"欢迎入谷，{user.username}！")
                    return redirect("home")
    else:
        form = InviteRegisterForm(initial=initial)

    return render(
        request,
        "core/register.html",
        {"form": form, "pixel_icons": PIXEL_ICON_CHOICES},
    )


# ---------------------------------------------------------------------------
# Profile, Public Invite Tree, & Member Invite Quota
# ---------------------------------------------------------------------------
def profile(request, username: str):
    member = get_object_or_404(User.objects.select_related("invited_by"), username=username)
    chain = member.invite_chain()
    invitees = member.invitees.order_by("-date_joined")[:50]
    recent_posts = (
        Post.objects.filter(author=member, is_draft=False)
        .order_by("-created_at")[:20]
    )
    helpful_count = Comment.objects.filter(author=member, is_helpful=True, is_folded=False).count()
    return render(
        request,
        "core/profile.html",
        {
            "member": member,
            "invite_chain": chain,
            "invitees": invitees,
            "recent_posts": recent_posts,
            "helpful_count": helpful_count,
        },
    )


@login_required
def profile_edit(request):
    if request.method == "POST":
        form = ProfileEditForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "个人资料已更新。")
            return redirect("profile", username=request.user.username)
    else:
        form = ProfileEditForm(instance=request.user)
    return render(
        request,
        "core/profile_edit.html",
        {"form": form, "pixel_icons": PIXEL_ICON_CHOICES},
    )


@login_required
def invites(request):
    if request.method == "POST":
        note = request.POST.get("note", "").strip()[:120]
        with transaction.atomic():
            updated = User.objects.filter(pk=request.user.pk, invite_quota__gt=0).update(
                invite_quota=F("invite_quota") - 1
            )
            if updated:
                invite = InviteCode.objects.create(created_by=request.user, note=note)
                messages.success(request, f"已生成新邀请码：{invite.code}")
            else:
                messages.error(request, "你的剩余邀请额度已用完。")
        return redirect("invites")

    user_invites = InviteCode.objects.filter(created_by=request.user).select_related("used_by")
    return render(
        request,
        "core/invites.html",
        {"user_invites": user_invites},
    )


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")
