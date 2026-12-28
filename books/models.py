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

    def visible_to(self, user):
        """Published and archived books plus user's own drafts. Staff see everything."""
        if user.is_staff:
            return self
        
        statuses = self.model.StatusChoices
        visible = models.Q(status__in=(statuses.PUBLISHED, statuses.ARCHIVED))

        if author_id := getattr(user, 'author_profile_id', None):
            drafts = models.Q(author_id=author_id, status=statuses.DRAFT)
            return self.filter(visible | drafts)
        
        return self.filter(visible)

    def with_author_and_genres(self, *, include_books_count=False):
        qs = self.with_ratings().prefetch_related("genres")
        statuses = Book.StatusChoices

        if include_books_count:
            authors = AuthorProfile.objects.annotate(
                books_count=Count("books", filter=models.Q(
                    books__status__in=[statuses.PUBLISHED, statuses.ARCHIVED]
                ))
            )

            return qs.prefetch_related(
                Prefetch("author", queryset=authors)
            )

        return qs.select_related("author")
        

class Book(models.Model):
    class StatusChoices(models.TextChoices):
        DRAFT = ('draft', "Draft")
        PUBLISHED = ('published', "Published")
        ARCHIVED = ('archived', "Archived")

    title = models.CharField(max_length=250, db_index=True)
    author = models.ForeignKey(AuthorProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name="books")
    isbn = models.CharField(max_length=13, unique=True, validators=[validate_isbn])
    pub_date = models.DateField(blank=True, null=True, validators=[validate_pub_date])
    status = models.CharField(max_length=30, choices=StatusChoices, default=StatusChoices.DRAFT)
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
                condition=models.Q(status__in=('draft', 'published', 'archived')),
                name="check_book_status_is_valid_choice"
            )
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