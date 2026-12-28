from datetime import timedelta

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from books.models import Book
from tests.factories import (
    BookFactory,
    GenreFactory,
    ReviewFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db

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


@pytest.mark.parametrize("status", Book.StatusChoices.values)
def test_every_status_choice_is_accepted_by_db(status):
    BookFactory(status=status)


@pytest.mark.parametrize("status", ["available", "", "PUBLISHED"])
def test_unknown_status_is_rejected_by_db(status):
    # .update() skips choices validation, so only the constraint stops it.
    book = BookFactory()
    with pytest.raises(IntegrityError), transaction.atomic():
        Book.objects.filter(pk=book.pk).update(status=status)


def test_model_validators_run_on_full_clean():
    book = BookFactory.build(
        author=None,
        pub_date=timezone.localdate() + timedelta(days=1),
        isbn="123",
    )
    with pytest.raises(ValidationError) as exc:
        book.full_clean()
    assert {"pub_date", "isbn"} <= set(exc.value.message_dict)


def test_description_is_optional():
    BookFactory.build(description="", author=None).full_clean()


def test_new_book_is_a_draft():
    # Not BookFactory: it sets its own status.
    book = Book.objects.create(title="Dracula", isbn="9780306406157")
    assert book.status == Book.StatusChoices.DRAFT


def test_book_genres_m2m():
    fantasy, horror = GenreFactory(name="Fantasy"), GenreFactory(name="Horror")
    book = BookFactory(genres=[fantasy, horror])
    assert set(book.genres.values_list("slug", flat=True)) == {"fantasy", "horror"}
    assert list(fantasy.books.all()) == [book]


def test_str():
    book = BookFactory(title="Dracula", author__name="Bram", author__surname="Stoker")
    assert str(book) == "Dracula (Bram Stoker): Published"
    assert str(BookFactory.build(title="Anon", author=None)) == "Anon (Unknown author): Published"
    assert str(GenreFactory(name="Poetry")) == "Poetry"
    review = ReviewFactory(target_book=book, reviewer__username="ann", comment="A truly chilling classic novel.")
    assert str(review) == '"ann" on "Dracula" | A truly chillin...'


def test_reviews_are_newest_first():
    older, newer = ReviewFactory(), ReviewFactory()
    assert list(type(older).objects.all()) == [newer, older]


@pytest.mark.parametrize(
    ("viewer", "expected"),
    [
        ("anon",         {"published", "archived"}),
        ("reader",       {"published", "archived"}),
        ("other_author", {"published", "archived"}),
        ("owner",        {"published", "archived", "owners_draft"}),
        ("admin",        {"published", "archived", "owners_draft", "orphan_draft"}),
    ],
)
def test_visible_to(viewer, expected):
    owner = UserFactory(author=True)
    books = {
        "published": BookFactory(),
        "archived": BookFactory(archived=True),
        "owners_draft": BookFactory(draft=True, author=owner.author_profile),
        "orphan_draft": BookFactory(draft=True, author=None),  # catches None == None
    }
    users = {
        "anon": AnonymousUser(),
        "reader": UserFactory(),
        "other_author": UserFactory(author=True),
        "owner": owner,
        "admin": UserFactory(is_staff=True),
    }
    visible = Book.objects.visible_to(users[viewer])
    assert {name for name, book in books.items() if book in visible} == expected