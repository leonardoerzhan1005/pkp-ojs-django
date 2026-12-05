import os

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.i18n import localized, translate
from core.models import LocalizedMixin

# Constants mirror OJS (PKPSubmission / Application / SubmissionFile).
STATUS_QUEUED = 1
STATUS_PUBLISHED = 3
STATUS_DECLINED = 4
STATUS_SCHEDULED = 5
STATUS_DELETED = 99  # OJS 3.5.0-5+: submission moved to "Deleted" (soft delete)
STATUS_CHOICES = [(STATUS_QUEUED, "Queued"), (STATUS_PUBLISHED, "Published"), (STATUS_DECLINED, "Declined"), (STATUS_SCHEDULED, "Scheduled"), (STATUS_DELETED, "Deleted")]
STATUS_KEYS = {
    STATUS_DELETED: "submission.dashboard.view.deleted",
    STATUS_QUEUED: "submissions.queued",
    STATUS_PUBLISHED: "submission.status.published",
    STATUS_DECLINED: "submission.status.declined",
    STATUS_SCHEDULED: "submission.status.scheduled",
}

STAGE_SUBMISSION = 1
STAGE_INTERNAL_REVIEW = 2
STAGE_EXTERNAL_REVIEW = 3
STAGE_EDITING = 4
STAGE_PRODUCTION = 5
STAGE_CHOICES = [
    (STAGE_SUBMISSION, "Submission"),
    (STAGE_EXTERNAL_REVIEW, "Review"),
    (STAGE_EDITING, "Copyediting"),
    (STAGE_PRODUCTION, "Production"),
]
STAGE_KEYS = {
    STAGE_SUBMISSION: "submission.submission",
    STAGE_INTERNAL_REVIEW: "workflow.review.internalReview",
    STAGE_EXTERNAL_REVIEW: "submission.review",
    STAGE_EDITING: "submission.copyediting",
    STAGE_PRODUCTION: "submission.production",
}

# SubmissionFile::SUBMISSION_FILE_* stages
FILE_SUBMISSION = 2
FILE_NOTE = 3
FILE_REVIEW_FILE = 4
FILE_REVIEW_ATTACHMENT = 5
FILE_FINAL = 6
FILE_COPYEDIT = 9
FILE_PROOF = 10
FILE_PRODUCTION_READY = 11
FILE_ATTACHMENT = 13
FILE_REVIEW_REVISION = 15
FILE_DEPENDENT = 17
FILE_QUERY = 18
FILE_STAGE_CHOICES = [
    (FILE_SUBMISSION, "Submission files"),
    (FILE_REVIEW_FILE, "Review files"),
    (FILE_REVIEW_ATTACHMENT, "Reviewer attachments"),
    (FILE_REVIEW_REVISION, "Revisions"),
    (FILE_FINAL, "Draft files (final)"),
    (FILE_COPYEDIT, "Copyedited"),
    (FILE_PRODUCTION_READY, "Production ready"),
    (FILE_PROOF, "Proof (galley files)"),
    (FILE_ATTACHMENT, "Attachment"),
    (FILE_QUERY, "Discussion file"),
    (FILE_DEPENDENT, "Dependent"),
]

ACCESS_OPEN = 1
ACCESS_ISSUE_DEFAULT = 0
AUTHOR_TOC_DEFAULT, AUTHOR_TOC_HIDE, AUTHOR_TOC_SHOW = 0, 1, 2


