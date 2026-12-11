from .models import Comment, Post, Reaction, User


def site_sidebar(request):
    """Lightweight global context for NodeSeek-style right sidebar widgets."""
    stats = {
        "members": User.objects.filter(is_active=True).count(),
        "posts": Post.objects.filter(is_draft=False).count(),
        "comments": Comment.objects.filter(is_folded=False).count(),
    }
    recent_members = (
        User.objects.filter(is_active=True)
        .exclude(username="radar")
        .order_by("-date_joined")[:6]
    )

    user_counts = None
    if request.user.is_authenticated:
        user_counts = {
            "posts": Post.objects.filter(author=request.user, is_draft=False).count(),
            "bookmarks": Reaction.objects.filter(
                user=request.user, kind=Reaction.KIND_BOOKMARK
            ).count(),
            "invites": request.user.invite_quota,
        }

    return {
        "sidebar_stats": stats,
        "sidebar_recent_members": recent_members,
        "sidebar_user_counts": user_counts,
        "sidebar_post_types": Post.POST_TYPE_CHOICES,
        "search_query": request.GET.get("q", "").strip(),
    }
