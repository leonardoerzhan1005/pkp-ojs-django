from django.db import models

from core.i18n import localized


class LocalizedMixin:
    """Gives ``obj.loc('field')`` for multilingual JSON fields."""

    def loc(self, field, locale=None):
        return localized(getattr(self, field), locale)


class Site(LocalizedMixin, models.Model):
    """Site-wide settings (OJS `site` + `site_settings`)."""

    title = models.JSONField(default=dict, blank=True)
    intro = models.JSONField(default=dict, blank=True)
    about = models.JSONField(default=dict, blank=True)
    page_footer = models.JSONField(default=dict, blank=True)
    privacy_statement = models.JSONField(default=dict, blank=True)
    contact_name = models.CharField(max_length=255, blank=True)
    contact_email = models.EmailField(blank=True)
    redirect_journal = models.ForeignKey("journals.Journal", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    primary_locale = models.CharField(max_length=14, default="en")
    min_password_length = models.PositiveSmallIntegerField(default=6)

    class Meta:
        verbose_name = "site"

    def __str__(self):
        return self.loc("title") or "Open Journal Systems"

    @classmethod
    def get(cls):
        obj = cls.objects.first()
        if obj is None:
            obj = cls.objects.create(title={"en": "Open Journal Systems"})
        return obj
