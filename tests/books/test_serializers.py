from datetime import date, timedelta

import pytest
from django.utils import timezone

from books.models import Book
from books.serializers import (
    DESCRIPTION_MAX_LENGTH,
    DESCRIPTION_MIN_LENGTH,
    BookDetailSerializer,
    BookListSerializer,
    BookStatusSerializer,
    BookWriteSerializer,
    GenreSerializer,
    ReviewSerializer,
)
from tests.factories import AuthorProfileFactory, BookFactory, GenreFactory, ReviewFactory, UserFactory
from tests.payloads import BLURB, book_payload, book_payload_without

pytestmark = pytest.mark.django_db


# --- Fixtures ---------------------------------------------------------------------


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
def reader():
    return UserFactory()


@pytest.fixture
def book():
    return BookFactory()


@pytest.fixture
def context(rf):
    def make(user):
        request = rf.post("/")
        request.user = user
        return {"request": request}

    return make


@pytest.fixture
def review_serializer(context):
    def make(user, book, instance=None, partial=False, **overrides):
        defaults = {} if partial else {"comment": "Such a nice book!", "rating": 4}
        return ReviewSerializer(
            instance=instance,
            data={**defaults, **overrides},
            partial=partial,
            context={**context(user), "target_book": book},
        )

    return make


# --- Helper functions -------------------------------------------------------------


def write(user, context, data, instance=None, partial=False):
    serializer = BookWriteSerializer(instance=instance, data=data, partial=partial, context=context(user))
    serializer.is_valid()
    return serializer


class TestBookReadSerializers:
    def test_genre_serializer(self):
        assert GenreSerializer(GenreFactory(name="Science Fiction")).data == {
            "name": "Science Fiction",
            "slug": "science-fiction",
        }

    def test_book_list_serializer_uses_annotations(self, wells, scifi):
        book = BookFactory(author=wells, genres=[scifi])
        ReviewFactory(target_book=book, rating=4)
        ReviewFactory(target_book=book, rating=5)

        data = BookListSerializer(Book.objects.with_ratings().get(pk=book.pk)).data

        assert set(data) == {"id", "title", "author", "status", "genres", "avg_rating", "reviews_count"}
        assert data["author"] == {"id": wells.pk, "name": "H. G.", "surname": "Wells"}
        assert data["genres"] == ["science-fiction"]
        assert data["avg_rating"] == "4.5"
        assert data["reviews_count"] == 2

    def test_book_without_reviews_has_no_rating(self, book):
        data = BookListSerializer(Book.objects.with_ratings().get(pk=book.pk)).data
        assert data["avg_rating"] is None
        assert data["reviews_count"] == 0

    def test_book_detail_serializer(self, wells, scifi):
        book = BookFactory(author=wells, genres=[scifi], description=BLURB)
        BookFactory(author=wells)

        data = BookDetailSerializer(Book.objects.with_author_and_genres(include_books_count=True).get(pk=book.pk)).data

        assert data["description"] == BLURB
        assert data["genres"] == [{"name": "Science Fiction", "slug": "science-fiction"}]
        assert data["author"]["books_count"] == 2
        assert data["author"]["origin_country"]["code"] == wells.origin_country.code
        assert {"isbn", "pub_date", "created_at", "updated_at"} <= set(data)

    @pytest.mark.parametrize("serializer_class", [BookListSerializer, BookDetailSerializer])
    def test_book_without_author(self, serializer_class):
        book = BookFactory(author=None)
        assert (
            serializer_class(Book.objects.with_author_and_genres(include_books_count=True)
                             .get(pk=book.pk)).data["author"] is None
        )

