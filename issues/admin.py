from django.contrib import admin

from issues.models import Issue, IssueGalley


class GalleyInline(admin.TabularInline):
    model = IssueGalley
    extra = 0


@admin.register(Issue)
class IssueAdmin(admin.ModelAdmin):
    list_display = ("__str__", "journal", "published", "is_current", "date_published")
    list_filter = ("journal", "published")
    inlines = [GalleyInline]