class Submission(models.Model):
    journal = models.ForeignKey("journals.Journal", on_delete=models.CASCADE, related_name="submissions")
    current_publication = models.ForeignKey("Publication", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    submitter = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="submitted")
    locale = models.CharField(max_length=14, default="en")
    stage_id = models.PositiveSmallIntegerField(default=STAGE_SUBMISSION, choices=STAGE_CHOICES)
    status = models.PositiveSmallIntegerField(default=STATUS_QUEUED, choices=STATUS_CHOICES)
    submission_progress = models.CharField(max_length=32, blank=True, default="start", help_text="Wizard step; empty when submitted")
    date_submitted = models.DateTimeField(null=True, blank=True)
    date_last_activity = models.DateTimeField(default=timezone.now)
    last_modified = models.DateTimeField(auto_now=True)
    comments_for_editor = models.TextField(blank=True)
    work_type = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-date_last_activity", "-id"]

    def __str__(self):
        pub = self.current_publication
        return f"#{self.pk} {pub.full_title() if pub else ''}"

    @property
    def is_incomplete(self):
        return bool(self.submission_progress)

    @property
    def best_id(self):
        pub = self.current_publication
        return (pub.url_path if pub and pub.url_path else None) or str(self.pk)

    def status_label(self):
        if self.is_incomplete:
            return translate("submissions.incomplete")
        return translate(STATUS_KEYS.get(self.status, "submissions.queued"))

    def stage_label(self):
        return translate(STAGE_KEYS.get(self.stage_id, "submission.submission"))

    def published_publications(self):
        return self.publications.filter(status=STATUS_PUBLISHED).order_by("version")

    def touch(self):
        self.date_last_activity = timezone.now()
        self.save(update_fields=["date_last_activity", "last_modified"])


