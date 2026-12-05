from django.contrib import admin

from journals.models import Announcement, Category, Genre, Journal, Section, StaticPage


class SectionInline(admin.TabularInline):
    model = Section
    extra = 0
    fields = ("title", "abbrev", "seq", "meta_reviewed", "editor_restricted", "is_inactive")


@admin.register(Journal)
class JournalAdmin(admin.ModelAdmin):
    list_display = ("__str__", "path", "enabled", "publishing_mode")
    inlines = [SectionInline]


admin.site.register(Section)
admin.site.register(Category)
admin.site.register(Genre)
admin.site.register(Announcement)
admin.site.register(StaticPage)
