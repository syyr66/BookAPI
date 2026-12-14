from django.conf import settings
from django.contrib import admin
from django.urls import include, path

api_v1_patterns = [
    path("", include("users.urls")),
    path("", include("books.urls")),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1_patterns)),
]

if settings.ENABLE_SILK:
    urlpatterns += [path("silk/", include("silk.urls", namespace="silk"))]
