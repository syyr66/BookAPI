import pytest
from django.db.models import Count

from books.factories import BookFactory
from users.factories import AuthorProfileFactory
from users.models import AuthorProfile
from users.serializers import AuthorProfileBriefSerializer, AuthorProfileSerializer

pytestmark = pytest.mark.django_db


def test_author_profile_shows_country_code_and_name_and_books_count():
    author = AuthorProfileFactory(origin_country="GB")
    BookFactory.create_batch(2, author=author)

    data = AuthorProfileSerializer(AuthorProfile.objects.annotate(books_count=Count("books")).get()).data

    assert data["origin_country"] == {"code": "GB", "name": "United Kingdom"}
    assert data["books_count"] == 2


def test_brief_serializer_has_only_id_and_name():
    author = AuthorProfileFactory(name="Jane", surname="Austen")
    assert AuthorProfileBriefSerializer(author).data == {"id": author.pk, "name": "Jane", "surname": "Austen"}


@pytest.mark.parametrize(("country", "valid"), [("FR", True), ("", True), ("XX", False)])
def test_country_must_be_a_known_code(country, valid):
    serializer = AuthorProfileSerializer(data={"name": "Jules", "surname": "Verne", "origin_country": country})
    assert serializer.is_valid() is valid


def test_country_can_be_omitted_and_is_saved_as_blank():
    serializer = AuthorProfileSerializer(data={"name": "Jules", "surname": "Verne"})
    assert serializer.is_valid(), serializer.errors
    assert serializer.save().origin_country == ""


def test_null_country_is_a_validation_error_not_a_crash():
    # the column is NOT NULL: accepting null used to raise IntegrityError on save
    serializer = AuthorProfileSerializer(data={"name": "Jules", "surname": "Verne", "origin_country": None})
    assert not serializer.is_valid()
    assert "origin_country" in serializer.errors


def test_books_count_is_read_only():
    serializer = AuthorProfileSerializer(data={"name": "Jules", "surname": "Verne", "books_count": 5})
    assert serializer.is_valid()
    assert "books_count" not in serializer.validated_data
