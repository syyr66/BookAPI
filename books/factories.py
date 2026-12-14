import random
from decimal import Decimal

import factory
from django.utils.text import slugify
from factory.django import DjangoModelFactory

from books.models import Book, Genre, Review
from users.factories import AuthorProfileFactory, UserFactory

GENRE_NAMES = [
    "Fantasy", "Science Fiction", "Mystery", "Thriller", "Romance",
    "Horror", "Historical Fiction", "Biography", "Poetry", "Drama",
]


class GenreFactory(DjangoModelFactory):
    class Meta:
        model = Genre
        django_get_or_create = ('slug',)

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
    pub_date = factory.Faker("date_between", start_date="-5y", end_date="now")
    price = factory.LazyFunction(lambda: Decimal(random.randint(100, 10_000)) / 100)
    
    class Params:
        out_of_stock = factory.Trait(status=Book.StatusChoices.OUT_OF_STOCK)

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
