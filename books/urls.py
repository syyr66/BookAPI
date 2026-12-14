from django.urls import path

from .views import BookDetailAPIView, BookListAPIView

app_name = 'books'

urlpatterns = [
    path('books/', BookListAPIView.as_view(), name='book-list'),
    path('books/<int:book_id>/', BookDetailAPIView.as_view(), name='book-detail')
]