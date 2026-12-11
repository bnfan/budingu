from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("latest/", views.latest, name="latest"),
    path("bookmarks/", views.bookmarks, name="bookmarks"),
    path("submit/", views.post_create, name="post_create"),
    path("p/<int:pk>/", views.post_detail, name="post_detail"),
    # HTMX endpoints
    path("p/<int:pk>/react/<str:kind>/", views.toggle_reaction, name="toggle_reaction"),
    path("p/<int:pk>/toggle-promote/", views.staff_toggle_promote, name="staff_toggle_promote"),
    path("c/<int:pk>/reply-form/", views.reply_form, name="reply_form"),
    path("c/<int:pk>/reply/", views.create_reply, name="create_reply"),
    path("c/<int:pk>/helpful/", views.toggle_helpful, name="toggle_helpful"),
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
    # Profile & invites
    path("u/<str:username>/", views.profile, name="profile"),
    path("settings/profile/", views.profile_edit, name="profile_edit"),
    path("invites/", views.invites, name="invites"),
    path("healthz/", views.healthz, name="healthz"),
]
