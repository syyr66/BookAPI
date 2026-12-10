from itertools import count

import factory
from django.contrib.auth.hashers import make_password
from factory.django import DjangoModelFactory

from users.models import AuthorProfile, User

PASSWORD_HASH = make_password("qwerty123")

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
    email = factory.LazyAttribute(lambda o: f'{o.username}@seed-example.com')
    password = PASSWORD_HASH
    
    class Params:
        author = factory.Trait(
            username=factory.LazyFunction(lambda: f"author{next(author_counter)}"),
            author_profile=factory.SubFactory(AuthorProfileFactory),
        )
