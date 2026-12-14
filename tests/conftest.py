import pytest
from rest_framework.test import APIClient

from books.factories import BookFactory
from users.factories import UserFactory


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def user(db):
    return UserFactory()


@pytest.fixture
def author_user(db):
    return UserFactory(author=True)


@pytest.fixture
def auth_client(api_client, user):
    api_client.force_authenticate(user=user)
    return api_client


@pytest.fixture
def book(db):
    return BookFactory()


@pytest.fixture
def books_batch(db):
    return BookFactory.create_batch(5)
