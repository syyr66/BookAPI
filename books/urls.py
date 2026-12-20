from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import BookDetailAPIView, BookListAPIView, BookViewSet, ReviewViewSet

app_name = 'books'

router = DefaultRouter()
router.register(r'books', BookViewSet, basename='book')
router.register(r'reviews', ReviewViewSet, basename='review')

urlpatterns = [
    path('books/', BookListAPIView.as_view(), name='book-list'),
    path('books/<int:book_id>/', BookDetailAPIView.as_view(), name='book-detail'),
    path('', include(router.urls)),
]