class Publication(LocalizedMixin, models.Model):
    """A version of the submission's metadata (OJS `publications`)."""

    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="publications")
    version = models.PositiveSmallIntegerField(default=1)
    status = models.PositiveSmallIntegerField(default=STATUS_QUEUED, choices=STATUS_CHOICES)
    section = models.ForeignKey("journals.Section", null=True, blank=True, on_delete=models.SET_NULL, related_name="publications")
    issue = models.ForeignKey("issues.Issue", null=True, blank=True, on_delete=models.SET_NULL, related_name="publications")
    primary_contact = models.ForeignKey("Author", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    categories = models.ManyToManyField("journals.Category", blank=True, related_name="publications")

    prefix = models.JSONField(default=dict, blank=True)
    title = models.JSONField(default=dict, blank=True)
    subtitle = models.JSONField(default=dict, blank=True)
    abstract = models.JSONField(default=dict, blank=True)
    keywords = models.JSONField(default=dict, blank=True, help_text='{"en": ["kw1", "kw2"]}')
    subjects = models.JSONField(default=dict, blank=True)
    disciplines = models.JSONField(default=dict, blank=True)
    coverage = models.JSONField(default=dict, blank=True)
    rights = models.JSONField(default=dict, blank=True)
    source = models.JSONField(default=dict, blank=True)
    type = models.JSONField(default=dict, blank=True)
    data_availability = models.JSONField(default=dict, blank=True)
    copyright_holder = models.JSONField(default=dict, blank=True)
    cover_image = models.ImageField(upload_to="publications/", blank=True)
    cover_image_alt_text = models.JSONField(default=dict, blank=True)

    citations_raw = models.TextField(blank=True)
    pages = models.CharField(max_length=64, blank=True)
    url_path = models.SlugField(max_length=64, blank=True)
    date_published = models.DateField(null=True, blank=True)
    access_status = models.PositiveSmallIntegerField(default=ACCESS_ISSUE_DEFAULT)
    license_url = models.URLField(blank=True)
    copyright_year = models.PositiveSmallIntegerField(null=True, blank=True)
    hide_author = models.PositiveSmallIntegerField(default=AUTHOR_TOC_DEFAULT)
    seq = models.IntegerField(default=0, help_text="Order inside the issue section")
    doi = models.CharField(max_length=255, blank=True)
    last_modified = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["submission", "version"]
        unique_together = [("submission", "version")]

    def __str__(self):
        return f"{self.full_title()} (v{self.version})"

    def localized_title(self, locale=None):
        prefix = localized(self.prefix, locale)
        title = localized(self.title, locale)
        return f"{prefix} {title}".strip()

    def full_title(self, locale=None):
        title = self.localized_title(locale)
        sub = localized(self.subtitle, locale)
        return f"{title}: {sub}" if sub else title

    def localized_keywords(self, locale=None):
        kws = localized(self.keywords, locale)
        return kws if isinstance(kws, list) else [k.strip() for k in str(kws).split(",") if k.strip()]

    def author_list(self):
        return list(self.authors.all())

    def author_string(self):
        return ", ".join(a.full_name for a in self.authors.all() if a.include_in_browse)

    def short_author_string(self):
        authors = [a for a in self.authors.all() if a.include_in_browse]
        if not authors:
            return ""
        name = authors[0].loc("family_name") or authors[0].full_name
        return f"{name} {translate('submission.shortAuthor.etAl')}" if len(authors) > 1 else name

    @property
    def doi_url(self):
        return f"https://doi.org/{self.doi}" if self.doi else ""

    @property
    def cover_image_url(self):
        return self.cover_image.url if self.cover_image else ""

    def citations(self):
        return [c.strip() for c in self.citations_raw.splitlines() if c.strip()]


class Author(LocalizedMixin, models.Model):
    publication = models.ForeignKey(Publication, on_delete=models.CASCADE, related_name="authors")
    user_group = models.ForeignKey("accounts.UserGroup", null=True, blank=True, on_delete=models.SET_NULL)
    email = models.EmailField()
    given_name = models.JSONField(default=dict)
    family_name = models.JSONField(default=dict, blank=True)
    preferred_public_name = models.JSONField(default=dict, blank=True)
    affiliation = models.JSONField(default=dict, blank=True)
    biography = models.JSONField(default=dict, blank=True)
    country = models.CharField(max_length=90, blank=True)
    orcid = models.URLField(blank=True)
    url = models.URLField(blank=True)
    include_in_browse = models.BooleanField(default=True)
    seq = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["seq", "id"]

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        pref = self.loc("preferred_public_name")
        if pref:
            return pref
        return " ".join(x for x in (self.loc("given_name"), self.loc("family_name")) if x)

    def affiliations(self):
        aff = self.loc("affiliation")
        return [a.strip() for a in aff.split(";") if a.strip()] if aff else []

    @property
    def orcid_display(self):
        return self.orcid.rstrip("/").rsplit("/", 1)[-1] if self.orcid else ""


def submission_file_path(instance, filename):
    return os.path.join("journals", str(instance.submission.journal_id), "articles", str(instance.submission_id), filename)


class SubmissionFile(LocalizedMixin, models.Model):
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to=submission_file_path)
    file_stage = models.PositiveSmallIntegerField(choices=FILE_STAGE_CHOICES, default=FILE_SUBMISSION)
    genre = models.ForeignKey("journals.Genre", null=True, blank=True, on_delete=models.SET_NULL)
    name = models.JSONField(default=dict)
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    source_file = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="revisions")
    review_round = models.ForeignKey("workflow.ReviewRound", null=True, blank=True, on_delete=models.SET_NULL, related_name="files")
    review_assignment = models.ForeignKey("workflow.ReviewAssignment", null=True, blank=True, on_delete=models.CASCADE, related_name="files")
    query_note = models.ForeignKey("workflow.QueryNote", null=True, blank=True, on_delete=models.CASCADE, related_name="files")
    viewable = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return self.loc("name") or os.path.basename(self.file.name)

    @property
    def filename(self):
        return os.path.basename(self.file.name)

    @property
    def extension(self):
        return os.path.splitext(self.file.name)[1].lstrip(".").lower()

    @property
    def mimetype(self):
        import mimetypes

        return mimetypes.guess_type(self.file.name)[0] or "application/octet-stream"


class Galley(LocalizedMixin, models.Model):
    """Representation of a publication for readers (PDF, HTML ...)."""

    publication = models.ForeignKey(Publication, on_delete=models.CASCADE, related_name="galleys")
    label = models.CharField(max_length=255)
    locale = models.CharField(max_length=14, blank=True)
    submission_file = models.ForeignKey(SubmissionFile, null=True, blank=True, on_delete=models.SET_NULL, related_name="galleys")
    url_remote = models.URLField(blank=True)
    url_path = models.SlugField(max_length=64, blank=True)
    is_approved = models.BooleanField(default=True)
    seq = models.PositiveSmallIntegerField(default=0)
    doi = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["seq", "id"]

    def __str__(self):
        return self.label

    @property
    def best_id(self):
        return self.url_path or str(self.pk)

    @property
    def is_pdf(self):
        f = self.submission_file
        return bool(f and f.extension == "pdf")

    @property
    def is_html(self):
        f = self.submission_file
        return bool(f and f.extension in ("html", "htm"))

    @property
    def is_supplementary(self):
        f = self.submission_file
        return bool(f and f.genre and f.genre.supplementary)
