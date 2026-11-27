from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from decimal import Decimal
from users.models import AuthorProfile, User
from .validators import validate_isbn, validate_pub_date

class Book(models.Model):
    class StatusChoices(models.TextChoices):
        AVAILABLE = ('available', "Available")
        OUT_OF_STOCK = ('out_of_stock', "Out of stock")
        IN_REPAIR = ('in_repair', "In repair")

    title = models.CharField(max_length=250)
    author = models.ForeignKey(AuthorProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name="books")
    isbn = models.CharField(max_length=13, unique=True, validators=[validate_isbn])
    pub_date = models.DateField(blank=True, null=True, validators=[validate_pub_date])
    price = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    status = models.CharField(max_length=30, choices=StatusChoices, default=StatusChoices.AVAILABLE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "id"]

    def __str__(self):
        author = self.author if self.author else "Unknown author"
        return f"{self.title} ({author}): {self.get_status_display()}"


class Review(models.Model):
    reviewer = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reviews")
    target_book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="reviews")
    comment = models.TextField()
    rating = models.DecimalField(max_digits=3, decimal_places=2, validators=[
        MinValueValidator(Decimal("0.00")),
        MaxValueValidator(Decimal("5.00")),
    ])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['reviewer', 'target_book'],
                name='unique_review_per_reviewer_per_target_book',
            )
        ]

    def __str__(self):
        return (
            f'"{self.reviewer}" on "{self.target_book.title}"'
            f'{" | " + self.comment[:6] + "..." if self.comment else ""}'
        )