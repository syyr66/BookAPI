from django.db.models import Count, Q
from rest_framework import generics

from books.models import Book

from .models import AuthorProfile
from .serializers import AuthorProfileSerializer


class AuthorListAPIView(generics.ListAPIView):
    serializer_class = AuthorProfileSerializer

    def get_queryset(self):
        statuses = Book.StatusChoices
        return (
            AuthorProfile.objects
            .annotate(books_count=Count('books', filter=Q(books__status__in=[statuses.PUBLISHED, statuses.ARCHIVED])))
        )
    