from django.db import models

from core.models import LocalizedMixin

PUBLISHING_MODE_OPEN = 0
PUBLISHING_MODE_SUBSCRIPTION = 1
PUBLISHING_MODE_NONE = 2


class Journal(LocalizedMixin, models.Model):
    """OJS `journals` + `journal_settings` (the "context")."""

    path = models.SlugField(max_length=32, unique=True)
    enabled = models.BooleanField(default=True)
    seq = models.PositiveSmallIntegerField(default=0)
    primary_locale = models.CharField(max_length=14, default="en")
    supported_locales = models.JSONField(default=list, blank=True)

    name = models.JSONField(default=dict)
    acronym = models.JSONField(default=dict, blank=True)
    abbreviation = models.JSONField(default=dict, blank=True)
    description = models.JSONField(default=dict, blank=True)
    about = models.JSONField(default=dict, blank=True)
    editorial_team = models.JSONField(default=dict, blank=True)
    author_guidelines = models.JSONField(default=dict, blank=True)
    submission_checklist = models.JSONField(default=dict, blank=True, help_text="HTML list shown in the submission wizard")
    copyright_notice = models.JSONField(default=dict, blank=True)
    privacy_statement = models.JSONField(default=dict, blank=True)
    review_guidelines = models.JSONField(default=dict, blank=True)
    competing_interests = models.JSONField(default=dict, blank=True)
    license_terms = models.JSONField(default=dict, blank=True)
    page_footer = models.JSONField(default=dict, blank=True)
    additional_home_content = models.JSONField(default=dict, blank=True)
    open_access_policy = models.JSONField(default=dict, blank=True)

    online_issn = models.CharField(max_length=16, blank=True)
    print_issn = models.CharField(max_length=16, blank=True)
    publisher_institution = models.CharField(max_length=255, blank=True)

    contact_name = models.CharField(max_length=255, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=64, blank=True)
    contact_affiliation = models.JSONField(default=dict, blank=True)
    mailing_address = models.TextField(blank=True)
    support_name = models.CharField(max_length=255, blank=True)
    support_email = models.EmailField(blank=True)

    publishing_mode = models.PositiveSmallIntegerField(
        default=PUBLISHING_MODE_OPEN,
        choices=[(PUBLISHING_MODE_OPEN, "Open access"), (PUBLISHING_MODE_SUBSCRIPTION, "Subscription"), (PUBLISHING_MODE_NONE, "No publishing")],
    )
    license_url = models.URLField(blank=True)
    copyright_holder_type = models.CharField(max_length=16, default="author", choices=[("author", "Author"), ("context", "Journal"), ("other", "Other")])
    copyright_year_basis = models.CharField(max_length=16, default="issue", choices=[("issue", "Issue"), ("submission", "Submission")])

    homepage_image = models.ImageField(upload_to="journals/", blank=True)
    page_header_logo = models.ImageField(upload_to="journals/", blank=True)
    show_description_on_index = models.BooleanField(default=True, help_text="Theme option showDescriptionInJournalIndex")
    base_colour = models.CharField(max_length=7, default="#1E6292")
    enable_announcements = models.BooleanField(default=True)
    num_announcements_homepage = models.PositiveSmallIntegerField(default=3)
    items_per_page = models.PositiveSmallIntegerField(default=25)
    num_weeks_per_review = models.PositiveSmallIntegerField(default=4)
    num_weeks_per_response = models.PositiveSmallIntegerField(default=1)
    default_review_mode = models.PositiveSmallIntegerField(default=2, choices=[(1, "Anonymous reviewer"), (2, "Anonymous reviewer and author"), (3, "Open")])
    disable_user_reg = models.BooleanField(default=False)
    enable_dois = models.BooleanField(default=False)
    doi_prefix = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["seq", "id"]

    def __str__(self):
        return self.loc("name") or self.path

    @property
    def localized_name(self):
        return self.loc("name")


class Section(LocalizedMixin, models.Model):
    """Journal sections (Articles, Reviews, ...)."""

    journal = models.ForeignKey(Journal, on_delete=models.CASCADE, related_name="sections")
    title = models.JSONField(default=dict)
    abbrev = models.JSONField(default=dict, blank=True)
    policy = models.JSONField(default=dict, blank=True)
    identify_type = models.JSONField(default=dict, blank=True)
    seq = models.PositiveSmallIntegerField(default=0)
    editor_restricted = models.BooleanField(default=False, help_text="Only editors can submit")
    meta_indexed = models.BooleanField(default=True)
    meta_reviewed = models.BooleanField(default=True, help_text="Peer reviewed")
    abstracts_not_required = models.BooleanField(default=False)
    hide_title = models.BooleanField(default=False)
    hide_author = models.BooleanField(default=False)
    is_inactive = models.BooleanField(default=False)
    abstract_word_count = models.PositiveIntegerField(default=0)
    editors = models.ManyToManyField("accounts.User", blank=True, related_name="edited_sections")

    class Meta:
        ordering = ["journal", "seq", "id"]

    def __str__(self):
        return self.loc("title")


class Category(LocalizedMixin, models.Model):
    journal = models.ForeignKey(Journal, on_delete=models.CASCADE, related_name="categories")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    path = models.SlugField(max_length=255)
    title = models.JSONField(default=dict)
    description = models.JSONField(default=dict, blank=True)
    seq = models.PositiveSmallIntegerField(default=0)
    image = models.ImageField(upload_to="categories/", blank=True)

    class Meta:
        ordering = ["journal", "seq", "id"]
        unique_together = [("journal", "path")]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.loc("title")


class Genre(LocalizedMixin, models.Model):
    """File components ("Article Text", "Data Set", ...)."""

    CATEGORY_DOCUMENT, CATEGORY_ARTWORK, CATEGORY_SUPPLEMENTARY = 1, 2, 3
    journal = models.ForeignKey(Journal, on_delete=models.CASCADE, related_name="genres")
    name = models.JSONField(default=dict)
    entry_key = models.CharField(max_length=30, blank=True)
    category = models.PositiveSmallIntegerField(default=1, choices=[(1, "Document"), (2, "Artwork"), (3, "Supplementary")])
    dependent = models.BooleanField(default=False)
    supplementary = models.BooleanField(default=False)
    required = models.BooleanField(default=False)
    enabled = models.BooleanField(default=True)
    seq = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["journal", "seq", "id"]

    def __str__(self):
        return self.loc("name")


class Announcement(LocalizedMixin, models.Model):
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.CASCADE, related_name="announcements")
    title = models.JSONField(default=dict)
    description_short = models.JSONField(default=dict, blank=True)
    description = models.JSONField(default=dict, blank=True)
    date_posted = models.DateTimeField(auto_now_add=True)
    date_expire = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-date_posted", "-id"]

    def __str__(self):
        return self.loc("title")


class StaticPage(LocalizedMixin, models.Model):
    """Simple custom pages (OJS staticPages plugin / navigation menu custom pages)."""

    journal = models.ForeignKey(Journal, on_delete=models.CASCADE, related_name="static_pages")
    path = models.SlugField(max_length=255)
    title = models.JSONField(default=dict)
    content = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = [("journal", "path")]

    def __str__(self):
        return self.loc("title")
