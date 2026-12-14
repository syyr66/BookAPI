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
            'origin_country': {
                'country_dict': ('name', 'code'),
                'allow_null': True
            },
        }


class AuthorProfileBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuthorProfile
        fields = ('id', 'name', 'surname')
        read_only_fields = fields