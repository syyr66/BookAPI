import pytest
from django.urls import reverse

from books.factories import BookFactory, GenreFactory, ReviewFactory

pytestmark = pytest.mark.django_db


def make_books(n):
    genres = [GenreFactory(name="Fantasy"), GenreFactory(name="Horror")]
    for book in BookFactory.create_batch(n, genres=genres):
        ReviewFactory.create_batch(2, target_book=book)


def test_book_list(api_client):
    make_books(3)
    response = api_client.get(reverse("books:book-list"))
    assert response.status_code == 200
    assert len(response.data) == 3
    assert response.data[0]["reviews_count"] == 2
    assert response.data[0]["genres"] == ["fantasy", "horror"]


@pytest.mark.parametrize("n_books", [1, 10])
def test_book_list_has_no_n_plus_one(api_client, django_assert_num_queries, n_books):
    make_books(n_books)
    # 1 query for books (author joined, ratings annotated) + 1 for prefetched genres
    with django_assert_num_queries(2):
        api_client.get(reverse("books:book-list"))


def test_book_detail(api_client):
    book = BookFactory()
    response = api_client.get(reverse("books:book-detail", kwargs={"book_id": book.pk}))
    assert response.status_code == 200
    assert response.data["description"] == book.description
    assert response.data["author"]["books_count"] == 1


def test_book_detail_404(api_client):
    assert api_client.get(reverse("books:book-detail", kwargs={"book_id": 10**9})).status_code == 404


def test_author_list(api_client, books_batch):
    response = api_client.get(reverse("users:list-authors"))
    assert response.status_code == 200
    assert {a["books_count"] for a in response.data} == {1}
