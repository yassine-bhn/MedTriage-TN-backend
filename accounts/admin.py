"""Admin registration for custom `User`. No PII. No secrets. Not clinical."""

from __future__ import annotations

from django.contrib import admin

from accounts.models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("id", "username", "role", "is_active", "is_staff", "is_superuser")
    list_filter = ("role", "is_active", "is_staff", "is_superuser")
    search_fields = ("username",)
    ordering = ("id",)
    readonly_fields = ("id", "last_login", "date_joined")
    # no `email`; no PII fields; no password display; no raw audio/patient images.
