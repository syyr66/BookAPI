import pytest
from django.urls import reverse

from books.models import Book
from tests.factories import AuthorProfileFactory, BookFactory, UserFactory
from tests.payloads import book_payload

pytestmark = pytest.mark.django_db

@pytest.fixture
def reader():
    return UserFactory()

@pytest.fixture
def author():
    return UserFactory(author=True)

@pytest.fixture
def admin():
    return UserFactory(is_staff=True)

@pytest.fixture
def target_book():
    def make(user, is_owner):
        if is_owner:
            if not user.is_author:
                raise ValueError("target_book: user must have author_profile to create books.")
            return BookFactory(author=user.author_profile)
        return BookFactory()

    return make

@pytest.fixture
def authenticated_client(request, api_client):
    def make(role):
        user = (
            None
            if role == "anon"
            else request.getfixturevalue(role)
        )
        api_client.force_authenticate(user)
        return api_client, user
    return make

@pytest.fixture
def book_update_payload():
    def make(book, partial):
        if partial:
            return {
                "title": "New title",
            }

        return {
            "title": "New title",
            "author": book.author_id,
            "isbn": book.isbn,
            "pub_date": book.pub_date.isoformat(),
            "description": (
                "This is an updated description of the book, "
                "used for testing update permissions."
            ),
        }
    return make

@pytest.mark.parametrize(
    "role, expected_status",
    [
        ('anon', 200),
        ('reader', 200),
        ('author', 200),
        ('admin', 200)
    ]
)
def test_book_list_permissions(
    role, expected_status, authenticated_client
):
   client, _ = authenticated_client(role)
   response = client.get(reverse("books:book-list"))
   assert response.status_code == expected_status


@pytest.mark.parametrize("partial", [True, False])
@pytest.mark.parametrize(
    "role, expected_status, is_owner",
    [
        ('anon', 403, False), # 401 when JWT auth backend is default
        ('reader', 403, False),
        ('author', 200, True),
        ('author', 403, False),
        ('admin', 200, False)
    ]
)
def test_book_update_permissions(
    role, expected_status, is_owner, partial, authenticated_client, 
    target_book, book_update_payload
):
    client, user = authenticated_client(role)
    book = target_book(user, is_owner=is_owner)

    book_before = Book.objects.values().get(pk=book.pk)
    genres_before = set(book.genres.values_list("pk", flat=True))

    method = "patch" if partial else "put"
    action = getattr(client, method)

    payload = book_update_payload(book, partial)
    
    response = action(
        reverse(
            "books:book-detail",
            args=[book.pk]
        ),
        data=payload,
        format="json"
    )

    assert response.status_code == expected_status

    if expected_status == 200:
        assert isinstance(response.data, dict)
        
        for field, value in payload.items():
            assert response.data[field] == value, field
    else:
        book.refresh_from_db()
        book_after = Book.objects.values().get(pk=book.pk)
        genres_after = set(book.genres.values_list("pk", flat=True))

        assert book_before == book_after
        assert genres_before == genres_after

@pytest.mark.parametrize(
    "role, expected_status, is_owner",
    [
        ("anon", 403, False),  # 401 when JWT auth backend is default
        ("reader", 403, False),
        ("author", 201, True),
        ("author", 400, False),  # passes the permission; the serializer rejects someone else's profile
        ("admin", 201, False),
    ],
)
def test_book_create_permissions(role, expected_status, is_owner, authenticated_client):
    client, user = authenticated_client(role)
    author_profile = user.author_profile if is_owner else AuthorProfileFactory()

    response = client.post(
        reverse("books:book-list"), data=book_payload(author_profile, genres=[]), format="json"
    )

    assert response.status_code == expected_status
    assert Book.objects.filter(author=author_profile).exists() == (expected_status == 201)


@pytest.mark.parametrize(
    "role, expected_status, is_owner",
    [
        ("anon", 403, False),  # 401 when JWT auth backend is default
        ("reader", 403, False),
        ("author", 204, True),
        ("author", 403, False),
        ("admin", 204, False),
    ],
)
def test_book_delete_permissions(role, expected_status, is_owner, authenticated_client, target_book):
    client, user = authenticated_client(role)
    book = target_book(user, is_owner=is_owner)

    response = client.delete(reverse("books:book-detail", args=[book.pk]))

    assert response.status_code == expected_status
    assert Book.objects.filter(pk=book.pk).exists() == (expected_status != 204)


@pytest.mark.parametrize(
    "role, method, expected_status",
    [
        # A book without an author must not count as "own" for a user
        # without an author profile (None == None), nor for any author.
        ("reader", "patch", 403),
        ("reader", "delete", 403),
        ("author", "patch", 403),
        ("author", "delete", 403),
        ("admin", "patch", 200),
        ("admin", "delete", 204),
    ],
)
def test_book_without_author_is_editable_only_by_admin(role, method, expected_status, authenticated_client):
    client, _ = authenticated_client(role)
    book = BookFactory(author=None, title="Old title")

    response = getattr(client, method)(
        reverse("books:book-detail", args=[book.pk]), data={"title": "New title"}, format="json"
    )

    assert response.status_code == expected_status
    if expected_status == 403:
        book.refresh_from_db()
        assert book.title == "Old title"


@pytest.mark.parametrize(
    "role, expected_status, is_owner",
    [
        ("anon", 403, False),  # 401 when JWT auth backend is default
        ("reader", 403, False),
        ("author", 200, True),
        ("author", 403, False),
        ("admin", 200, False),
    ],
)
def test_book_set_status_permissions(role, expected_status, is_owner, authenticated_client, target_book):
    client, user = authenticated_client(role)
    book = target_book(user, is_owner=is_owner)

    response = client.post(reverse("books:book-set-status", args=[book.pk]), data={"status": "archived"})

    assert response.status_code == expected_status
    book.refresh_from_db()
    assert book.status == ("archived" if expected_status == 200 else "published")


@pytest.mark.parametrize("role, expected_status", [("reader", 403), ("author", 403), ("admin", 200)])
def test_only_admin_sets_status_of_a_book_without_author(role, expected_status, authenticated_client):
    client, _ = authenticated_client(role)
    book = BookFactory(author=None)

    response = client.post(reverse("books:book-set-status", args=[book.pk]), data={"status": "archived"})

    assert response.status_code == expected_status
    book.refresh_from_db()
    assert book.status == ("archived" if expected_status == 200 else "published")
