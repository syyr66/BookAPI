from django.contrib.auth.models import AbstractUser
from django.db import models
from django_countries.fields import CountryField


class AuthorProfile(models.Model):
    name = models.CharField(max_length=50)
    surname = models.CharField(max_length=50)
    birth_date = models.DateField(null=True, blank=True)
    origin_country = CountryField(blank=True)
    quote = models.TextField(blank=True)

    def __str__(self):
        return f"{self.name} {self.surname}"

    class Meta:
        ordering = ['-id']

    
class User(AbstractUser):
    email = models.EmailField(unique=True)
    author_profile = models.OneToOneField(
        AuthorProfile, 
        on_delete=models.SET_NULL,
        related_name="user",
        default=None,
        blank=True,
        null=True,
    )

    @property
    def is_author(self):
        return self.author_profile_id is not None

    def __str__(self):
        return f"{self.username}"

