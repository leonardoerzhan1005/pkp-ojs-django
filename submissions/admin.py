from django.contrib import admin

from submissions.models import Author, Galley, Publication, Submission, SubmissionFile


class PublicationInline(admin.StackedInline):
    model = Publication
    extra = 0
    fk_name = "submission"
    fields = ("version", "status", "title", "section", "issue", "date_published")


class FileInline(admin.TabularInline):
    model = SubmissionFile
    extra = 0
    fields = ("file", "file_stage", "genre", "name")


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ("id", "__str__", "journal", "stage_id", "status", "date_submitted")
    list_filter = ("journal", "status", "stage_id")
    inlines = [PublicationInline, FileInline]


class AuthorInline(admin.StackedInline):
    model = Author
    extra = 0


class GalleyInline(admin.TabularInline):
    model = Galley
    extra = 0


@admin.register(Publication)
class PublicationAdmin(admin.ModelAdmin):
    list_display = ("__str__", "submission", "status", "issue", "section")
    list_filter = ("status",)
    inlines = [AuthorInline, GalleyInline]


admin.site.register(SubmissionFile)
