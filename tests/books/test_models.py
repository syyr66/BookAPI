from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from books.models import Book
from tests.factories import BookFactory, GenreFactory, ReviewFactory

pytestmark = pytest.mark.django_db

AVAILABLE = Book.StatusChoices.AVAILABLE
OUT_OF_STOCK = Book.StatusChoices.OUT_OF_STOCK
IN_REPAIR = Book.StatusChoices.IN_REPAIR


@pytest.mark.parametrize(
    ("status", "price"),
    [(AVAILABLE, "0.01"), (OUT_OF_STOCK, "0"), (IN_REPAIR, "0"), (AVAILABLE, "999999.99")],
)
def test_price_constraints_accept(status, price):
    BookFactory(status=status, price=Decimal(price))


@pytest.mark.parametrize(
    ("status", "price"),
    [(AVAILABLE, "0"), (OUT_OF_STOCK, "-0.01"), (AVAILABLE, "-5")],
)
def test_price_constraints_reject(status, price):
    with pytest.raises(IntegrityError), transaction.atomic():
        BookFactory(status=status, price=Decimal(price))


@pytest.mark.parametrize("rating", [1, 5])
def test_rating_in_range_is_accepted(rating):
    ReviewFactory(rating=rating)


@pytest.mark.parametrize("rating", [0, 6])
def test_rating_out_of_range_is_rejected_by_db(rating):
    with pytest.raises(IntegrityError), transaction.atomic():
        ReviewFactory(rating=rating)


def test_one_review_per_user_per_book():
    review = ReviewFactory()
    with pytest.raises(IntegrityError), transaction.atomic():
        ReviewFactory(reviewer=review.reviewer, target_book=review.target_book)


def test_isbn_is_unique():
    book = BookFactory()
    with pytest.raises(IntegrityError), transaction.atomic():
        BookFactory(isbn=book.isbn)


def test_model_validators_run_on_full_clean():
    book = BookFactory.build(
        author=None,
        price=Decimal("-1"),
        pub_date=timezone.localdate() + timedelta(days=1),
        isbn="123",
    )
    with pytest.raises(ValidationError) as exc:
        book.full_clean()
    assert {"price", "pub_date", "isbn"} <= set(exc.value.message_dict)


def test_description_is_optional():
    BookFactory.build(description="", author=None).full_clean()


def test_book_genres_m2m():
    fantasy, horror = GenreFactory(name="Fantasy"), GenreFactory(name="Horror")
    book = BookFactory(genres=[fantasy, horror])
    assert set(book.genres.values_list("slug", flat=True)) == {"fantasy", "horror"}
    assert list(fantasy.books.all()) == [book]


def test_str():
    book = BookFactory(title="Dracula", author__name="Bram", author__surname="Stoker")
    assert str(book) == "Dracula (Bram Stoker): Available"
    assert str(BookFactory.build(title="Anon", author=None)) == "Anon (Unknown author): Available"
    assert str(GenreFactory(name="Poetry")) == "Poetry"
    review = ReviewFactory(target_book=book, reviewer__username="ann", comment="A truly chilling classic novel.")
    assert str(review) == '"ann" on "Dracula" | A truly chillin...'


def test_reviews_are_newest_first():
    older, newer = ReviewFactory(), ReviewFactory()
    assert list(type(older).objects.all()) == [newer, older]