class TestBookWriteSerializer:
    # --- happy paths ---

    def test_staff_creates_a_book_for_any_author(self, staff, wells, scifi, context):
        serializer = write(staff, context, book_payload(wells, description=f"   {BLURB}   "))
        assert serializer.errors == {}

        book = serializer.save()

        assert book.isbn == "9780306406157"  # hyphens stripped
        assert book.description == BLURB  # whitespace stripped
        assert list(book.genres.all()) == [scifi]

    def test_author_creates_a_book_for_own_profile(self, wells_user, wells, scifi, context):
        assert write(wells_user, context, book_payload(wells)).errors == {}

    def test_optional_fields_can_be_omitted(self, staff, wells, context):
        serializer = write(staff, context, book_payload_without(wells, "pub_date", "genres"))
        assert serializer.errors == {}

        book = serializer.save()

        assert book.pub_date is None
        assert book.status == Book.StatusChoices.DRAFT
        assert not book.genres.exists()

    def test_read_only_fields_are_ignored(self, staff, wells, scifi, context):
        serializer = write(staff, context, book_payload(wells, created_at="2000-01-01T00:00:00Z", id=10**9))
        book = serializer.save()
        assert book.pk != 10**9
        assert book.created_at.year != 2000

    def test_status_is_ignored_on_create(self, staff, wells, scifi, context):
        serializer = write(staff, context, book_payload(wells, status="published"))
        assert serializer.errors == {}
        assert serializer.save().status == Book.StatusChoices.DRAFT

    def test_status_is_ignored_on_update(self, staff, wells, context):
        book = BookFactory(author=wells, draft=True)
        serializer = write(staff, context, {"status": "published"}, instance=book, partial=True)
        assert serializer.errors == {}

        serializer.save()
        book.refresh_from_db()

        assert book.status == Book.StatusChoices.DRAFT

    # --- author rules ---

    def test_reader_cannot_create_books(self, reader, wells, scifi, context):
        errors = write(reader, context, book_payload(wells)).errors
        assert errors["author"] == ["Only authors are permitted to create books."]

    def test_author_cannot_create_books_for_someone_else(self, wells_user, scifi, context):
        other = AuthorProfileFactory(birth_date=date(1800, 1, 1))
        errors = write(wells_user, context, book_payload(other)).errors
        assert errors["author"] == ["Creating a book on behalf of another author is not allowed."]

    def test_author_cannot_hand_own_book_to_someone_else(self, wells_user, wells, context):
        book = BookFactory(author=wells)
        other = AuthorProfileFactory(birth_date=date(1800, 1, 1))
        errors = write(wells_user, context, {"author": other.pk}, instance=book, partial=True).errors
        assert errors["author"] == ["Changing the author of an existing book is not allowed."]

    @pytest.mark.parametrize("author", [None, "", 10**9], ids=["null", "blank", "unknown"])
    def test_author_must_be_an_existing_profile(self, staff, wells, scifi, context, author):
        assert "author" in write(staff, context, book_payload(wells, author=author)).errors

    def test_author_cannot_update_someones_book(self, wells_user, context):
        author = AuthorProfileFactory()
        book = BookFactory(author=author)
        errors = write(wells_user, context, book_payload(author), book).errors
        assert errors["author"] == ["Updating someone's book is not allowed."]

    def test_only_staff_can_assign_author_for_book_without_author(self, wells_user, staff, wells, scifi, context):
        book = BookFactory(author=None)
        another_author = AuthorProfileFactory()

        # Requests from non-staff:
        # 1. new author is the same author
        errors_same = write(wells_user, context, book_payload(wells), book).errors
        # 2. new author is another author
        errors_another = write(wells_user, context, book_payload(another_author), book).errors
        assert errors_same["author"] == errors_another["author"] == ["Only staff can update other people's books."]

        # Request from staff user
        errors = write(staff, context, book_payload(wells), book).errors
        assert errors == {}

    # --- field validation ---

    @pytest.mark.parametrize("field", ["title", "author", "isbn", "description"])
    def test_required_fields(self, staff, wells, scifi, context, field):
        assert set(write(staff, context, book_payload_without(wells, field)).errors) == {field}

    @pytest.mark.parametrize(
        ("isbn", "message"),
        [
            ("978-0-306-40615-8", "Invalid ISBN-13 checksum."),
            ("978030640615", "Invalid isbn provided."),
            ("97803064061X7", "Invalid isbn provided."),
        ],
    )
    def test_isbn_must_be_a_valid_isbn13(self, staff, wells, scifi, context, isbn, message):
        assert write(staff, context, book_payload(wells, isbn=isbn)).errors["isbn"] == [message]

    def test_isbn_must_be_unique_after_normalisation(self, staff, wells, scifi, context):
        BookFactory(isbn="9780306406157")
        errors = write(staff, context, book_payload(wells, isbn="978 0 306 40615 7")).errors
        assert errors["isbn"] == ["ISBN must be unique."]

    @pytest.mark.parametrize(
        ("title", "expected"),
        [("  The   Time\tMachine ", "The Time Machine"), ("War of the Worlds", "War of the Worlds")],
    )
    def test_title_whitespace_is_normalised(self, staff, wells, scifi, context, title, expected):
        serializer = write(staff, context, book_payload(wells, title=title))
        assert serializer.validated_data["title"] == expected

    @pytest.mark.parametrize("title", ["", "   "])
    def test_title_cannot_be_blank(self, staff, wells, scifi, context, title):
        errors = write(staff, context, book_payload(wells, title=title)).errors
        assert errors["title"] == ["Title cannot be an empty string."]

    @pytest.mark.parametrize("length", [DESCRIPTION_MIN_LENGTH, DESCRIPTION_MAX_LENGTH])
    def test_description_length_limits_are_inclusive(self, staff, wells, scifi, context, length):
        assert write(staff, context, book_payload(wells, description="x" * length)).errors == {}

    @pytest.mark.parametrize(
        "description",
        [
            "",
            "x" * (DESCRIPTION_MIN_LENGTH - 1),
            " " * DESCRIPTION_MIN_LENGTH + "Too short.",
            "x" * (DESCRIPTION_MAX_LENGTH + 1),
        ],
        ids=["blank", "short", "short-after-strip", "long"],
    )
    def test_description_outside_the_limits_is_rejected(self, staff, wells, scifi, context, description):
        assert "description" in write(staff, context, book_payload(wells, description=description)).errors

    def test_future_pub_date_is_rejected(self, staff, wells, scifi, context):
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        assert "pub_date" in write(staff, context, book_payload(wells, pub_date=tomorrow)).errors

    def test_unknown_genre_is_rejected(self, staff, wells, scifi, context):
        assert "genres" in write(staff, context, book_payload(wells, genres=["cooking"])).errors

    # --- object-level rules (non_field_errors) ---

    def test_pub_date_cannot_be_before_the_authors_birth(self, staff, wells, scifi, context):
        errors = write(staff, context, book_payload(wells, pub_date="1850-01-01")).errors
        assert errors["non_field_errors"] == ["Publication date cannot be earlier than the author's birth date."]

    def test_pub_date_is_not_compared_when_birth_date_is_unknown(self, staff, scifi, context):
        homer = AuthorProfileFactory(birth_date=None)
        assert write(staff, context, book_payload(homer, pub_date="1488-01-01")).errors == {}

    # --- partial update ---

    def test_partial_update_changes_only_the_sent_fields(self, staff, wells, context):
        book = BookFactory(author=wells, title="Old title", isbn="9780306406157")
        serializer = write(staff, context, {"title": "New title"}, instance=book, partial=True)
        assert serializer.errors == {}

        serializer.save()
        book.refresh_from_db()

        assert book.title == "New title"
        assert book.isbn == "9780306406157"

    def test_updating_genres_replaces_them(self, staff, wells, scifi, context):
        book = BookFactory(author=wells, genres=[GenreFactory(name="Horror")])
        serializer = write(staff, context, {"genres": ["science-fiction"]}, instance=book, partial=True)
        assert serializer.errors == {}

        serializer.save()

        assert list(book.genres.all()) == [scifi]

    def test_updating_a_book_keeps_its_own_isbn(self, staff, wells, context):
        book = BookFactory(author=wells, isbn="9780306406157", pub_date=date(1895, 1, 1))
        serializer = write(staff, context, {"isbn": "978-0306406157"}, instance=book, partial=True)
        assert serializer.errors == {}

    def test_book_cannot_take_the_isbn_of_another_book(self, staff, wells, context):
        BookFactory(isbn="9780306406157")
        book = BookFactory(author=wells, isbn="9781861972712")
        errors = write(staff, context, {"isbn": "978-0306406157"}, instance=book, partial=True).errors
        assert errors["isbn"] == ["ISBN must be unique."]

    def test_partial_update_checks_pub_date_against_the_stored_author(self, staff, wells, context):
        book = BookFactory(author=wells)
        errors = write(staff, context, {"pub_date": "1850-01-01"}, instance=book, partial=True).errors
        assert "non_field_errors" in errors


