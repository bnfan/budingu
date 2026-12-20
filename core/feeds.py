from django.conf import settings
from django.contrib.syndication.views import Feed
from django.db.models import Q
from django.urls import reverse
from django.utils.html import escape

from .models import Post


class LatestPostsFeed(Feed):
    title = "布丁谷 · budingu.com"
    link = "/"
    description = "做有趣、小而美个人作品的邀请制小社区 · 最新公开帖子"
    language = "zh-CN"

    def items(self):
        hide_threshold = getattr(settings, "FLAG_HIDE_THRESHOLD", 3)
        return (
            Post.objects.filter(is_draft=False)
            .filter(Q(flag_exempt=True) | Q(flags_count__lt=hide_threshold))
            .select_related("author")
            .order_by("-created_at")[:30]
        )

    def item_title(self, item: Post) -> str:
        return item.title

    def item_description(self, item: Post) -> str:
        parts = []
        if item.url:
            safe_url = escape(item.url)
            parts.append(f'<p>参考链接：<a href="{safe_url}">{safe_url}</a></p>')
        parts.append(str(item.body_html))
        return "".join(parts)

    def item_link(self, item: Post) -> str:
        return reverse("post_detail", args=[item.pk])

    def item_author_name(self, item: Post) -> str:
        return item.author.username

    def item_pubdate(self, item: Post):
        return item.created_at

    def item_updateddate(self, item: Post):
        return item.edited_at or item.created_at

    def item_guid(self, item: Post) -> str:
        return f"budingu-post-{item.pk}"

    item_guid_is_permalink = False
