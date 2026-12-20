from django.contrib import admin
from django.urls import include, path

from core.models import KnockRequest

admin.site.site_header = "布丁谷 · 管理后台"
admin.site.site_title = "布丁谷 Admin"
admin.site.index_title = "站务巡检与冷启动审校"
admin.site.index_template = "admin/budingu_index.html"

_orig_admin_index = admin.site.index


def _budingu_admin_index(request, extra_context=None):
    ctx = dict(extra_context or {})
    pending_qs = KnockRequest.objects.filter(
        status=KnockRequest.STATUS_PENDING
    ).order_by("created_at", "id")
    ctx["pending_knocks_total"] = pending_qs.count()
    ctx["pending_knocks"] = list(pending_qs[:50])
    return _orig_admin_index(request, extra_context=ctx)


admin.site.index = _budingu_admin_index

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
]
