from django.db.models import Count, Prefetch
from rest_framework import generics

from users.models import AuthorProfile

from .models import Book
from .serializers import BookDetailSerializer, BookListSerializer


class BookListAPIView(generics.ListAPIView):
    serializer_class = BookListSerializer

    def get_queryset(self):
        return (
            Book.objects
            .with_ratings()
            .select_related(
                'author'
            ).prefetch_related(
                'genres', 
            )
        )
    

class BookDetailAPIView(generics.RetrieveAPIView):
    serializer_class = BookDetailSerializer
    lookup_url_kwarg = 'book_id'

    def get_queryset(self):
        return (
            Book.objects
            .with_ratings()
            .prefetch_related(
                Prefetch(
                    'author',
                    queryset=AuthorProfile.objects.annotate(books_count=Count('books'))
                ),
                'genres'
            )
        )