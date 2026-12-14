import json
import random
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.utils import IntegrityError

from books.models import Book, Genre, Review
from users.models import AuthorProfile, User

CATALOGUE_PATH = Path(__file__).resolve().parents[2] / "demo_data" / "seed_catalogue.json"

# Seeded users are recognised by this email domain, so --clear never touches real accounts.
# example.com subdomains are reserved (RFC 2606): no real address can match.
SEED_EMAIL_DOMAIN = "seed.example.com"

READERS = 40  # casual readers with random reviews
MAX_REVIEWS_PER_BOOK = 5
TASTE_LOVED_REVIEWS = 6  # per taste reader: books in loved genres, rated 4-5
TASTE_DISLIKED_REVIEWS = 3  # per taste reader: books in disliked genres, rated 1-2
OUT_OF_STOCK_SHARE = 0.1


def demo_isbn(n: int) -> str:
    """A valid ISBN-13 (correct checksum) that is stable for the n-th catalogue entry."""
    body = f"97800{n:07d}"
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


class Command(BaseCommand):
    help = (
        "Seed a demo catalogue of public-domain classics with realistic blurbs (for semantic search and "
        "recommendations), plus readers and reviews. Some readers have clear tastes (e.g. fantasy_fan). "
        "Seeded users get unusable passwords. Outside DEBUG it requires --allow-prod. "
        "--clear only ever deletes seeded rows."
    )

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="Delete previously seeded data before seeding.")
        parser.add_argument("--clear-only", action="store_true", help="Delete previously seeded data and exit.")
        parser.add_argument("--seed", type=int, help="Random seed, for reproducible reviews and stock status.")
        parser.add_argument(
            "--allow-prod",
            action="store_true",
            help="Allow running with DEBUG=False (e.g. to seed a demo deployment).",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["allow_prod"]:
            raise CommandError("DEBUG is off. Re-run with --allow-prod to seed this database on purpose.")

        self.rng = random.Random(options["seed"])

        try:
            # One transaction: a failed seed never leaves the database cleared but empty.
            with transaction.atomic():
                if options["clear"] or options["clear_only"]:
                    self._clear()
                if options["clear_only"]:
                    return
                if seed_users().exists():
                    raise CommandError("Seed data is already present. Re-run with --clear to replace it.")
                self._seed(load_catalogue())
        except IntegrityError as e:
            # e.g. a demo ISBN that collides with a real book already in the database
            raise CommandError(f"Seeding failed and was rolled back ({e}).") from e

    def _clear(self):
        self.stdout.write("Clearing seed data...")
        users = seed_users()
        profiles = AuthorProfile.objects.filter(user__in=users)
        books = Book.objects.filter(author__in=profiles)
        n_books, n_users = books.count(), users.count()
        # Deleting books also deletes their reviews (CASCADE), including real users' reviews of seeded books.
        books.delete()
        profiles.delete()
        # Deleting users also deletes their reviews (CASCADE). Genres are kept: real books may use them.
        users.delete()
        self.stdout.write(self.style.SUCCESS(f"Cleared {n_books} seeded books and {n_users} seeded users."))

    def _seed(self, catalogue):
        self.stdout.write("Seeding data...")

        genres = {
            g["slug"]: Genre.objects.get_or_create(slug=g["slug"], defaults={"name": g["name"]})[0]
            for g in catalogue["genres"]
        }
        self._ok(f"{len(genres)} genres ready")

        profiles = self._create_authors(catalogue["authors"])
        self._ok(f"{len(profiles)} authors created")

        books = self._create_books(catalogue["books"], profiles, genres)
        self._ok(f"{len(books)} books created")

        readers = create_users([f"reader{i}" for i in range(1, READERS + 1)])
        tastes = catalogue["taste_readers"]
        taste_readers = create_users([t["username"] for t in tastes])
        self._ok(f"{len(readers) + len(taste_readers)} readers created ({len(taste_readers)} with clear tastes)")

        comments = catalogue["review_comments"]
        reviews = self._taste_reviews(books, zip(taste_readers, tastes, strict=True), comments)
        reviews += self._random_reviews(books, readers, comments)
        Review.objects.bulk_create(reviews)
        self._ok(f"{len(reviews)} reviews created")

        self._ok("Completed successfully")

    def _create_authors(self, authors):
        """One AuthorProfile per catalogue author, each linked to a seeded user (that is how --clear finds them)."""
        keys = list(authors)
        profiles = AuthorProfile.objects.bulk_create(
            AuthorProfile(
                name=a["name"],
                surname=a["surname"],
                origin_country=a["country"],
                birth_date=date.fromisoformat(a["birth_date"]) if a["birth_date"] else None,
            )
            for a in authors.values()
        )
        create_users([f"author_{key}" for key in keys], author_profiles=profiles)
        return dict(zip(keys, profiles, strict=True))

    def _create_books(self, entries, profiles, genres):
        books = Book.objects.bulk_create(
            Book(
                title=entry["title"],
                author=profiles[entry["author"]],
                isbn=demo_isbn(n),
                pub_date=date(entry["year"], 1, 1),
                price=Decimal(entry["price"]),
                status=(
                    Book.StatusChoices.OUT_OF_STOCK
                    if self.rng.random() < OUT_OF_STOCK_SHARE
                    else Book.StatusChoices.AVAILABLE
                ),
                description=entry["description"],
            )
            for n, entry in enumerate(entries, start=1)
        )
        Book.genres.through.objects.bulk_create(
            Book.genres.through(book=book, genre=genres[slug])
            for book, entry in zip(books, entries, strict=True)
            for slug in entry["genres"]
        )
        # remembered for picking books by genre without extra queries
        self.book_genres = {book.pk: set(entry["genres"]) for book, entry in zip(books, entries, strict=True)}
        return books

    def _taste_reviews(self, books, readers_with_tastes, comments):
        """Readers with unmistakable tastes, so recommendations can be checked by eye."""
        reviews = []
        for reader, taste in readers_with_tastes:
            loves, dislikes = set(taste["loves"]), set(taste["dislikes"])
            # books that clearly belong to one side only
            loved = [b for b in books if self.book_genres[b.pk] & loves and not self.book_genres[b.pk] & dislikes]
            disliked = [b for b in books if self.book_genres[b.pk] & dislikes and not self.book_genres[b.pk] & loves]
            picks = [(b, self.rng.choice((4, 5))) for b in self._sample(loved, TASTE_LOVED_REVIEWS)]
            picks += [(b, self.rng.choice((1, 2))) for b in self._sample(disliked, TASTE_DISLIKED_REVIEWS)]
            reviews += [self._review(reader, book, rating, comments) for book, rating in picks]
        return reviews

    def _random_reviews(self, books, readers, comments):
        """Casual readers: each book has its own 'quality', so ratings and top-rated lists look plausible."""
        reviews = []
        for book in books:
            quality = self.rng.uniform(2.8, 4.8)
            for reader in self._sample(readers, self.rng.randint(0, MAX_REVIEWS_PER_BOOK)):
                rating = min(5, max(1, round(self.rng.gauss(quality, 0.8))))
                reviews.append(self._review(reader, book, rating, comments))
        return reviews

    def _review(self, reader, book, rating, comments):
        return Review(reviewer=reader, target_book=book, rating=rating, comment=self.rng.choice(comments[str(rating)]))

    def _sample(self, items, k):
        return self.rng.sample(items, k=min(k, len(items)))

    def _ok(self, message):
        self.stdout.write(self.style.SUCCESS(message))


def load_catalogue():
    try:
        with CATALOGUE_PATH.open(encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise CommandError(f"Cannot read the demo catalogue at {CATALOGUE_PATH}: {e}") from e


def seed_users():
    return User.objects.filter(email__endswith=f"@{SEED_EMAIL_DOMAIN}")


def create_users(usernames, author_profiles=None):
    """Seeded users with unusable passwords: nobody can log in as them, so they are safe on a demo deployment."""
    profiles = author_profiles or [None] * len(usernames)
    return User.objects.bulk_create(
        User(
            username=username,
            email=f"{username}@{SEED_EMAIL_DOMAIN}",
            password=make_password(None),  # unusable; also skips hashing, so it is fast
            author_profile=profile,
        )
        for username, profile in zip(usernames, profiles, strict=True)
    )