class TestBookStatusSerializer:
    @pytest.mark.parametrize(
        ("current", "new"),
        [("draft", "published"), ("published", "archived"), ("archived", "published")],
    )
    def test_allowed_transition_is_saved(self, scifi, current, new):
        book = BookFactory(status=current, genres=[scifi])
        serializer = BookStatusSerializer(book, data={"status": new})
        assert serializer.is_valid(), serializer.errors

        serializer.save()
        book.refresh_from_db()

        assert book.status == new

    @pytest.mark.parametrize(
        ("current", "new"),
        [("draft", "archived"), ("published", "draft"), ("archived", "draft")],
    )
    def test_forbidden_transition_is_rejected(self, scifi, current, new):
        book = BookFactory(status=current, genres=[scifi])
        serializer = BookStatusSerializer(book, data={"status": new})
        assert not serializer.is_valid()
        assert "Invalid transition" in str(serializer.errors["status"])

    @pytest.mark.parametrize("status", Book.StatusChoices.values)
    def test_same_status_is_accepted(self, status):
        # No genres: the publishing rule applies only when the status actually changes.
        book = BookFactory(status=status)
        serializer = BookStatusSerializer(book, data={"status": status})
        assert serializer.is_valid(), serializer.errors

    @pytest.mark.parametrize("current", ["draft", "archived"])
    def test_book_without_genres_cannot_be_published(self, current):
        serializer = BookStatusSerializer(BookFactory(status=current), data={"status": "published"})
        assert not serializer.is_valid()
        assert "genre" in str(serializer.errors["status"])

    def test_book_without_description_cannot_be_published(self, scifi):
        book = BookFactory(draft=True, description="", genres=[scifi])
        serializer = BookStatusSerializer(book, data={"status": "published"})
        assert not serializer.is_valid()
        assert "description" in str(serializer.errors["status"])

    def test_archiving_needs_no_genres_or_description(self):
        serializer = BookStatusSerializer(BookFactory(description=""), data={"status": "archived"})
        assert serializer.is_valid(), serializer.errors

    @pytest.mark.parametrize(
        "data",
        [{}, {"status": ""}, {"status": None}, {"status": "available"}],
        ids=["missing", "blank", "null", "unknown"],
    )
    def test_status_must_be_a_known_value(self, book, data):
        serializer = BookStatusSerializer(book, data=data)
        assert not serializer.is_valid()
        assert set(serializer.errors) == {"status"}


