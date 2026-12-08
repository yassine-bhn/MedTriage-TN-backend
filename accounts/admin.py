"""Admin registration for custom `User`. No PII. No secrets. Not clinical."""

from __future__ import annotations

from django.contrib import admin

from accounts.models import DoctorProfile, PatientProfile, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("id", "username", "role", "is_active", "is_staff", "is_superuser")
    list_filter = ("role", "is_active", "is_staff", "is_superuser")
    search_fields = ("username",)
    ordering = ("id",)
    readonly_fields = ("id", "last_login", "date_joined")
    # no `email`; no PII fields; no password display; no raw audio/patient images.


@admin.register(PatientProfile)
class PatientProfileAdmin(admin.ModelAdmin):
    list_display = ("patient_id", "display_label", "preferred_locale", "wilaya", "is_active")
    list_filter = ("preferred_locale", "wilaya", "is_active")
    search_fields = ("display_label", "user__username")
    ordering = ("id",)
    readonly_fields = ("id", "patient_id", "created_at", "updated_at")


@admin.register(DoctorProfile)
class DoctorProfileAdmin(admin.ModelAdmin):
    list_display = ("doctor_id", "display_label", "specialty", "wilaya", "available", "is_active")
    list_filter = ("specialty", "wilaya", "available", "is_active")
    search_fields = ("display_label", "specialty", "clinic", "user__username")
    ordering = ("id",)
    readonly_fields = ("id", "doctor_id", "created_at", "updated_at")
