from django.db import models

from core.i18n import translate
from core.models import LocalizedMixin


class Issue(LocalizedMixin, models.Model):
    ACCESS_OPEN, ACCESS_SUBSCRIPTION = 1, 2

    journal = models.ForeignKey("journals.Journal", on_delete=models.CASCADE, related_name="issues")
    volume = models.PositiveIntegerField(null=True, blank=True)
    number = models.CharField(max_length=40, blank=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    title = models.JSONField(default=dict, blank=True)
    description = models.JSONField(default=dict, blank=True)
    show_volume = models.BooleanField(default=True)
    show_number = models.BooleanField(default=True)
    show_year = models.BooleanField(default=True)
    show_title = models.BooleanField(default=True)
    published = models.BooleanField(default=False)
    is_current = models.BooleanField(default=False)
    date_published = models.DateTimeField(null=True, blank=True)
    date_notified = models.DateTimeField(null=True, blank=True)
    last_modified = models.DateTimeField(auto_now=True)
    access_status = models.PositiveSmallIntegerField(default=ACCESS_OPEN, choices=[(1, "Open"), (2, "Subscription")])
    open_access_date = models.DateTimeField(null=True, blank=True)
    url_path = models.SlugField(max_length=64, blank=True)
    cover_image = models.ImageField(upload_to="issues/", blank=True)
    cover_image_alt_text = models.JSONField(default=dict, blank=True)
    doi = models.CharField(max_length=255, blank=True)
    seq = models.IntegerField(default=0, help_text="Custom order in archive (lower first)")

    class Meta:
        ordering = ["-year", "-volume", "-number", "-id"]

    def __str__(self):
        return self.identification()

    @property
    def best_id(self):
        return self.url_path or str(self.pk)

    def identification(self, force=None, locale=None):
        """Port of Issue::getIssueIdentification()."""
        opts = {
            "show_volume": self.show_volume,
            "show_number": self.show_number,
            "show_year": self.show_year,
            "show_title": self.show_title,
        }
        opts.update(force or {})
        parts = []
        title = self.loc("title", locale)
        for opt, val in opts.items():
            if not val:
                continue
            if opt == "show_volume" and self.volume is not None:
                parts.append(f"{translate('issue.vol', locale)} {self.volume}")
            elif opt == "show_number" and self.number:
                parts.append(f"{translate('issue.no', locale)} {self.number}")
            elif opt == "show_year" and self.year:
                parts.append(f"({self.year})" if parts else str(self.year))
            elif opt == "show_title" and title:
                if parts:
                    parts[-1] += ":"
                parts.append(title)
        if not parts:
            return self.identification({"show_volume": True, "show_number": True, "show_year": True}, locale) if not force else ""
        return " ".join(parts)

    def series(self):
        """Port of Issue::getIssueSeries() — identification without the title."""
        if not (self.show_volume or self.show_number or self.show_year):
            return ""
        return self.identification({"show_title": False})

    @property
    def cover_image_url(self):
        return self.cover_image.url if self.cover_image else ""

    @property
    def doi_url(self):
        return f"https://doi.org/{self.doi}" if self.doi else ""


class IssueGalley(LocalizedMixin, models.Model):
    """Full-issue galleys (e.g. complete issue PDF)."""

    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name="galleys")
    label = models.CharField(max_length=255)
    locale = models.CharField(max_length=14, blank=True)
    file = models.FileField(upload_to="issue_galleys/")
    url_path = models.SlugField(max_length=64, blank=True)
    seq = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["seq", "id"]

    @property
    def best_id(self):
        return self.url_path or str(self.pk)

    @property
    def is_pdf(self):
        return self.file.name.lower().endswith(".pdf")

    def __str__(self):
        return self.label
