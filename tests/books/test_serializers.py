from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from books.factories import BookFactory, GenreFactory, ReviewFactory
from books.models import Book
from books.serializers import (
    DESCRIPTION_MAX_LENGTH,
    BookDetailSerializer,
    BookListSerializer,
    BookWriteSerializer,
    GenreSerializer,
)
from books.views import BookDetailAPIView
from users.factories import AuthorProfileFactory, UserFactory

pytestmark = pytest.mark.django_db

BLURB = "A Victorian inventor travels to the year 802,701 and finds humanity split into two species."


@pytest.fixture
def scifi():
    return GenreFactory(name="Science Fiction")


@pytest.fixture
def wells():
    return AuthorProfileFactory(name="H. G.", surname="Wells", birth_date=date(1866, 9, 21))


@pytest.fixture
def wells_user(wells):
    return UserFactory(author_profile=wells)


@pytest.fixture
def staff():
    return UserFactory(is_staff=True)


@pytest.fixture
def context(rf):
    def make(user):
        request = rf.post("/")
        request.user = user
        return {"request": request}

    return make


def payload(author, /, **overrides):
    return {
        "title": "The Time Machine",
        "author": author.pk,
        "isbn": "978-0-306-40615-7",
        "pub_date": "1895-05-07",
        "price": "7.99",
        "status": "available",
        "genres": ["science-fiction"],
        "description": BLURB,
        **overrides,
    }


def write(user, context, data, instance=None, partial=False):
    serializer = BookWriteSerializer(instance=instance, data=data, partial=partial, context=context(user))
    serializer.is_valid()
    return serializer


# --- read serializers -------------------------------------------------------------


def test_genre_serializer():
    assert GenreSerializer(GenreFactory(name="Science Fiction")).data == {
        "name": "Science Fiction",
        "slug": "science-fiction",
    }


def test_book_list_serializer_uses_annotations(wells, scifi):
    book = BookFactory(author=wells, genres=[scifi])
    ReviewFactory(target_book=book, rating=4)
    ReviewFactory(target_book=book, rating=5)

    data = BookListSerializer(Book.objects.with_ratings().get(pk=book.pk)).data

    assert set(data) == {"id", "title", "author", "price", "status", "genres", "avg_rating", "reviews_count"}
    assert data["author"] == {"id": wells.pk, "name": "H. G.", "surname": "Wells"}
    assert data["genres"] == ["science-fiction"]
    assert data["avg_rating"] == "4.5"
    assert data["reviews_count"] == 2


def test_book_without_reviews_has_no_rating():
    data = BookListSerializer(Book.objects.with_ratings().get(pk=BookFactory().pk)).data
    assert data["avg_rating"] is None
    assert data["reviews_count"] == 0


def test_book_detail_serializer(wells, scifi):
    book = BookFactory(author=wells, genres=[scifi], description=BLURB)
    BookFactory(author=wells)

    data = BookDetailSerializer(BookDetailAPIView().get_queryset().get(pk=book.pk)).data

    assert data["description"] == BLURB
    assert data["genres"] == [{"name": "Science Fiction", "slug": "science-fiction"}]
    assert data["author"]["books_count"] == 2
    assert data["author"]["origin_country"]["code"] == wells.origin_country.code
    assert {"isbn", "pub_date", "created_at", "updated_at"} <= set(data)


# --- BookWriteSerializer: happy paths ----------------------------------------------


def test_staff_creates_a_book_for_any_author(staff, wells, scifi, context):
    serializer = write(staff, context, payload(wells, description=f"   {BLURB}   "))
    assert serializer.errors == {}

    book = serializer.save()

    assert book.isbn == "9780306406157"  # hyphens stripped
    assert book.description == BLURB  # whitespace stripped
    assert list(book.genres.all()) == [scifi]


def test_author_creates_a_book_for_own_profile(wells_user, wells, scifi, context):
    assert write(wells_user, context, payload(wells)).errors == {}


def test_read_only_fields_are_ignored(staff, wells, scifi, context):
    serializer = write(staff, context, payload(wells, created_at="2000-01-01T00:00:00Z", id=999))
    book = serializer.save()
    assert book.pk != 999
    assert book.created_at.year == timezone.now().year


# --- author rules ------------------------------------------------------------------


def test_reader_cannot_create_books(wells, scifi, context):
    errors = write(UserFactory(), context, payload(wells)).errors
    assert errors["author"] == ["Only authors are permitted to create books."]


def test_author_cannot_create_books_for_someone_else(wells_user, scifi, context):
    other = AuthorProfileFactory(birth_date=date(1800, 1, 1))
    errors = write(wells_user, context, payload(other)).errors
    assert errors["author"] == ["Creating a book on someone else's behalf is prohibited."]


