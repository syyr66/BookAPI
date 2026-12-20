import pytest
from django.urls import reverse

from books.models import Review
from tests.factories import BookFactory, GenreFactory, ReviewFactory

pytestmark = pytest.mark.django_db

REVIEW = {"comment": "Such a nice book!", "rating": 4}


class TestBookListDetailAPIViews:
    def make_books(self, n):
        genres = [GenreFactory(name="Fantasy"), GenreFactory(name="Horror")]
        for book in BookFactory.create_batch(n, genres=genres):
            ReviewFactory.create_batch(2, target_book=book)

    def test_book_list(self, api_client):
        self.make_books(3)
        response = api_client.get(reverse("books:book-list"))
        assert response.status_code == 200
        assert len(response.data) == 3
        assert response.data[0]["reviews_count"] == 2
        assert response.data[0]["genres"] == ["fantasy", "horror"]

    @pytest.mark.parametrize("n_books", [1, 10])
    def test_book_list_has_no_n_plus_one(self, api_client, django_assert_num_queries, n_books):
        self.make_books(n_books)
        # 1 query for books (author joined, ratings annotated) + 1 for prefetched genres
        with django_assert_num_queries(2):
            api_client.get(reverse("books:book-list"))

    def test_book_detail(self, api_client):
        book = BookFactory()
        response = api_client.get(reverse("books:book-detail", kwargs={"book_id": book.pk}))
        assert response.status_code == 200
        assert response.data["description"] == book.description
        assert response.data["author"]["books_count"] == 1

    def test_book_detail_404(self, api_client):
        assert api_client.get(reverse("books:book-detail", kwargs={"book_id": 10**9})).status_code == 404

    def test_author_list(self, api_client, books_batch):
        response = api_client.get(reverse("users:list-authors"))
        assert response.status_code == 200
        assert {a["books_count"] for a in response.data} == {1}


class TestBookViewSet:
    # --- @action: reviews ---

    @pytest.fixture
    def reviews_path(self):
        def make(book):
            return reverse("books:book-reviews", kwargs={"pk": book.pk})

        return make

    def test_anonymous_user_retrieves_book_reviews(self, api_client, reviews_path):
        # Setup: Create reviews for two books
        book_reviews = {}

        for book in BookFactory.create_batch(2):
            book_reviews[book] = []
            for _ in range(2):
                # Each created review gets unique user via Subfacory
                book_reviews[book].append(ReviewFactory(target_book=book))

        # Verify that only reviews of the requested book are returned.
        for book, reviews in book_reviews.items():
            response = api_client.get(reviews_path(book))

            assert response.status_code == 200
            assert len(reviews) == len(response.data)
            assert {r.id for r in reviews} == {r["id"] for r in response.data}
            assert all([r["target_book_id"] == book.id for r in response.data])

    @pytest.mark.parametrize("n_reviews", [1, 10])
    def test_book_reviews_have_no_n_plus_one(
        self, api_client, book, reviews_path, django_assert_num_queries, n_reviews
    ):
        ReviewFactory.create_batch(n_reviews, target_book=book)
        # 1 query for the book + 1 for its reviews (reviewer joined)
        with django_assert_num_queries(2):
            api_client.get(reviews_path(book))

    def test_user_creates_a_review(self, auth_client, user, book, reviews_path):
        response = auth_client.post(reviews_path(book), REVIEW)

        assert response.status_code == 201
        assert response.data["reviewer_username"] == user.username
        assert response.data["target_book_id"] == book.pk

        review = Review.objects.get()
        assert (review.reviewer, review.target_book) == (user, book)
        assert (review.comment, review.rating) == (REVIEW["comment"], REVIEW["rating"])

    def test_anonymous_user_cannot_create_a_review(self, api_client, book, reviews_path):
        response = api_client.post(reviews_path(book), REVIEW)
        assert response.status_code in (401, 403)  # 403 now, 401 once JWT is connected
        assert not Review.objects.exists()

    def test_second_review_of_the_same_book_is_rejected(self, auth_client, user, book, reviews_path):
        ReviewFactory(reviewer=user, target_book=book)
        assert auth_client.post(reviews_path(book), REVIEW).status_code == 400
        assert Review.objects.count() == 1

    def test_author_cannot_review_own_book(self, api_client, author_user, reviews_path):
        own_book = BookFactory(author=author_user.author_profile)
        api_client.force_authenticate(user=author_user)
        assert api_client.post(reviews_path(own_book), REVIEW).status_code == 400
        assert not Review.objects.exists()

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_reviews_of_a_missing_book_404(self, auth_client, method):
        path = reverse("books:book-reviews", kwargs={"pk": 10**9})
        assert getattr(auth_client, method)(path, REVIEW).status_code == 404


class TestReviewViewSet:
    def test_anonymous_user_lists_reviews_of_all_books(self, api_client):
        reviews = ReviewFactory.create_batch(2)
        response = api_client.get(reverse("books:review-list"))
        assert response.status_code == 200
        assert {r["id"] for r in response.data} == {r.pk for r in reviews}

    @pytest.mark.parametrize("n_reviews", [1, 10])
    def test_review_list_has_no_n_plus_one(self, api_client, django_assert_num_queries, n_reviews):
        ReviewFactory.create_batch(n_reviews)
        # reviews with the reviewer joined
        with django_assert_num_queries(1):
            api_client.get(reverse("books:review-list"))

    def test_anonymous_user_retrieves_a_review(self, api_client):
        review = ReviewFactory()
        response = api_client.get(reverse("books:review-detail", kwargs={"pk": review.pk}))
        assert response.status_code == 200
        assert response.data["id"] == review.pk
        assert response.data["reviewer_username"] == review.reviewer.username

    @pytest.mark.parametrize("method", ["patch", "delete"])
    def test_anonymous_user_cannot_change_a_review(self, api_client, method):
        review = ReviewFactory(rating=3)
        path = reverse("books:review-detail", kwargs={"pk": review.pk})

        response = getattr(api_client, method)(path, {"rating": 5})

        assert response.status_code in (401, 403, 405)  # 405 until editing exists
        review.refresh_from_db()
        assert review.rating == 3
