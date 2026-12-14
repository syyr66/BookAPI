from itertools import count

import factory
from django.contrib.auth.hashers import make_password
from factory.django import DjangoModelFactory

from users.models import AuthorProfile, User

author_counter = count(0)
reader_counter = count(0)


class AuthorProfileFactory(DjangoModelFactory):
    class Meta:
        model = AuthorProfile

    name = factory.Faker("first_name")
    surname = factory.Faker("last_name")
    origin_country = factory.Faker("country_code")
    quote = factory.Faker("sentence")
    birth_date = factory.Faker("date_between", start_date="-150y", end_date="-20y")


class UserFactory(DjangoModelFactory):
    class Meta:
        model = User

    username = factory.LazyFunction(lambda: f"reader{next(reader_counter)}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")
    # Unusable password: nobody can log in as a generated user.
    # make_password(None) skips hashing, so it is also fast.
    password = factory.LazyFunction(lambda: make_password(None))
    
    class Params:
        author = factory.Trait(
            username=factory.LazyFunction(lambda: f"author{next(author_counter)}"),
            author_profile=factory.SubFactory(AuthorProfileFactory),
        )
