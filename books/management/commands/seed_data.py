import random

import factory
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.utils import IntegrityError
from factory.random import reseed_random

from books.factories import BookFactory, GenreFactory, ReviewFactory
from books.models import Book, Review
from users.factories import SEED_EMAIL_DOMAIN, UserFactory
from users.models import AuthorProfile, User


class Command(BaseCommand):
    help = (
        "Seed demo catalogue data: 20 authors, 10 genres, 100 books, 50 readers and their reviews. "
        "Seeded users get unusable passwords (nobody can log in as them). "
        "Outside DEBUG it requires --allow-prod. --clear only ever deletes seeded rows."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear", action="store_true", help="Delete previously seeded data before seeding."
        )
        parser.add_argument(
            "--clear-only", action="store_true", help="Delete previously seeded data and exit."
        )
        parser.add_argument("--seed", type=int, help="Random seed, for reproducible data.")
        parser.add_argument(
            "--allow-prod",
            action="store_true",
            help="Allow running with DEBUG=False (e.g. to seed a demo deployment).",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["allow_prod"]:
            raise CommandError("DEBUG is off. Re-run with --allow-prod to seed this database on purpose.")

        if options["seed"] is not None:
            random.seed(options["seed"])
            reseed_random(options["seed"])

        try:
            # One transaction: a failed seed never leaves the database cleared but empty.
            with transaction.atomic():
                if options["clear"] or options["clear_only"]:
                    self._clear()
                if options["clear_only"]:
                    return
                if self._seed_users().exists():
                    raise CommandError("Seed data is already present. Re-run with --clear to replace it.")
                self._seed()
        except IntegrityError as e:
            # e.g. a generated ISBN that collides with a real book's ISBN
            raise CommandError(f"Seeding failed and was rolled back ({e}). Try again with another --seed.") from e

    # Seeded rows are recognised by their users' email domain, so --clear never touches
    # real accounts, real authors or their books, even on a production database.
    def _seed_users(self):
        return User.objects.filter(email__endswith=f"@{SEED_EMAIL_DOMAIN}")

    def _clear(self):
        self.stdout.write("Clearing seed data...")
        seed_users = self._seed_users()
        seed_profiles = AuthorProfile.objects.filter(user__in=seed_users)
        seed_books = Book.objects.filter(author__in=seed_profiles)
        n_books, n_users = seed_books.count(), seed_users.count()
        # Deleting books also deletes their reviews (CASCADE), including real users' reviews of seeded books.
        seed_books.delete()
        seed_profiles.delete()
        # Deleting users also deletes their reviews (CASCADE). Genres are kept: real books may use them.
        seed_users.delete()
        self.stdout.write(self.style.SUCCESS(f"Cleared {n_books} seeded books and {n_users} seeded users."))

    def _seed(self):
        self.stdout.write("Seeding data...")

        author_users = UserFactory.create_batch(20, author=True)
        self.stdout.write(self.style.SUCCESS(f"{len(author_users)} authors created"))

        genres = GenreFactory.create_batch(10)
        self.stdout.write(self.style.SUCCESS(f"{len(genres)} genres ready"))

        books = [
            BookFactory.create(
                genres=random.sample(genres, k=random.randint(1, 3)),
                out_of_stock=random.random() < 0.1,
                author=random.choice(author_users).author_profile,
            )
            for _ in range(100)
        ]
        self.stdout.write(self.style.SUCCESS(f"{len(books)} books created"))

        reader_users = UserFactory.create_batch(50)
        self.stdout.write(self.style.SUCCESS(f"{len(reader_users)} readers created"))

        # each book gets 0-6 reviews from distinct readers
        pairs = [
            (book, reader)
            for book in books
            for reader in random.sample(reader_users, k=random.randint(0, 6))
        ]
        reviews = ReviewFactory.build_batch(
            len(pairs),
            target_book=factory.Iterator([book for book, _ in pairs]),
            reviewer=factory.Iterator([reader for _, reader in pairs]),
        )
        Review.objects.bulk_create(reviews)
        self.stdout.write(self.style.SUCCESS(f"{len(reviews)} reviews created"))

        self.stdout.write(self.style.SUCCESS("Completed successfully"))
