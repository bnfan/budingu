import hashlib

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .emotes import EMOTES, EMOTE_VERSION
from .models import Comment, Post, ProjectTree, Reaction, SandboxNote, User
from .trees import TREE_ICON_VERSION


def _compute_css_version() -> str:
    css_path = settings.BASE_DIR / "static" / "css" / "style.css"
    try:
        return hashlib.sha256(css_path.read_bytes()).hexdigest()[:10]
    except OSError:
        return "1"


_CSS_VERSION = _compute_css_version()

SEASON_META = {
    "spring": ("icons/maple-tree-spring.svg", "春夏绿枫"),
    "autumn": ("icons/maple-tree-autumn.svg", "秋日红枫"),
    "winter": ("icons/maple-tree-winter.svg", "冬雪枫树"),
}


def resolve_maple_season(request=None) -> tuple[str, str, str]:
    """
    Determine seasonal maple tree logo automatically by local month:
    - Mar–Aug: spring (green maple)
    - Sep–Nov: autumn (crimson maple)
    - Dec–Feb: winter (snow-dusted maple)
    Supports ?season=spring|autumn|winter preview param or MAPLE_SEASON env var.
    """
    override = ""
    if request is not None:
        override = request.GET.get("season", "").strip().lower()
    if override not in SEASON_META:
        override = getattr(settings, "MAPLE_SEASON", "")
    if override in SEASON_META:
        season = override
    else:
        month = timezone.localtime().month
        if month in (9, 10, 11):
            season = "autumn"
        elif month in (12, 1, 2):
            season = "winter"
        else:
            season = "spring"
    icon_path, label = SEASON_META[season]
    return season, icon_path, label


def site_sidebar(request):
    """Lightweight global context for NodeSeek-style right sidebar & seasonal logo."""
    hide_threshold = getattr(settings, "FLAG_HIDE_THRESHOLD", 3)
    stats = {
        "members": User.objects.filter(is_active=True).exclude(username="system_radar").count(),
        "posts": Post.objects.filter(is_draft=False)
        .filter(Q(flag_exempt=True) | Q(flags_count__lt=hide_threshold))
        .count(),
        "comments": Comment.objects.filter(is_folded=False).count(),
    }
    recent_members = (
        User.objects.filter(is_active=True)
        .exclude(username="system_radar")
        .order_by("-date_joined")[:6]
    )
    sandbox_count = SandboxNote.objects.filter(
        created_at__gte=SandboxNote.active_cutoff()
    ).count()
    forest_count = ProjectTree.objects.count()

    user_counts = None
    unread_notifications_count = 0
    user_active_tree = None
    user_active_trees_count = 0
    user_max_active_trees = 0
    user_can_plant_tree = False
    user_adopted_feedback_count = 0
    if request.user.is_authenticated:
        user_counts = {
            "posts": Post.objects.filter(author=request.user, is_draft=False).count(),
            "comments": Comment.objects.filter(
                author=request.user, is_folded=False, post__is_draft=False
            ).count(),
            "bookmarks": Reaction.objects.filter(
                user=request.user, kind=Reaction.KIND_BOOKMARK
            ).count(),
        }
        unread_notifications_count = request.user.unread_notifications_count()
        user_max_active_trees = request.user.max_active_trees
        if user_max_active_trees is None or user_max_active_trees > 0:
            user_active_trees = list(
                ProjectTree.objects.filter(owner=request.user)
                .exclude(stage=ProjectTree.STAGE_WITHERED)
                .order_by("-stage_updated_at", "-created_at")
            )
            user_active_tree = user_active_trees[0] if user_active_trees else None
            user_active_trees_count = len(user_active_trees)
            user_can_plant_tree = (
                user_max_active_trees is None or user_active_trees_count < user_max_active_trees
            )
        if request.user.is_player:
            user_adopted_feedback_count = request.user.adopted_feedback_count()

    season, logo_path, season_label = resolve_maple_season(request)

    return {
        "sidebar_stats": stats,
        "sidebar_recent_members": recent_members,
        "sidebar_sandbox_count": sandbox_count,
        "sidebar_forest_count": forest_count,
        "sidebar_user_counts": user_counts,
        "sidebar_user_active_tree": user_active_tree,
        "sidebar_user_active_trees_count": user_active_trees_count,
        "sidebar_user_max_active_trees": user_max_active_trees,
        "sidebar_user_can_plant_tree": user_can_plant_tree,
        "sidebar_player_adopted_count": user_adopted_feedback_count,
        "open_registration": getattr(settings, "OPEN_REGISTRATION", True),
        "unread_notifications_count": unread_notifications_count,
        "search_query": request.GET.get("q", "").strip(),
        "maple_season": season,
        "maple_logo_path": logo_path,
        "maple_season_label": season_label,
        "tree_icon_version": TREE_ICON_VERSION,
        "pixel_emotes": EMOTES,
        "emote_version": EMOTE_VERSION,
        "css_version": _compute_css_version() if settings.DEBUG else _CSS_VERSION,
        "silent_hours": getattr(settings, "NEW_MEMBER_SILENT_HOURS", 24),
    }
