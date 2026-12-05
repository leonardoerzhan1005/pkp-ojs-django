from django.contrib.auth.models import AbstractUser
from django.db import models

from core.models import LocalizedMixin

# Role ids are kept identical to OJS (lib/pkp/classes/security/Role.php).
ROLE_ID_SITE_ADMIN = 1
ROLE_ID_MANAGER = 16
ROLE_ID_SUB_EDITOR = 17
ROLE_ID_ASSISTANT = 4097
ROLE_ID_REVIEWER = 4096
ROLE_ID_AUTHOR = 65536
ROLE_ID_READER = 1048576
ROLE_ID_SUBSCRIPTION_MANAGER = 2097152

ROLE_CHOICES = [
    (ROLE_ID_MANAGER, "Journal manager / editor"),
    (ROLE_ID_SUB_EDITOR, "Section editor"),
    (ROLE_ID_ASSISTANT, "Assistant (copyeditor, layout, proofreader)"),
    (ROLE_ID_REVIEWER, "Reviewer"),
    (ROLE_ID_AUTHOR, "Author"),
    (ROLE_ID_READER, "Reader"),
    (ROLE_ID_SUBSCRIPTION_MANAGER, "Subscription manager"),
]
EDITORIAL_ROLES = {ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR}


class User(AbstractUser):
    """OJS user. given/family names are multilingual in OJS; here stored per user locale."""

    given_name = models.JSONField(default=dict, blank=True)
    family_name = models.JSONField(default=dict, blank=True)
    preferred_public_name = models.JSONField(default=dict, blank=True)
    affiliation = models.JSONField(default=dict, blank=True)
    biography = models.JSONField(default=dict, blank=True)
    signature = models.JSONField(default=dict, blank=True)
    country = models.CharField(max_length=90, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    mailing_address = models.TextField(blank=True)
    url = models.URLField(blank=True)
    orcid = models.URLField(blank=True)
    interests = models.CharField(max_length=512, blank=True, help_text="Reviewing interests, comma separated")
    locales = models.JSONField(default=list, blank=True)
    must_change_password = models.BooleanField(default=False)
    disabled_reason = models.TextField(blank=True)
    date_last_login = models.DateTimeField(null=True, blank=True)

    def loc(self, field, locale=None):
        return LocalizedMixin.loc(self, field, locale)

    def get_full_name(self):
        from core.i18n import localized

        name = " ".join(x for x in (localized(self.given_name), localized(self.family_name)) if x)
        return name or self.get_username()

    full_name = property(get_full_name)

    def role_ids(self, journal):
        if journal is None:
            return set()
        cache = self.__dict__.setdefault("_role_cache", {})
        if journal.pk not in cache:
            ids = set(
                UserUserGroup.objects.filter(user=self, user_group__journal=journal).values_list("user_group__role_id", flat=True)
            )
            if self.is_superuser:
                ids.add(ROLE_ID_SITE_ADMIN)
                ids.add(ROLE_ID_MANAGER)
            cache[journal.pk] = ids
        return cache[journal.pk]

    def has_role(self, journal, *roles):
        return bool(self.role_ids(journal) & set(roles))

    def is_editor(self, journal):
        return self.has_role(journal, ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR)

    def is_manager(self, journal):
        return self.has_role(journal, ROLE_ID_MANAGER)


class UserGroup(LocalizedMixin, models.Model):
    """OJS user_groups: named roles inside a journal (e.g. "Section editor")."""

    journal = models.ForeignKey("journals.Journal", on_delete=models.CASCADE, related_name="user_groups")
    role_id = models.PositiveIntegerField(choices=ROLE_CHOICES)
    name = models.JSONField(default=dict)
    abbrev = models.JSONField(default=dict, blank=True)
    name_key = models.CharField(max_length=128, blank=True, help_text="OJS locale key used when name is empty")
    is_default = models.BooleanField(default=False)
    show_title = models.BooleanField(default=True)
    permit_self_registration = models.BooleanField(default=False)
    permit_metadata_edit = models.BooleanField(default=False)
    masthead = models.BooleanField(default=False, help_text="Show on editorial masthead")
    stages = models.JSONField(default=list, blank=True, help_text="Workflow stage ids this group may be assigned to")
    seq = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["journal", "seq", "id"]

    def __str__(self):
        return f"{self.display_name} ({self.journal.path})"

    @property
    def display_name(self):
        from core.i18n import translate

        return self.loc("name") or (translate(self.name_key) if self.name_key else str(self.role_id))


class UserUserGroup(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="group_memberships")
    user_group = models.ForeignKey(UserGroup, on_delete=models.CASCADE, related_name="memberships")
    date_start = models.DateField(auto_now_add=True)
    date_end = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = [("user", "user_group")]

    def __str__(self):
        return f"{self.user} → {self.user_group}"
