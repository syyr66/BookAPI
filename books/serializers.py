import re

from rest_framework import serializers

from users.serializers import AuthorProfileBriefSerializer, AuthorProfileSerializer

from .models import Book, Genre, Review
from .validators import validate_isbn as check_isbn

DESCRIPTION_MIN_LENGTH = 50
DESCRIPTION_MAX_LENGTH = 2000


class GenreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Genre
        fields = ('name', 'slug')


class BookListSerializer(serializers.ModelSerializer):
    """
        N+1: `genres` and `author` fields without prefetch become a separate request.
    """
    author = AuthorProfileBriefSerializer(read_only=True)
    genres = serializers.SlugRelatedField(
        many=True, 
        slug_field='slug', 
        read_only=True
    )
    avg_rating = serializers.DecimalField(
        max_digits=3,
        decimal_places=1,
        read_only=True,
    )
    reviews_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Book
        fields = (
            'id',
            'title',
            'author',
            'price',
            'status', 
            'genres',
            'avg_rating',
            'reviews_count',
        )
        read_only_fields = fields


class BookDetailSerializer(serializers.ModelSerializer):
    author = AuthorProfileSerializer(read_only=True)
    genres = GenreSerializer(many=True, read_only=True)
    avg_rating = serializers.DecimalField(
        max_digits=3,
        decimal_places=1,
        read_only=True,
    )
    reviews_count = serializers.IntegerField(read_only=True)
    
    class Meta:
        model = Book
        fields = (
            'id', 
            'title',
            'author',
            'isbn',
            'pub_date',
            'price',
            'status',
            'genres',
            'description',
            'avg_rating',
            'reviews_count',
            "created_at",
            "updated_at"
        )
        read_only_fields = fields


class BookWriteSerializer(serializers.ModelSerializer):
    isbn = serializers.CharField(
        max_length=20,
    )
    genres = serializers.SlugRelatedField(
        many=True,
        queryset=Genre.objects.all(),
        slug_field='slug',
        required=False,
    )

    class Meta:
        model = Book
        fields = (
            'id',
            'title',
            'author',
            'isbn',
            'pub_date',
            'price',
            'status',
            'genres',
            'description',
            'created_at',
            'updated_at'
        )
        read_only_fields = ('id', 'created_at', 'updated_at')
        extra_kwargs = {
            'author': {
                'required': True, 
                'allow_null': False
            },
            'title': {
                'error_messages': {
                    'blank': 'Title cannot be an empty string.'
                }
            },
            'price': {
                'error_messages': {
                    'min_value': 'Price cannot be negative.'
                }
            },
            # The model allows a blank blurb (rows created before descriptions existed),
            # but semantic search needs one, so the API requires it.
            'description': {
                'required': True,
                'allow_blank': False
            },
        }

    def validate_title(self, value):
        value = " ".join(value.split())
        if len(value) == 0:
            raise serializers.ValidationError("Title cannot be an empty string.")
        return value

    def validate_description(self, value):
        value = value.strip()
        if not DESCRIPTION_MIN_LENGTH <= len(value) <= DESCRIPTION_MAX_LENGTH:
            raise serializers.ValidationError(
                f"Description must be {DESCRIPTION_MIN_LENGTH}-{DESCRIPTION_MAX_LENGTH} characters long "
                f"(got {len(value)})."
            )
        return value

    def validate_author(self, author):
        is_update = self.instance is not None

        user = self.context["request"].user
        if user.is_staff:
            return author

        author_profile_id = getattr(user, 'author_profile_id', None)
        if author_profile_id is None:
            raise serializers.ValidationError(
                f"Only authors are permitted to {"update" if is_update else "create"} books."
            )

        if is_update:
            # Updating an existing book
            if not self.instance.author:
                raise serializers.ValidationError(
                    "Only staff can update other people's books."
                )
            if author_profile_id != self.instance.author_id:
                raise serializers.ValidationError(
                    "Updating someone's book is not allowed."
                )
            if author.pk != self.instance.author_id:
                raise serializers.ValidationError(
                    "Changing the author of an existing book is not allowed."
                )
        else:
            # Creating a book
            if author_profile_id != author.id:
                raise serializers.ValidationError(
                    "Creating a book on behalf of another author is not allowed."
                )
        return author

    def validate_isbn(self, value):
        value = re.sub(r'[-\s]', '', value)

        # Checksum and length check
        check_isbn(value)
        
        # Uniqueness check
        qs = Book.objects.filter(isbn=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("ISBN must be unique.")
        
        return value

    def _get(self, attrs, field, default=None):
        if field in attrs:
            return attrs[field]
        return getattr(self.instance, field, default)

    def validate(self, attrs):
        errors = []

        # Check available book has price > 0
        price = self._get(attrs, 'price')
        status = self._get(attrs, 'status', Book.StatusChoices.AVAILABLE)

        if status == Book.StatusChoices.AVAILABLE and (price is None or price <= 0):
            errors.append("A book with status == 'available' must have a price greater than 0.")


        # Check pub_date is after author.birth_date
        pub_date = self._get(attrs, 'pub_date')
        author = self._get(attrs, 'author')
        birth_date = getattr(author, 'birth_date', None)

        if pub_date and birth_date and pub_date < birth_date:
            errors.append("Publication date cannot be earlier than the author's birth date.")

        if errors:
            raise serializers.ValidationError(errors)

        return attrs


class TargetBookDefault:
    requires_context = True

    def __call__(self, serializer_field):
        return serializer_field.context['target_book']


class ReviewSerializer(serializers.ModelSerializer):
    reviewer = serializers.HiddenField(
        default=serializers.CreateOnlyDefault(
            serializers.CurrentUserDefault()
        )
    )
    target_book = serializers.HiddenField(
        default=serializers.CreateOnlyDefault(
            TargetBookDefault()
        )
    )
    reviewer_username = serializers.CharField(
        source='reviewer.username',
        read_only=True
    )
    
    class Meta:
        model = Review
        fields = (
            'id',
            'reviewer',
            'reviewer_username',
            'target_book',
            'target_book_id',
            'comment',
            'rating',
            'created_at',
            'updated_at'
        )
        read_only_fields = (
            'target_book_id',
            'created_at',
            'updated_at'
        )
        extra_kwargs = {
            "comment": {
                "min_length": 10,
                "error_messages": {
                    "min_length": "Must be at least 10 characters long."
                }
            },
            "rating": {
                "error_messages": {
                    rule: "Must be between 1 and 5." for rule in ("min_value", "max_value")
                }
            },
        }
        validators = []
        
    def validate(self, attrs):
        if self.instance is not None:
            reviewer = self.instance.reviewer
            target_book = self.instance.target_book
        else:
            reviewer = attrs['reviewer']
            target_book = attrs['target_book']

        # Check reviewer isn't book's author
        if (
            reviewer.author_profile_id is not None and 
            reviewer.author_profile_id == target_book.author_id
        ):
            raise serializers.ValidationError("Authors cannot review their own books.")

        # Uniqueness check for [reviewer, target_book]
        qs = Review.objects.filter(reviewer=reviewer, target_book=target_book)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError({
                "target_book": "Duplicate reviews are not allowed under the same book."
            })

        return attrs