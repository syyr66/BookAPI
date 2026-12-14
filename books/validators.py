from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone


def validate_isbn(value: str):
    if not len(value) == 13 or not (value.isascii() and value.isdigit()):
        raise ValidationError("Invalid isbn provided.")
    total = sum(int(v) * (1 if i % 2 == 0 else 3) for i, v in enumerate(value))
    if total % 10 != 0:
        raise ValidationError("Invalid ISBN-13 checksum.")


def validate_pub_date(value: date):
    if value is not None and value > timezone.localdate():
        raise ValidationError("Publication date cannot be in the future.")