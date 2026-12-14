from django.db.models import Count
from rest_framework import generics

from .models import AuthorProfile
from .serializers import AuthorProfileSerializer


class AuthorListAPIView(generics.ListAPIView):
    serializer_class = AuthorProfileSerializer

    def get_queryset(self):
        return (
            AuthorProfile.objects
            .annotate(books_count=Count('books'))
        )
    