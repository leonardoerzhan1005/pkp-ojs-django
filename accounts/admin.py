from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from accounts.models import User, UserGroup, UserUserGroup


class MembershipInline(admin.TabularInline):
    model = UserUserGroup
    extra = 0


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    inlines = [MembershipInline]
    list_display = ("username", "email", "full_name", "is_superuser", "last_login")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("OJS profile", {"fields": ("given_name", "family_name", "affiliation", "country", "orcid", "url", "phone", "biography", "interests", "locales")}),
    )


@admin.register(UserGroup)
class UserGroupAdmin(admin.ModelAdmin):
    list_display = ("display_name", "journal", "role_id", "permit_self_registration", "masthead")
    list_filter = ("journal", "role_id")
