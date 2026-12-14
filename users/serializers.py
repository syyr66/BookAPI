from django_countries.serializers import CountryFieldMixin
from rest_framework import serializers

from .models import AuthorProfile


class AuthorProfileSerializer(CountryFieldMixin, serializers.ModelSerializer):
    books_count = serializers.IntegerField(read_only=True)
    
    class Meta:
        model = AuthorProfile
        fields = (
            'id', 'name', 'surname', 'origin_country',
            'quote', 'birth_date', 'books_count'
        )
        extra_kwargs = {
            # No allow_null: the column is NOT NULL, so null would crash on save (500).
            # Blank or omitted means "unknown country".
            'origin_country': {
                'country_dict': ('name', 'code'),
            },
        }


class AuthorProfileBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuthorProfile
        fields = ('id', 'name', 'surname')
        read_only_fields = fields