@pytest.mark.parametrize("author", [None, ""], ids=["null", "blank"])
def test_author_is_required(staff, wells, scifi, context, author):
    assert "author" in write(staff, context, payload(wells, author=author)).errors


def test_author_must_exist(staff, wells, scifi, context):
    assert "author" in write(staff, context, payload(wells, author=10**9)).errors


# --- field validation --------------------------------------------------------------


@pytest.mark.parametrize(
    ("isbn", "message"),
    [
        ("978-0-306-40615-8", "Invalid ISBN-13 checksum."),
        ("978030640615", "Invalid isbn provided."),
        ("97803064061X7", "Invalid isbn provided."),
    ],
)
def test_isbn_must_be_a_valid_isbn13(staff, wells, scifi, context, isbn, message):
    assert write(staff, context, payload(wells, isbn=isbn)).errors["isbn"] == [message]


def test_isbn_must_be_unique_after_normalisation(staff, wells, scifi, context):
    BookFactory(isbn="9780306406157")
    errors = write(staff, context, payload(wells, isbn="978 0 306 40615 7")).errors
    assert errors["isbn"] == ["ISBN must be unique."]


def test_updating_a_book_keeps_its_own_isbn(staff, wells, scifi, context):
    book = BookFactory(author=wells, isbn="9780306406157", pub_date=date(1895, 1, 1))
    serializer = write(staff, context, {"isbn": "978-0306406157"}, instance=book, partial=True)
    assert serializer.errors == {}


@pytest.mark.parametrize(
    ("title", "expected"),
    [("  The   Time\tMachine ", "The Time Machine"), ("War of the Worlds", "War of the Worlds")],
)
def test_title_whitespace_is_normalised(staff, wells, scifi, context, title, expected):
    serializer = write(staff, context, payload(wells, title=title))
    assert serializer.validated_data["title"] == expected


@pytest.mark.parametrize("title", ["", "   "])
def test_title_cannot_be_blank(staff, wells, scifi, context, title):
    assert write(staff, context, payload(wells, title=title)).errors["title"] == ["Title cannot be an empty string."]


@pytest.mark.parametrize(
    "description",
    ["Too short.", " " * 60 + "Too short.", "x" * (DESCRIPTION_MAX_LENGTH + 1)],
    ids=["short", "short-after-strip", "long"],
)
def test_description_length_is_enforced(staff, wells, scifi, context, description):
    errors = write(staff, context, payload(wells, description=description)).errors
    assert errors["description"][0].startswith("Description must be 50-2000 characters long")


def test_description_is_required_on_create(staff, wells, scifi, context):
    data = payload(wells)
    del data["description"]
    assert write(staff, context, data).errors["description"] == ["This field is required."]


def test_negative_price_has_a_custom_message(staff, wells, scifi, context):
    errors = write(staff, context, payload(wells, price="-1.00", status="out_of_stock")).errors
    assert errors["price"] == ["Price cannot be negative."]


def test_future_pub_date_is_rejected(staff, wells, scifi, context):
    tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
    assert "pub_date" in write(staff, context, payload(wells, pub_date=tomorrow)).errors


def test_unknown_genre_is_rejected(staff, wells, scifi, context):
    assert "genres" in write(staff, context, payload(wells, genres=["cooking"])).errors


# --- object-level rules (non_field_errors) ------------------------------------------


@pytest.mark.parametrize(("status", "valid"), [("available", False), ("out_of_stock", True), ("in_repair", True)])
def test_only_unavailable_books_may_be_free(staff, wells, scifi, context, status, valid):
    errors = write(staff, context, payload(wells, price="0.00", status=status)).errors
    if valid:
        assert errors == {}
    else:
        assert errors["non_field_errors"] == [
            "A book with status == 'available' must have a price greater than 0."
        ]


def test_pub_date_cannot_be_before_the_authors_birth(staff, wells, scifi, context):
    errors = write(staff, context, payload(wells, pub_date="1850-01-01")).errors
    assert errors["non_field_errors"] == ["Publication date cannot be earlier than the author's birth date."]


def test_both_object_rules_are_reported_together(staff, wells, scifi, context):
    errors = write(staff, context, payload(wells, pub_date="1850-01-01", price="0")).errors
    assert len(errors["non_field_errors"]) == 2


def test_partial_update_checks_rules_against_the_stored_book(staff, wells, context):
    book = BookFactory(author=wells, status=Book.StatusChoices.OUT_OF_STOCK, price=Decimal("0"), pub_date=None)
    errors = write(staff, context, {"status": "available"}, instance=book, partial=True).errors
    assert "non_field_errors" in errors

    assert write(staff, context, {"status": "available", "price": "5.00"}, instance=book, partial=True).errors == {}
