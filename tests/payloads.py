from datetime import timedelta

from faker import Faker

fake = Faker()

BLURB = "A Victorian inventor travels to the year 802,701 and finds humanity split into two species."


def book_payload(author, /, **overrides):
    return {
        "title": "The Time Machine",
        "author": author.pk if author else None,
        "isbn": "978-0-306-40615-7",
        "pub_date": fake.date_between(
            start_date=(
                author.birth_date + timedelta(days=1)
                if author is not None and author.birth_date is not None
                else "-5y"
            ), 
            end_date="today"
        ).isoformat(),
        "price": "7.99",
        "status": "available",
        "genres": ["science-fiction"],
        "description": BLURB,
        **overrides,
    }


def book_payload_without(author, /, *fields):
    return {name: value for name, value in book_payload(author).items() if name not in fields}
