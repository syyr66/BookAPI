from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count, Prefetch

from users.models import AuthorProfile, User

from .validators import validate_isbn, validate_pub_date


class Genre(models.Model):
    name = models.CharField(max_length=50, unique=True)
    slug = models.SlugField(max_length=50, unique=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name}"


class BookQuerySet(models.QuerySet):
    def with_ratings(self):
        return self.annotate(avg_rating=Avg("reviews__rating"), reviews_count=Count("reviews", distinct=True))

    def with_author_and_genres(self, *, include_books_count=False):
        qs = self.with_ratings().prefetch_related("genres")

        if include_books_count:
            authors = AuthorProfile.objects.annotate(books_count=Count("books"))

            return qs.prefetch_related(
                Prefetch("author", queryset=authors)
            )

        return qs.select_related("author")
        

class Book(models.Model):
    class StatusChoices(models.TextChoices):
        AVAILABLE = ('available', "Available")
        OUT_OF_STOCK = ('out_of_stock', "Out of stock")
        IN_REPAIR = ('in_repair', "In repair")

    title = models.CharField(max_length=250, db_index=True)
    author = models.ForeignKey(AuthorProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name="books")
    isbn = models.CharField(max_length=13, unique=True, validators=[validate_isbn])
    pub_date = models.DateField(blank=True, null=True, validators=[validate_pub_date])
    price = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal(0))])
    status = models.CharField(max_length=30, choices=StatusChoices, default=StatusChoices.AVAILABLE)
    genres = models.ManyToManyField(Genre, related_name="books", blank=True)
    # The publisher's blurb: the main input for semantic search and recommendations.
    # Full book texts are never stored.
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = BookQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price__gte=0),
                name="book_price_non_negative",
            ),
            # Free books are fine, but only while they are not on sale.
            # BookWriteSerializer.validate() checks the same rule to return a clear 400 first.
            models.CheckConstraint(
                condition=~models.Q(status="available") | models.Q(price__gt=0),
                name="book_available_has_positive_price",
            ),
        ]

    def __str__(self):
        author = self.author if self.author else "Unknown author"
        return f"{self.title} ({author}): {self.get_status_display()}"


class Review(models.Model):
    reviewer = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reviews")
    target_book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="reviews")
    comment = models.TextField()
    rating = models.PositiveSmallIntegerField(validators=[
        MinValueValidator(1),
        MaxValueValidator(5),
    ])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=['reviewer', 'target_book'],
                name='review_unique_per_reviewer_per_target_book',
            ),
            models.CheckConstraint(
                condition=models.Q(rating__gte=1) & models.Q(rating__lte=5),
                name="review_rating_between_1_and_5"
            )
        ]

    def __str__(self):
        return (
            f'"{self.reviewer}" on "{self.target_book.title}"'
            f'{" | " + self.comment[:15] + "..." if self.comment else ""}'
        )