class TestReviewSerializer:
    # --- create ---

    def test_creates_valid_review(self, reader, book, review_serializer):
        serializer = review_serializer(reader, book)
        serializer.is_valid(raise_exception=True)
        review = serializer.save()

        assert review.reviewer == reader
        assert review.target_book == book
        assert serializer.data["reviewer_username"] == reader.username
        assert serializer.data["target_book_id"] == book.pk

    def test_reviewer_and_book_in_the_payload_are_ignored(self, reader, book, review_serializer):
        serializer = review_serializer(reader, book, reviewer=UserFactory().pk, target_book=BookFactory().pk)
        serializer.is_valid(raise_exception=True)
        review = serializer.save()

        assert review.reviewer == reader
        assert review.target_book == book

    # --- field validation ---

    def test_comment_and_rating_are_required(self, reader, book, context):
        serializer = ReviewSerializer(data={}, context={**context(reader), "target_book": book})
        assert not serializer.is_valid()
        assert set(serializer.errors) == {"comment", "rating"}

    @pytest.mark.parametrize(
        ("comment", "valid"),
        [("x" * 10, True), ("x" * 9, False), ("x" * 9 + "     ", False), ("", False)],
        ids=["minimum", "short", "short-after-strip", "blank"],
    )
    def test_comment_length_validation(self, reader, book, review_serializer, comment, valid):
        serializer = review_serializer(reader, book, comment=comment)
        assert serializer.is_valid() is valid
        assert ("comment" in serializer.errors) is not valid

    @pytest.mark.parametrize("rating", [1, 5])
    def test_rating_limits_are_inclusive(self, reader, book, review_serializer, rating):
        serializer = review_serializer(reader, book, rating=rating)
        assert serializer.is_valid(), serializer.errors

    @pytest.mark.parametrize("rating", [0, 6])
    def test_rating_out_of_range(self, reader, book, review_serializer, rating):
        serializer = review_serializer(reader, book, rating=rating)
        assert not serializer.is_valid()
        assert serializer.errors["rating"] == ["Must be between 1 and 5."]

    # --- book status validation ---

    @pytest.mark.parametrize("status", [Book.StatusChoices.DRAFT, Book.StatusChoices.ARCHIVED])
    def test_only_published_books_can_be_reviewed(self, reader, review_serializer, status):
        serializer = review_serializer(reader, BookFactory(status=status))
        assert not serializer.is_valid()
        assert serializer.errors["non_field_errors"] == ["Only published books can be reviewed."]

    def test_review_of_an_archived_book_can_still_be_edited(self, reader, review_serializer):
        review = ReviewFactory(reviewer=reader)
        Book.objects.filter(pk=review.target_book_id).update(status=Book.StatusChoices.ARCHIVED)
        review.target_book.refresh_from_db()
        serializer = review_serializer(reader, review.target_book, instance=review, partial=True, rating=5)
        assert serializer.is_valid(), serializer.errors

    # --- own book ---

    def test_author_cannot_review_own_book(self, wells_user, wells, review_serializer):
        serializer = review_serializer(wells_user, BookFactory(author=wells))
        assert not serializer.is_valid()
        assert serializer.errors["non_field_errors"] == ["Authors cannot review their own books."]

    def test_author_can_review_someone_elses_book(self, wells_user, book, review_serializer):
        serializer = review_serializer(wells_user, book)
        assert serializer.is_valid(), serializer.errors

    def test_book_without_author_can_be_reviewed(self, reader, review_serializer):
        # The reader has no author profile and the book has no author: None == None is not "own book".
        serializer = review_serializer(reader, BookFactory(author=None))
        assert serializer.is_valid(), serializer.errors

    # --- one review per reader and book ---

    def test_second_review_of_the_same_book_is_rejected(self, reader, book, review_serializer):
        ReviewFactory(reviewer=reader, target_book=book)
        serializer = review_serializer(reader, book)
        assert not serializer.is_valid()
        assert "Duplicate reviews are not allowed" in str(serializer.errors)

    def test_same_reader_can_review_another_book(self, reader, book, review_serializer):
        ReviewFactory(reviewer=reader, target_book=book)
        serializer = review_serializer(reader, BookFactory())
        assert serializer.is_valid(), serializer.errors

    def test_another_reader_can_review_the_same_book(self, reader, book, review_serializer):
        ReviewFactory(reviewer=reader, target_book=book)
        serializer = review_serializer(UserFactory(), book)
        assert serializer.is_valid(), serializer.errors

    # --- update ---

    def test_partial_update_keeps_the_other_fields(self, reader, book, review_serializer):
        review = ReviewFactory(reviewer=reader, target_book=book, comment="Original comment", rating=3)
        serializer = review_serializer(reader, book, instance=review, partial=True, rating=5)
        assert serializer.is_valid(), serializer.errors

        serializer.save()
        review.refresh_from_db()

        assert review.rating == 5
        assert review.comment == "Original comment"

    @pytest.mark.parametrize("partial", [False, True], ids=["put", "patch"])
    def test_reviewer_and_target_book_cannot_be_changed(self, reader, book, review_serializer, partial):
        review = ReviewFactory(reviewer=reader, target_book=book, rating=3)
        another_reader = UserFactory()
        another_book = BookFactory()

        # Neither the payload nor a different context may move the review.
        serializer = review_serializer(
            another_reader,
            another_book,
            instance=review,
            partial=partial,
            reviewer=another_reader.pk,
            target_book=another_book.pk,
            rating=5,
        )
        assert serializer.is_valid(), serializer.errors

        serializer.save()
        review.refresh_from_db()

        assert review.reviewer == reader
        assert review.target_book == book
        assert review.rating == 5
