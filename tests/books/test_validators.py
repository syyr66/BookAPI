from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from books.validators import validate_isbn, validate_pub_date


@pytest.mark.parametrize("value", ["9780306406157", "9781861972712"])
def test_valid_isbn(value):
    validate_isbn(value)


@pytest.mark.parametrize("value", ["978030640615", "97803064061570", "97803064061X7", "978-0306406157", ""])
def test_isbn_must_be_13_digits(value):
    with pytest.raises(ValidationError):
        validate_isbn(value)


@pytest.mark.parametrize("value", ["9780306406158", "9781861972710", "9780000000001"])
def test_isbn_checksum_is_verified(value):
    with pytest.raises(ValidationError, match="checksum"):
        validate_isbn(value)


def test_pub_date_in_future_is_rejected():
    with pytest.raises(ValidationError):
        validate_pub_date(timezone.localdate() + timedelta(days=1))


@pytest.mark.parametrize("days_ago", [0, 1, 365 * 200])
def test_pub_date_today_or_past_is_accepted(days_ago):
    validate_pub_date(timezone.localdate() - timedelta(days=days_ago))


def test_pub_date_is_optional():
    validate_pub_date(None)
