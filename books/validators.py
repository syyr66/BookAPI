from datetime import date

from django.core.exceptions import ValidationError


def validate_isbn(value: str):
    if not len(value) == 13 or not (value.isascii() and value.isdigit()):
        raise ValidationError('Invalid isbn provided.')

def validate_pub_date(value):
    if value is not None and value > date.today():
        raise ValidationError("Publication date cannot be in the future")
    return value