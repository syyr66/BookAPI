import pytest
from django.urls import reverse

from books.models import Book, Review
from tests.factories import BookFactory, ReviewFactory, UserFactory

pytestmark = pytest.mark.django_db

REVIEW = {"comment": "Such a nice book!", "rating": 4}
OUTSIDERS = ["anon", "reader", "other_author"]


# Fixtures

@pytest.fixture
def owner():
    return UserFactory(author=True)


@pytest.fixture
def draft(owner):
    return BookFactory(draft=True, author=owner.author_profile, title="Old title")


@pytest.fixture
def client_as(api_client, owner):
    users = {
        "anon": lambda: None,
        "reader": UserFactory,
        "other_author": lambda: UserFactory(author=True),
        "owner": lambda: owner,
        "admin": lambda: UserFactory(is_staff=True),
    }

    def make(role):
        api_client.force_authenticate(users[role]())
        return api_client

    return make


# Helper functions

def book_url(name, book):
    return reverse(f"books:{name}", kwargs={"pk": book.pk})


def ids(response):
    return {item["id"] for item in response.data}


# BookViewSet

@pytest.mark.parametrize(
    ("role", "method", "url_name", "expected_status"),
    [
        # Anonymous users and readers can't write books or reviews at all,
        # so has_permission() answers 403 before the draft is looked up.
        ("anon", "get", "book-detail", 404),
        ("anon", "patch", "book-detail", 403),  # 401 once JWT is connected
        ("anon", "delete", "book-detail", 403),
        ("anon", "get", "book-reviews", 404),
        ("anon", "post", "book-reviews", 403),
        ("anon", "post", "book-set-status", 403),
        ("reader", "get", "book-detail", 404),
        ("reader", "patch", "book-detail", 403),
        ("reader", "delete", "book-detail", 403),
        ("reader", "get", "book-reviews", 404),
        ("reader", "post", "book-reviews", 404),
        ("reader", "post", "book-set-status", 403),
        # Another author passes has_permission(), so get_object() must not find the draft.
        ("other_author", "get", "book-detail", 404),
        ("other_author", "patch", "book-detail", 404),
        ("other_author", "delete", "book-detail", 404),
        ("other_author", "get", "book-reviews", 404),
        ("other_author", "post", "book-reviews", 404),
        ("other_author", "post", "book-set-status", 404),
    ],
)
def test_someone_elses_draft_is_hidden(client_as, draft, role, method, url_name, expected_status):
    data = {
        "book-detail": {"title": "New title"},
        "book-reviews": REVIEW,
        "book-set-status": {"status": "published"},
    }[url_name]
    response = getattr(client_as(role), method)(book_url(url_name, draft), data)

    assert response.status_code == expected_status
    draft.refresh_from_db()  # raises DoesNotExist if the draft was deleted
    assert draft.title == "Old title"
    assert draft.status == Book.StatusChoices.DRAFT
    assert not Review.objects.exists()


@pytest.mark.usefixtures("draft")
@pytest.mark.parametrize("role", OUTSIDERS)
def test_list_hides_someone_elses_drafts(client_as, role):
    published, archived = BookFactory(), BookFactory(archived=True)

    response = client_as(role).get(reverse("books:book-list"))

    assert response.status_code == 200
    assert ids(response) == {published.pk, archived.pk}


def test_list_contains_authors_own_drafts_only(client_as, draft):
    someone_elses_draft = BookFactory(draft=True)

    response = client_as("owner").get(reverse("books:book-list"))

    assert response.status_code == 200
    assert draft.pk in ids(response)
    assert someone_elses_draft.pk not in ids(response)


def test_staff_lists_all_drafts(client_as, draft):
    orphan_draft = BookFactory(draft=True, author=None)

    response = client_as("admin").get(reverse("books:book-list"))

    assert response.status_code == 200
    assert ids(response) == {draft.pk, orphan_draft.pk}


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_draft_is_readable_by(client_as, draft, role):
    client = client_as(role)
    assert client.get(book_url("book-detail", draft)).status_code == 200
    assert client.get(book_url("book-reviews", draft)).status_code == 200


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_draft_is_updatable_by(client_as, draft, role):
    response = client_as(role).patch(book_url("book-detail", draft), {"title": "New title"})

    assert response.status_code == 200
    draft.refresh_from_db()
    assert draft.title == "New title"
    assert draft.status == Book.StatusChoices.DRAFT


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_draft_is_deletable_by(client_as, draft, role):
    response = client_as(role).delete(book_url("book-detail", draft))

    assert response.status_code == 204
    assert not Book.objects.filter(pk=draft.pk).exists()


# ReviewViewSet

# Reviews of a draft can exist: the admin site may move a reviewed book back to draft.

@pytest.mark.parametrize(
    ("role", "sees_draft_review"),
    [("anon", False), ("reader", False), ("other_author", False), ("owner", True), ("admin", True)],
)
def test_review_list_hides_reviews_of_hidden_drafts(client_as, draft, role, sees_draft_review):
    public_review = ReviewFactory(target_book=BookFactory())
    draft_review = ReviewFactory(target_book=draft)

    response = client_as(role).get(reverse("books:review-list"))

    assert response.status_code == 200
    expected = {public_review.pk, draft_review.pk} if sees_draft_review else {public_review.pk}
    assert ids(response) == expected


@pytest.mark.parametrize(
    ("role", "expected_status"),
    [("anon", 404), ("reader", 404), ("other_author", 404), ("owner", 200), ("admin", 200)],
)
def test_review_of_a_draft_is_retrievable_only_by_owner_and_staff(client_as, draft, role, expected_status):
    review = ReviewFactory(target_book=draft)
    url = reverse("books:review-detail", kwargs={"pk": review.pk})
    assert client_as(role).get(url).status_code == expected_status


def test_books_count_ignores_drafts(client_as, draft):
    published = BookFactory(author=draft.author)

    detail = client_as("anon").get(book_url("book-detail", published))
    authors = client_as("anon").get(reverse("users:list-authors"))

    assert detail.data["author"]["books_count"] == 1
    assert [a["books_count"] for a in authors.data] == [1]