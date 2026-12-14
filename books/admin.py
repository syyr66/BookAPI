from django.contrib import admin

from .models import Book, Genre, Review


@admin.register(Genre)
class GenreAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "isbn", "price", "status", "pub_date", "created_at")
    list_filter = ("status", "genres", "pub_date")
    search_fields = ("title", "isbn", "author__name", "author__surname")
    list_select_related = ("author",)
    autocomplete_fields = ("author", "genres")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("target_book", "reviewer", "rating", "created_at")
    list_filter = ("rating", "created_at")
    search_fields = ("target_book__title", "reviewer__username", "comment")
    list_select_related = ("target_book", "reviewer")
    autocomplete_fields = ("target_book", "reviewer")
    readonly_fields = ("created_at", "updated_at")
