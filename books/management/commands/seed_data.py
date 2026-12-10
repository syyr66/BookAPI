import random

import factory
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.utils import IntegrityError
from factory.random import reseed_random

from books.factories import BookFactory, GenreFactory, ReviewFactory
from books.models import Book, Genre, Review
from users.factories import UserFactory
from users.models import AuthorProfile, User


class Command(BaseCommand):
    help = "Seed test data (dev only). By default creating: 20 authors, " \
    "50 users, 10 genres, 100 books and reviews."

    def _check_mode_is_debug(self):
        if not settings.DEBUG:
            raise CommandError("seed_data is for development only (DEBUG=False).")

    def _seed(self):
        self.stdout.write("Seeding data...")

        author_users = UserFactory.create_batch(20, author=True)
        self.stdout.write(self.style.SUCCESS(f"{len(author_users)} authors created"))

        genres = GenreFactory.create_batch(10)
        self.stdout.write(self.style.SUCCESS(f"{len(genres)} genres created"))

        books = []
        for _ in range(100):
            book = BookFactory.create(
                genres=random.sample(genres, k=random.randint(1,3)),
                out_of_stock=random.random() < 0.1,
                author=random.choice(author_users).author_profile,
            )
            books.append(book)
        self.stdout.write(self.style.SUCCESS(f"{len(books)} books created"))

        reader_users = UserFactory.create_batch(50)
        self.stdout.write(self.style.SUCCESS(f"{len(reader_users)} casual users created"))

        # each book might have 0-6 reviews
        book_author_list = []
        for book in books:
            n = random.randint(0, 6)
            users = random.sample(reader_users, k=n)
            for i in range(n):
                book_author_list.append((book, users[i]))

        reviews = ReviewFactory.build_batch(
            len(book_author_list),
            target_book=factory.Iterator([i[0] for i in book_author_list]),
            reviewer=factory.Iterator([i[1] for i in book_author_list]),
        )
        Review.objects.bulk_create(reviews)
        self.stdout.write(self.style.SUCCESS(f"{len(reviews)} reviews created"))

        self.stdout.write(self.style.SUCCESS("Completed successfully"))

    def _clear(self):
        self.stdout.write("Clearing seed data...")
        Review.objects.all().delete()
        Book.objects.all().delete()
        Genre.objects.all().delete()
        AuthorProfile.objects.all().delete()
        User.objects.filter(is_staff=False, is_superuser=False).delete()
        self.stdout.write(self.style.SUCCESS("Cleared successfully"))
    
    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true")
        parser.add_argument("--seed", type=int)
    
    def handle(self, *args, **options):
        self._check_mode_is_debug()

        if options["clear"]:
            self._clear()

        if options["seed"] is not None:
            n = options["seed"]
            random.seed(n)
            reseed_random(n)

        try:
            with transaction.atomic():
                self._seed()
                
        except IntegrityError as e:
            raise CommandError(f"Seeding failed ({e}). Run with --clear flag to erase seed data.") from e