from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "布丁谷 · 管理后台"
admin.site.site_title = "布丁谷 Admin"
admin.site.index_title = "站务巡检与冷启动审校"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
]
