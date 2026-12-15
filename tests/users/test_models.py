import pytest

from tests.factories import AuthorProfileFactory, UserFactory

pytestmark = pytest.mark.django_db


def test_reader_is_not_author():
    assert UserFactory().is_author is False


def test_user_with_author_profile_is_author():
    assert UserFactory(author=True).is_author is True


def test_generated_users_cannot_log_in():
    assert UserFactory().has_usable_password() is False


def test_str():
    assert str(UserFactory(username="alice")) == "alice"
    assert str(AuthorProfileFactory(name="Jane", surname="Austen")) == "Jane Austen"
