from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import AuthorProfile, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "is_author", "is_staff", "is_active")
    list_filter = BaseUserAdmin.list_filter + ("author_profile__origin_country",)
    search_fields = ("username", "email", "first_name", "last_name")
    autocomplete_fields = ("author_profile",)
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Author", {"fields": ("author_profile",)}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        (None, {"fields": ("email",)}),
    )

    @admin.display(boolean=True, description="Author")
    def is_author(self, obj):
        return obj.is_author


@admin.register(AuthorProfile)
class AuthorProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "surname", "origin_country")
    list_filter = ("origin_country",)
    search_fields = ("name", "surname")
