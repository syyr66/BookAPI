import random
from datetime import timedelta
from itertools import count

import factory
from django.contrib.auth.hashers import make_password
from django.utils.text import slugify
from factory.django import DjangoModelFactory

from books.models import Book, Genre, Review
from users.models import AuthorProfile, User

author_counter = count(0)
user_counter = count(0)

GENRE_NAMES = [
    "Fantasy",
    "Science Fiction",
    "Mystery",
    "Thriller",
    "Romance",
    "Horror",
    "Historical Fiction",
    "Biography",
    "Poetry",
    "Drama",
]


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

    username = factory.LazyFunction(lambda: f"user{next(user_counter)}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")
    # Unusable password: nobody can log in as a generated user.
    # make_password(None) skips hashing, so it is also fast.
    password = factory.LazyFunction(lambda: make_password(None))

    class Params:
        author = factory.Trait(
            username=factory.LazyFunction(lambda: f"author{next(author_counter)}"),
            author_profile=factory.SubFactory(AuthorProfileFactory),
        )


class GenreFactory(DjangoModelFactory):
    class Meta:
        model = Genre
        django_get_or_create = ("slug",)

    name = factory.Iterator(GENRE_NAMES)
    slug = factory.LazyAttribute(lambda o: slugify(o.name))


class BookFactory(DjangoModelFactory):
    class Meta:
        model = Book
        skip_postgeneration_save = True  # the genres hook only sets an M2M; no extra save needed

    title = factory.Faker("sentence", nb_words=3)
    description = factory.Faker("paragraph", nb_sentences=4)
    author = factory.SubFactory(AuthorProfileFactory)
    isbn = factory.Faker("isbn13", separator="")
    pub_date = factory.Faker(
        "date_between",
        start_date=factory.LazyAttribute(
            lambda obj: (
                obj.factory_parent.author.birth_date + timedelta(days=1)
                if obj.factory_parent.author is not None and
                   obj.factory_parent.author.birth_date is not None
                else "-5y"
            )
        ),
        end_date="today",
    )
    # Explicit: the model default is draft, which only the author and staff may see.
    status = Book.StatusChoices.PUBLISHED

    class Params:
        draft = factory.Trait(status=Book.StatusChoices.DRAFT)
        archived = factory.Trait(status=Book.StatusChoices.ARCHIVED)

    @factory.post_generation
    def genres(self, create, extracted, **kwargs):
        if create and extracted:
            self.genres.set(extracted)


class ReviewFactory(DjangoModelFactory):
    class Meta:
        model = Review

    reviewer = factory.SubFactory(UserFactory)
    target_book = factory.SubFactory(BookFactory)
    comment = factory.Faker("paragraph")
    rating = factory.LazyFunction(lambda: random.randint(1, 5))
