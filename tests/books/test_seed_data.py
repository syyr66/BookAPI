from collections import Counter
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from books.management.commands.seed_data import SEED_EMAIL_DOMAIN, demo_isbn, load_catalogue
from books.models import Book, Review
from books.validators import validate_isbn
from tests.factories import BookFactory, ReviewFactory, UserFactory
from users.models import User

pytestmark = pytest.mark.django_db

CATALOGUE = load_catalogue()


@pytest.fixture(autouse=True)
def debug_on(settings):
    settings.DEBUG = True


def seed(**options):
    call_command("seed_data", seed=1, stdout=StringIO(), **options)


def review_snapshot():
    return sorted(Review.objects.values_list("reviewer__username", "target_book__title", "rating", "comment"))


def test_refuses_to_run_without_debug_unless_allowed(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="--allow-prod"):
        seed()
    seed(allow_prod=True)
    assert Book.objects.count() == len(CATALOGUE["books"])


def test_seeds_the_catalogue():
    seed()
    books = Book.objects.prefetch_related("genres")
    assert books.count() == len(CATALOGUE["books"]) >= 50
    for book in books:
        validate_isbn(book.isbn)
        assert len(book.description) >= 50
        assert book.genres.exists()
        assert book.author.user.email.endswith(f"@{SEED_EMAIL_DOMAIN}")
        assert book.author.birth_date is None or book.author.birth_date < book.pub_date


def test_most_books_are_published_and_some_archived():
    seed()
    statuses = Counter(Book.objects.values_list("status", flat=True))
    assert set(statuses) == {Book.StatusChoices.PUBLISHED, Book.StatusChoices.ARCHIVED}
    assert statuses[Book.StatusChoices.PUBLISHED] > statuses[Book.StatusChoices.ARCHIVED]


def test_seeded_users_cannot_log_in():
    seed()
    users = User.objects.filter(email__endswith=f"@{SEED_EMAIL_DOMAIN}")
    assert users.exists()
    assert not any(u.has_usable_password() for u in users)


@pytest.mark.parametrize("taste", CATALOGUE["taste_readers"], ids=lambda t: t["username"])
def test_taste_readers_have_clear_tastes(taste):
    seed()
    reviews = Review.objects.filter(reviewer__username=taste["username"]).prefetch_related("target_book__genres")
    liked = [r for r in reviews if r.rating >= 4]
    disliked = [r for r in reviews if r.rating <= 2]
    assert liked and disliked
    for review in liked:
        genres = {g.slug for g in review.target_book.genres.all()}
        assert genres & set(taste["loves"]) and not genres & set(taste["dislikes"])
    for review in disliked:
        genres = {g.slug for g in review.target_book.genres.all()}
        assert genres & set(taste["dislikes"]) and not genres & set(taste["loves"])


def test_review_comments_match_their_rating():
    seed()
    for rating, comment in Review.objects.values_list("rating", "comment"):
        assert comment in CATALOGUE["review_comments"][str(rating)]


def test_refuses_to_seed_twice():
    seed()
    with pytest.raises(CommandError, match="--clear"):
        seed()


def test_same_seed_gives_same_data():
    seed()
    first = review_snapshot()
    seed(clear=True)
    assert review_snapshot() == first


def test_clear_only_removes_seeded_rows():
    real_user = UserFactory()
    real_book = BookFactory()
    ReviewFactory(reviewer=real_user, target_book=real_book)
    seed()

    seed(clear_only=True)

    assert list(User.objects.all()) == [real_user]
    assert list(Book.objects.all()) == [real_book]
    assert Review.objects.count() == 1


def test_failed_seed_is_rolled_back():
    BookFactory(isbn=demo_isbn(1))  # a real book that clashes with the first demo ISBN
    with pytest.raises(CommandError, match="rolled back"):
        seed()
    assert not User.objects.filter(email__endswith=f"@{SEED_EMAIL_DOMAIN}").exists()
    assert Book.objects.count() == 1
