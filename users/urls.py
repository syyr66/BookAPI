from django.urls import path

from .views import AuthorListAPIView

app_name = "users"

# Registration, JWT and /users/me/ endpoints are added in Phase 4.
urlpatterns = [
    path('list-authors/', AuthorListAPIView.as_view(), name='list-authors'),
]
