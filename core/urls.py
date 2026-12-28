from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .feeds import LatestPostsFeed

urlpatterns = [
    path("", views.home, name="home"),
    path("latest/", views.latest, name="latest"),
    path("comments/", views.recent_comments, name="recent_comments"),
    path("notifications/", views.notifications, name="notifications"),
    path("bookmarks/", views.bookmarks, name="bookmarks"),
    path("submit/", views.post_create, name="post_create"),
    path("p/<int:pk>/", views.post_detail, name="post_detail"),
    path("p/<int:pk>/edit/", views.post_edit, name="post_edit"),
    # HTMX endpoints
    path("p/<int:pk>/react/<str:kind>/", views.toggle_reaction, name="toggle_reaction"),
    path("p/<int:pk>/flag/", views.toggle_post_flag, name="toggle_post_flag"),
    path("c/<int:pk>/reply-form/", views.reply_form, name="reply_form"),
    path("c/<int:pk>/reply/", views.create_reply, name="create_reply"),
    path("c/<int:pk>/edit/", views.comment_edit, name="comment_edit"),
    path("c/<int:pk>/helpful/", views.toggle_helpful, name="toggle_helpful"),
    path("c/<int:pk>/thank/", views.toggle_comment_thank, name="toggle_comment_thank"),
    path("c/<int:pk>/toggle-fold/", views.staff_toggle_fold, name="staff_toggle_fold"),
    # Entry & auth
    path("knock/", views.knock_request, name="knock"),
    path("register/", views.register, name="register"),
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="core/login.html"),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            template_name="core/password_reset.html",
            email_template_name="core/password_reset_email.txt",
            subject_template_name="core/password_reset_subject.txt",
        ),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="core/password_reset_done.html",
        ),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="core/password_reset_confirm.html",
        ),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="core/password_reset_complete.html",
        ),
        name="password_reset_complete",
    ),
    # Profile & invites
    path("u/<str:username>/", views.profile, name="profile"),
    path("u/<str:username>/avatar.svg", views.user_avatar, name="user_avatar"),
    path("u/<str:username>/posts/", views.profile_posts, name="profile_posts"),
    path("u/<str:username>/comments/", views.profile_comments, name="profile_comments"),
    path("settings/profile/", views.profile_edit, name="profile_edit"),
    path("settings/avatar/", views.profile_avatar_update, name="profile_avatar_update"),
    path("invites/", views.invites, name="invites"),
    path("invites/<int:pk>/revoke/", views.revoke_invite, name="invite_revoke"),
    path("tree/", views.invite_tree, name="invite_tree"),
    # Valley Forest (谷林)
    path("forest/", views.forest, name="forest"),
    path("forest/plant/", views.tree_plant, name="tree_plant"),
    path("forest/<int:pk>/", views.tree_detail, name="tree_detail"),
    path("forest/<int:pk>/edit/", views.tree_edit, name="tree_edit"),
    path("forest/<int:pk>/stage/", views.tree_update_stage, name="tree_update_stage"),
    path("forest/<int:pk>/archive/", views.tree_archive, name="tree_archive"),
    path("forest/<int:pk>/water/", views.tree_water, name="tree_water"),
    path("forest/<int:pk>/note/", views.tree_note_create, name="tree_note_create"),
    path("forest/notes/<int:pk>/adopt/", views.tree_note_adopt, name="tree_note_adopt"),
    path("forest/notes/<int:pk>/delete/", views.tree_note_delete, name="tree_note_delete"),
    path("forest/icon/<str:species>/<str:stage>.svg", views.tree_icon_svg, name="tree_icon_svg"),
    path("play/<slug:slug>/", views.play_game, name="play_game"),
    path("api/games/<slug:slug>/daily-stats/", views.game_daily_stats, name="game_daily_stats"),
    path("api/games/<slug:slug>/daily-score/", views.game_daily_score_submit, name="game_daily_score_submit"),
    path("api/games/<slug:slug>/yesterday-champion/", views.game_yesterday_champion, name="game_yesterday_champion"),
    path("emotes/<slug:emote_id>.svg", views.emote_svg, name="emote_svg"),
    path("sandbox/", views.sandbox, name="sandbox"),
    path("sandbox/<int:pk>/thank/", views.sandbox_thank, name="sandbox_thank"),
    path("sandbox/<int:pk>/delete/", views.sandbox_delete, name="sandbox_delete"),
    path("about/", views.about, name="about"),
    path("rss/", LatestPostsFeed(), name="rss_feed"),
    path("healthz/", views.healthz, name="healthz"),
]
