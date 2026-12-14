from itertools import count

import factory
from django.contrib.auth.hashers import make_password
from factory.django import DjangoModelFactory

from users.models import AuthorProfile, User

# Seeded users are recognised by this domain (seed_data --clear relies on it).
# example.com subdomains are reserved (RFC 2606), so no real address can match.
SEED_EMAIL_DOMAIN = "seed.example.com"

author_counter = count(0)
reader_counter = count(0)


class AuthorProfileFactory(DjangoModelFactory):
    class Meta:
        model = AuthorProfile

    name = factory.Faker("first_name")
    surname = factory.Faker("last_name")
    origin_country = factory.Faker("country_code")
    quote = factory.Faker("sentence")


class UserFactory(DjangoModelFactory):
    class Meta:
        model = User

    username = factory.LazyFunction(lambda: f"reader{next(reader_counter)}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@{SEED_EMAIL_DOMAIN}")
    # Unusable password: nobody can log in as a generated user (safe on a demo deployment).
    # make_password(None) skips hashing, so it is also fast.
    password = factory.LazyFunction(lambda: make_password(None))
    
    class Params:
        author = factory.Trait(
            username=factory.LazyFunction(lambda: f"author{next(author_counter)}"),
            author_profile=factory.SubFactory(AuthorProfileFactory),
        )
