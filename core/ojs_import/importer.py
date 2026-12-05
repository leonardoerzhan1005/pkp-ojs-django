"""Import one OJS 3.x journal from a mysqldump into the Django models.

Usage: see core/management/commands/import_ojs.py.

OJS keeps most fields in *_settings tables (object_id, locale, setting_name, value).
The port stores them in model fields, multilingual ones as JSON {locale: value}.
The setting name is the camelCase of the field name (author_guidelines ->
authorGuidelines), so most fields are copied by a generic `apply_settings()`.
"""
import datetime
import json
import os
import re
from collections import defaultdict

from django.core.files import File
from django.db import models, transaction
from django.utils import timezone

from accounts.models import ROLE_ID_AUTHOR, ROLE_ID_SITE_ADMIN, User, UserGroup, UserUserGroup
from issues.models import Issue, IssueGalley
from journals.models import Announcement, Genre, Journal, Section
from submissions import models as sm
from workflow import models as wm

from .dumpreader import DumpReader

# OJS Application::ASSOC_TYPE_*
ASSOC_JOURNAL = 0x100
ASSOC_REVIEW_ASSIGNMENT = 0x205
ASSOC_NOTE = 0x208
ASSOC_REVIEW_ROUND = 0x20B
ASSOC_SECTION = 0x212
ASSOC_SUBMISSION = 0x100009
ASSOC_QUERY = 0x10000A
ASSOC_PUBLICATION = 0x10000C
COMMENT_TYPE_PEER_REVIEW = 1

KEEP_REGION = {"pt_BR", "pt_PT", "fr_CA", "zh_CN", "zh_TW", "zh_Hant", "zh_Hans", "es_MX"}

TABLES = {
    "site", "site_settings", "journals", "journal_settings", "plugin_settings",
    "users", "user_settings", "user_groups", "user_group_settings", "user_group_stage", "user_user_groups",
    "user_interests", "controlled_vocabs", "controlled_vocab_entries", "controlled_vocab_entry_settings",
    "sections", "section_settings", "subeditor_submission_group", "genres", "genre_settings",
    "issues", "issue_settings", "custom_issue_orders", "issue_galleys", "issue_files",
    "submissions", "publications", "publication_settings", "authors", "author_settings",
    "author_affiliations", "author_affiliation_settings", "citations",
    "files", "submission_files", "submission_file_settings", "review_round_files",
    "publication_galleys", "dois", "stage_assignments", "review_rounds", "review_assignments",
    "submission_comments", "edit_decisions", "queries", "notes", "query_participants",
    "announcements", "announcement_settings",
}


def norm_locale(loc):
    if not loc:
        return ""
    if loc in KEEP_REGION:
        return loc
    return loc.split("_")[0].split("@")[0]


def camel(name):
    head, *rest = name.split("_")
    return head + "".join(p[:1].upper() + p[1:] for p in rest)


def parse_dt(value):
    if not value or str(value).startswith("0000"):
        return None
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    return None


class OJSImporter:
    def __init__(self, dump, files_dir=None, public_dir=None, journal_path=None, replace=False, stdout=None):
        self.dump_path = dump
        self.files_dir = files_dir
        self.public_dir = public_dir
        self.journal_path = journal_path
        self.replace = replace
        self.out = stdout
        self.tz = timezone.get_default_timezone()
        self.stats = defaultdict(int)
        self.missing_files = 0
        # old OJS id -> new object
        self.users, self.groups, self.sections, self.genres = {}, {}, {}, {}
        self.issues, self.subs, self.pubs, self.authors = {}, {}, {}, {}
        self.sfiles, self.rounds, self.reviews, self.notes = {}, {}, {}, {}
        self.dates = []  # (model, pk, {field: value}) for auto_now_add fields

    def say(self, msg):
        if self.out:
            self.out.write(msg)

    # ---------------------------------------------------------------- helpers
    def coerce(self, field, value):
        if value is None:
            return None if field.null else field.get_default()
        if isinstance(field, models.BooleanField):
            return str(value).lower() in ("1", "true", "on", "yes")
        if isinstance(field, (models.IntegerField,)):
            try:
                return int(value)
            except (TypeError, ValueError):
                return None if field.null else field.get_default()
        if isinstance(field, models.DateTimeField):
            dt = parse_dt(value)
            if dt is None:
                return None
            if isinstance(dt, datetime.datetime) and timezone.is_naive(dt):
                dt = timezone.make_aware(dt, self.tz)
            return dt
        if isinstance(field, models.DateField):
            dt = parse_dt(value)
            return dt.date() if isinstance(dt, datetime.datetime) else dt
        if isinstance(field, (models.CharField, models.TextField)):
            s = str(value)
            return s[: field.max_length] if field.max_length else s
        return value

    def setf(self, obj, name, value):
        field = obj._meta.get_field(name)
        setattr(obj, name, self.coerce(field, value))

    def pick(self, by_locale, primary):
        """One value from {locale: value}: unlocalised, primary locale, then any."""
        if not by_locale:
            return None
        for key in ("", primary):
            if by_locale.get(key) not in (None, ""):
                return by_locale[key]
        for loc, v in by_locale.items():
            if norm_locale(loc) == primary and v not in (None, ""):
                return v
        return next((v for v in by_locale.values() if v not in (None, "")), None)

    def localized(self, by_locale, primary):
        out = {}
        for loc, v in (by_locale or {}).items():
            if v in (None, ""):
                continue
            out[norm_locale(loc) or primary] = v
        return out

    def apply_settings(self, obj, settings, primary, skip=(), aliases=None):
        """Copy *_settings values onto model fields named like the setting (snake_case)."""
        aliases = aliases or {}
        for field in obj._meta.concrete_fields:
            if field.primary_key or field.is_relation or field.name in skip:
                continue
            names = aliases.get(field.name) or [camel(field.name), field.name]
            if isinstance(names, str):
                names = [names]
            values = next((settings[n] for n in names if n in settings), None)
            if values is None:
                continue
            if isinstance(field, models.JSONField):
                default = field.get_default()
                if isinstance(default, dict):
                    setattr(obj, field.name, self.localized(values, primary))
                else:
                    raw = self.pick(values, primary)
                    try:
                        setattr(obj, field.name, json.loads(raw) if isinstance(raw, str) else (raw or []))
                    except ValueError:
                        setattr(obj, field.name, [x for x in str(raw).split(":") if x])
            elif isinstance(field, models.FileField):
                continue
            else:
                self.setf(obj, field.name, self.pick(values, primary))

    def copy_columns(self, obj, row, mapping):
        for ours, theirs in mapping.items():
            if theirs in row:
                self.setf(obj, ours, row[theirs])

    def later_dates(self, obj, **values):
        values = {k: self.coerce(obj._meta.get_field(k), v) for k, v in values.items()}
        values = {k: v for k, v in values.items() if v is not None}
        if values:
            self.dates.append((type(obj), obj.pk, values))

    def attach(self, obj, field, path, name=None):
        """Copy a file from disk into the FileField. Returns True if the file existed."""
        if not path or not os.path.isfile(path):
            return False
        with open(path, "rb") as fh:
            getattr(obj, field).save(name or os.path.basename(path), File(fh), save=False)
        return True

    def public_path(self, *parts):
        return os.path.join(self.public_dir, "journals", str(self.old_jid), *parts) if self.public_dir else None

    def upload_name(self, raw):
        """Image settings are JSON {"uploadName": ...} (3.x) or a bare file name."""
        if not raw:
            return None
        if isinstance(raw, str) and raw.lstrip().startswith("{"):
            try:
                return json.loads(raw).get("uploadName")
            except ValueError:
                return None
        return raw

    # ------------------------------------------------------------------ main
    def run(self):
        self.say(f"Reading {self.dump_path} ...")
        self.r = DumpReader(self.dump_path, TABLES)
        journals = self.r.rows("journals")
        if not journals:
            raise ValueError("The dump has no journals")
        if self.journal_path:
            journals = [j for j in journals if j["path"] == self.journal_path]
            if not journals:
                raise ValueError(f"No journal with path {self.journal_path!r} in the dump")
        elif len(journals) > 1:
            raise ValueError("The dump has several journals; choose one with --journal: " + ", ".join(j["path"] for j in self.r.rows("journals")))
        self.jrow = journals[0]
        self.old_jid = self.jrow["journal_id"]
        with transaction.atomic():
            self.import_journal()
            self.import_users()
            self.import_groups()
            self.import_sections_genres()
            self.import_issues()
            self.import_submissions()
            self.import_files()
            self.import_galleys()
            self.import_workflow()
            self.import_announcements()
            for model, pk, values in self.dates:
                model.objects.filter(pk=pk).update(**values)
        return self.journal

    # --------------------------------------------------------------- journal
    def import_journal(self):
        path = self.jrow["path"]
        existing = Journal.objects.filter(path=path).first()
        if existing:
            if not self.replace:
                raise ValueError(f"Journal /{path}/ already exists; use --replace to delete and re-import it")
            self.say(f"Deleting existing journal /{path}/ ...")
            existing.delete()
        settings = self.r.settings("journal_settings", "journal_id").get(self.old_jid, {})
        primary = norm_locale(self.jrow["primary_locale"]) or "en"
        self.primary = primary
        j = Journal(path=path, enabled=bool(self.jrow["enabled"]), seq=int(self.jrow["seq"] or 0), primary_locale=primary)
        self.apply_settings(j, settings, primary, skip={"path", "enabled", "seq", "primary_locale"},
                            aliases={"license_url": ["licenseUrl", "licenseURL"]})
        j.supported_locales = [norm_locale(x) for x in (j.supported_locales or [primary])] or [primary]
        theme = {r["setting_name"]: r["setting_value"] for r in self.r.rows("plugin_settings")
                 if r["plugin_name"] == "defaultthemeplugin" and r["context_id"] == self.old_jid}
        if "showDescriptionInJournalIndex" in theme:
            j.show_description_on_index = str(theme["showDescriptionInJournalIndex"]).lower() in ("1", "true")
        if re.fullmatch(r"#[0-9a-fA-F]{6}", theme.get("baseColour") or ""):
            j.base_colour = theme["baseColour"]
        for field, setting in (("homepage_image", "homepageImage"), ("page_header_logo", "pageHeaderLogoImage")):
            name = self.upload_name(self.pick(settings.get(setting), primary))
            if name:
                self.attach(j, field, self.public_path(name))
        j.save()
        self.journal = j
        self.current_issue_id = self.jrow.get("current_issue_id")
        self.stats["journal"] += 1

    # ----------------------------------------------------------------- users
    def import_users(self):
        settings = self.r.settings("user_settings", "user_id")
        interests = self.vocab_terms_by_assoc("interest")  # entry_id -> {locale: name}
        user_interests = defaultdict(list)
        for row in self.r.rows("user_interests"):
            name = self.pick(interests.get(row["controlled_vocab_entry_id"], {}), self.primary)
            if name:
                user_interests[row["user_id"]].append(name)
        admin_groups = {g["user_group_id"] for g in self.r.rows("user_groups") if g["role_id"] == ROLE_ID_SITE_ADMIN}
        admins = {u["user_id"] for u in self.r.rows("user_user_groups") if u["user_group_id"] in admin_groups}
        suffix = "_" + self.journal.path
        for row in self.r.rows("users"):
            username, email = row["username"], row["email"] or ""
            user = User.objects.filter(username__iexact=username).first()
            if user and user.email.lower() != email.lower():
                username = (username + suffix)[:150]
                user = User.objects.filter(username__iexact=username).first()
            if user:  # same person imported earlier (or re-import): reuse
                self.users[row["user_id"]] = user
                self.stats["users_reused"] += 1
                continue
            s = settings.get(row["user_id"], {})
            user = User(username=username, email=email)
            self.apply_settings(user, s, self.primary, skip={"username", "email", "password", "interests", "locales"})
            self.copy_columns(user, row, {"url": "url", "phone": "phone", "mailing_address": "mailing_address",
                                          "country": "country", "must_change_password": "must_change_password",
                                          "disabled_reason": "disabled_reason", "date_last_login": "date_last_login",
                                          "last_login": "date_last_login", "date_joined": "date_registered"})
            try:
                user.locales = [norm_locale(x) for x in json.loads(row["locales"] or "[]")]
            except ValueError:
                user.locales = [norm_locale(x) for x in (row["locales"] or "").split(":") if x]
            user.first_name = (user.loc("given_name") or "")[:150] if hasattr(user, "loc") else ""
            user.last_name = (user.loc("family_name") or "")[:150] if hasattr(user, "loc") else ""
            user.interests = ", ".join(user_interests.get(row["user_id"], []))[:512]
            user.is_active = not row["disabled"]
            if row["user_id"] in admins:
                user.is_superuser = user.is_staff = True
            pw = row["password"] or ""
            user.password = f"ojs_bcrypt${pw}" if pw.startswith("$2") else "!" + pw[:120]
            if user.date_joined is None:
                user.date_joined = timezone.now()
            user.save()
            self.users[row["user_id"]] = user
            self.stats["users"] += 1

    def user(self, old_id):
        return self.users.get(old_id)

    # ---------------------------------------------------------------- groups
    def import_groups(self):
        settings = self.r.settings("user_group_settings", "user_group_id")
        stages = defaultdict(list)
        for row in self.r.rows("user_group_stage"):
            stages[row["user_group_id"]].append(row["stage_id"])
        for row in self.r.rows("user_groups"):
            if row["context_id"] != self.old_jid:
                continue
            s = settings.get(row["user_group_id"], {})
            g = UserGroup(journal=self.journal, role_id=row["role_id"])
            g.name = self.localized(s.get("name"), self.primary)
            g.abbrev = self.localized(s.get("abbrev"), self.primary)
            g.name_key = self.pick(s.get("nameLocaleKey"), self.primary) or ""
            self.copy_columns(g, row, {"is_default": "is_default", "show_title": "show_title", "masthead": "masthead",
                                       "permit_self_registration": "permit_self_registration",
                                       "permit_metadata_edit": "permit_metadata_edit"})
            g.stages = sorted(stages.get(row["user_group_id"], []))
            g.seq = row["user_group_id"]
            g.save()
            self.groups[row["user_group_id"]] = g
            self.stats["user_groups"] += 1
        links = []
        for row in self.r.rows("user_user_groups"):
            g, u = self.groups.get(row["user_group_id"]), self.user(row["user_id"])
            if g and u:
                link, _ = UserUserGroup.objects.get_or_create(user=u, user_group=g, defaults={"date_end": self.coerce(UserUserGroup._meta.get_field("date_end"), row["date_end"])})
                self.later_dates(link, date_start=row["date_start"])
                links.append(link)
        self.stats["user_user_groups"] = len(links)

    # ------------------------------------------------------ sections, genres
    def import_sections_genres(self):
        settings = self.r.settings("section_settings", "section_id")
        for row in self.r.rows("sections"):
            if row["journal_id"] != self.old_jid:
                continue
            sec = Section(journal=self.journal)
            self.copy_columns(sec, row, {k: k for k in ("seq", "editor_restricted", "meta_indexed", "meta_reviewed",
                                                       "abstracts_not_required", "hide_title", "hide_author",
                                                       "abstract_word_count", "is_inactive")})
            self.apply_settings(sec, settings.get(row["section_id"], {}), self.primary,
                                skip={"seq", "editor_restricted", "meta_indexed", "meta_reviewed", "abstracts_not_required",
                                      "hide_title", "hide_author", "abstract_word_count", "is_inactive"})
            sec.save()
            self.sections[row["section_id"]] = sec
            self.stats["sections"] += 1
        for row in self.r.rows("subeditor_submission_group"):
            if row["assoc_type"] == ASSOC_SECTION and row["assoc_id"] in self.sections and self.user(row["user_id"]):
                self.sections[row["assoc_id"]].editors.add(self.user(row["user_id"]))
        gset = self.r.settings("genre_settings", "genre_id")
        for row in self.r.rows("genres"):
            if row["context_id"] != self.old_jid:
                continue
            g = Genre(journal=self.journal, name=self.localized(gset.get(row["genre_id"], {}).get("name"), self.primary))
            self.copy_columns(g, row, {k: k for k in ("entry_key", "category", "dependent", "supplementary", "required", "enabled", "seq")})
            g.save()
            self.genres[row["genre_id"]] = g
            self.stats["genres"] += 1

    # ---------------------------------------------------------------- issues
    def doi(self, doi_id):
        if not hasattr(self, "_dois"):
            self._dois = {d["doi_id"]: d["doi"] for d in self.r.rows("dois")}
        return self._dois.get(doi_id) or ""

    def import_issues(self):
        settings = self.r.settings("issue_settings", "issue_id")
        order = {r["issue_id"]: r["seq"] for r in self.r.rows("custom_issue_orders")}
        for row in self.r.rows("issues"):
            if row["journal_id"] != self.old_jid:
                continue
            iss = Issue(journal=self.journal)
            self.copy_columns(iss, row, {k: k for k in ("volume", "number", "year", "published", "date_published",
                                                       "date_notified", "access_status", "open_access_date", "show_volume",
                                                       "show_number", "show_year", "show_title", "url_path")})
            s = settings.get(row["issue_id"], {})
            iss.title = self.localized(s.get("title"), self.primary)
            iss.description = self.localized(s.get("description"), self.primary)
            iss.cover_image_alt_text = self.pick(s.get("coverImageAltText"), self.primary) or ""
            iss.is_current = row["issue_id"] == self.current_issue_id
            iss.doi = self.doi(row.get("doi_id"))
            iss.seq = order.get(row["issue_id"], 0)
            cover = self.upload_name(self.pick(s.get("coverImage"), self.primary))
            if cover:
                self.attach(iss, "cover_image", self.public_path(cover))
            iss.save()
            self.issues[row["issue_id"]] = iss
            self.stats["issues"] += 1
        files = {f["file_id"]: f for f in self.r.rows("issue_files")}
        for row in self.r.rows("issue_galleys"):
            iss, f = self.issues.get(row["issue_id"]), files.get(row["file_id"])
            if not iss or not f:
                continue
            g = IssueGalley(issue=iss, label=row["label"] or "PDF", locale=norm_locale(row["locale"]) or "", url_path=row["url_path"] or "", seq=row["seq"] or 0)
            path = os.path.join(self.files_dir, "journals", str(self.old_jid), "issues", str(row["issue_id"]), "public", f["file_name"]) if self.files_dir else None
            if not self.attach(g, "file", path, f["original_file_name"] or f["file_name"]):
                g.file.name = f"missing/{f['file_name']}"
                self.missing_files += 1
            g.save()
            self.stats["issue_galleys"] += 1

    # ------------------------------------------------------------ vocabulary
    def vocab_terms_by_assoc(self, symbolic, assoc_type=None):
        """For symbolic='interest': {entry_id: {locale: name}}.
        With assoc_type: {assoc_id: {locale: [names in seq order]}}."""
        vocabs = {v["controlled_vocab_id"]: v for v in self.r.rows("controlled_vocabs") if v["symbolic"] == symbolic
                  and (assoc_type is None or v["assoc_type"] == assoc_type)}
        names = self.r.settings("controlled_vocab_entry_settings", "controlled_vocab_entry_id")
        if assoc_type is None:
            return {e["controlled_vocab_entry_id"]: names.get(e["controlled_vocab_entry_id"], {}).get("name", {})
                    for e in self.r.rows("controlled_vocab_entries") if e["controlled_vocab_id"] in vocabs}
        out = defaultdict(lambda: defaultdict(list))
        for e in sorted(self.r.rows("controlled_vocab_entries"), key=lambda e: (e["seq"] or 0, e["controlled_vocab_entry_id"])):
            v = vocabs.get(e["controlled_vocab_id"])
            if not v:
                continue
            for loc, name in names.get(e["controlled_vocab_entry_id"], {}).get("name", {}).items():
                if name:
                    out[v["assoc_id"]][norm_locale(loc) or self.primary].append(name)
        return out

    # ----------------------------------------------------------- submissions
    def import_submissions(self):
        author_groups = {gid for gid, g in self.groups.items() if g.role_id == ROLE_ID_AUTHOR}
        submitter = {}
        for row in sorted(self.r.rows("stage_assignments"), key=lambda r: r["stage_assignment_id"]):
            if row["user_group_id"] in author_groups:
                submitter.setdefault(row["submission_id"], row["user_id"])
        for row in self.r.rows("submissions"):
            if row["context_id"] != self.old_jid:
                continue
            status = row["status"] if row["status"] in (sm.STATUS_QUEUED, sm.STATUS_PUBLISHED, sm.STATUS_DECLINED, sm.STATUS_SCHEDULED, sm.STATUS_DELETED) else sm.STATUS_QUEUED
            sub = sm.Submission(journal=self.journal, submitter=self.user(submitter.get(row["submission_id"])),
                                locale=norm_locale(row["locale"]) or self.primary, stage_id=row["stage_id"] or 1, status=status,
                                submission_progress=row["submission_progress"] or "")
            self.copy_columns(sub, row, {"date_submitted": "date_submitted", "date_last_activity": "date_last_activity", "work_type": "work_type"})
            sub.save()
            self.later_dates(sub, last_modified=row["last_modified"])
            self.subs[row["submission_id"]] = sub
            self.stats["submissions"] += 1

        settings = self.r.settings("publication_settings", "publication_id")
        vocab = {kind: self.vocab_terms_by_assoc(sym, ASSOC_PUBLICATION) for kind, sym in
                 (("keywords", "submissionKeyword"), ("subjects", "submissionSubject"), ("disciplines", "submissionDiscipline"))}
        citations = defaultdict(list)
        for c in sorted(self.r.rows("citations"), key=lambda c: c["seq"] or 0):
            citations[c["publication_id"]].append(c["raw_citation"])
        primary_contacts = {}
        for row in self.r.rows("publications"):
            sub = self.subs.get(row["submission_id"])
            if not sub:
                continue
            s = settings.get(row["publication_id"], {})
            loc = sub.locale
            pub = sm.Publication(submission=sub, section=self.sections.get(row["section_id"]), issue=self.issues.get(row["issue_id"]))
            self.copy_columns(pub, row, {k: k for k in ("version", "status", "url_path", "date_published", "access_status", "seq")})
            self.apply_settings(pub, s, loc, skip={"version", "status", "url_path", "date_published", "access_status", "seq",
                                                   "keywords", "subjects", "disciplines", "citations_raw"},
                                aliases={"license_url": ["licenseUrl", "licenseURL"]})
            for kind, by_pub in vocab.items():
                setattr(pub, kind, {k: list(v) for k, v in by_pub.get(row["publication_id"], {}).items()})
            if citations.get(row["publication_id"]):
                pub.citations_raw = "\n".join(citations[row["publication_id"]])
            pub.doi = self.doi(row.get("doi_id"))
            cover = s.get("coverImage") or {}
            for cl, raw in cover.items():
                name = self.upload_name(raw)
                if name and self.attach(pub, "cover_image", self.public_path(name)):
                    break
            pub.save()
            self.later_dates(pub, last_modified=row["last_modified"])
            self.pubs[row["publication_id"]] = pub
            primary_contacts[row["publication_id"]] = row["primary_contact_id"]
            self.stats["publications"] += 1
        for row in self.r.rows("submissions"):
            sub = self.subs.get(row["submission_id"])
            pub = self.pubs.get(row["current_publication_id"])
            if sub and pub:
                sm.Submission.objects.filter(pk=sub.pk).update(current_publication=pub)

        aset = self.r.settings("author_settings", "author_id")
        affs = defaultdict(lambda: defaultdict(list))
        aff_names = self.r.settings("author_affiliation_settings", "author_affiliation_id")
        for a in sorted(self.r.rows("author_affiliations"), key=lambda a: a["author_affiliation_id"]):
            for loc, name in aff_names.get(a["author_affiliation_id"], {}).get("name", {}).items():
                if name:
                    affs[a["author_id"]][norm_locale(loc) or self.primary].append(name)
        for row in self.r.rows("authors"):
            pub = self.pubs.get(row["publication_id"])
            if not pub:
                continue
            a = sm.Author(publication=pub, email=row["email"] or "", user_group=self.groups.get(row["user_group_id"]),
                          include_in_browse=bool(row["include_in_browse"]), seq=row["seq"] or 0)
            self.apply_settings(a, aset.get(row["author_id"], {}), pub.submission.locale, skip={"email", "include_in_browse", "seq"})
            if affs.get(row["author_id"]):
                a.affiliation = {loc: "; ".join(names) for loc, names in affs[row["author_id"]].items()}
            a.save()
            self.authors[row["author_id"]] = a
            self.stats["authors"] += 1
        for pid, aid in primary_contacts.items():
            if aid in self.authors:
                sm.Publication.objects.filter(pk=self.pubs[pid].pk).update(primary_contact=self.authors[aid])

    # ----------------------------------------------------------------- files
    def import_files(self):
        """submission_files rows. Round/assignment/note links are set in import_workflow."""
        paths = {f["file_id"]: f["path"] for f in self.r.rows("files")}
        names = self.r.settings("submission_file_settings", "submission_file_id")
        self.file_rows = {}
        for row in sorted(self.r.rows("submission_files"), key=lambda r: r["submission_file_id"]):
            sub = self.subs.get(row["submission_id"])
            if not sub:
                continue
            sf = sm.SubmissionFile(submission=sub, file_stage=row["file_stage"], genre=self.genres.get(row["genre_id"]),
                                   uploader=self.user(row["uploader_user_id"]), viewable=bool(row["viewable"]))
            sf.name = self.localized(names.get(row["submission_file_id"], {}).get("name"), sub.locale)
            rel = paths.get(row["file_id"]) or ""
            disk = os.path.join(self.files_dir, rel) if self.files_dir and rel else None
            label = sf.loc("name") if hasattr(sf, "loc") else None
            filename = os.path.basename(rel) or "file"
            if not self.attach(sf, "file", disk, filename):
                # Not downloaded: keep the OJS relative path so it can be fetched later.
                sf.file.name = "ojs_missing/" + rel
                self.missing_files += 1
            else:
                self.stats["files_copied"] += 1
            sf.save()
            self.later_dates(sf, created_at=row["created_at"])
            sm.SubmissionFile.objects.filter(pk=sf.pk).update(updated_at=self.coerce(sm.SubmissionFile._meta.get_field("updated_at"), row["updated_at"]) or sf.updated_at)
            self.sfiles[row["submission_file_id"]] = sf
            self.file_rows[row["submission_file_id"]] = row
            self.stats["submission_files"] += 1
        for old_id, row in self.file_rows.items():
            src = self.sfiles.get(row["source_submission_file_id"])
            if src and src.pk != self.sfiles[old_id].pk:
                sm.SubmissionFile.objects.filter(pk=self.sfiles[old_id].pk).update(source_file=src)

    def import_galleys(self):
        for row in self.r.rows("publication_galleys"):
            pub = self.pubs.get(row["publication_id"])
            if not pub:
                continue
            sm.Galley.objects.create(publication=pub, label=row["label"] or "PDF", locale=norm_locale(row["locale"]) or "",
                                     submission_file=self.sfiles.get(row["submission_file_id"]), url_remote=row["remote_url"] or "",
                                     url_path=row["url_path"] or "", is_approved=bool(row["is_approved"]), seq=row["seq"] or 0,
                                     doi=self.doi(row.get("doi_id")))
            self.stats["galleys"] += 1

    # -------------------------------------------------------------- workflow
    def import_workflow(self):
        for row in self.r.rows("stage_assignments"):
            sub, u, g = self.subs.get(row["submission_id"]), self.user(row["user_id"]), self.groups.get(row["user_group_id"])
            if sub and u and g:
                sa = wm.StageAssignment.objects.create(submission=sub, user=u, user_group=g, recommend_only=bool(row["recommend_only"]),
                                                       can_change_metadata=bool(row["can_change_metadata"]))
                self.later_dates(sa, date_assigned=row["date_assigned"])
                self.stats["stage_assignments"] += 1

        for row in self.r.rows("review_rounds"):
            sub = self.subs.get(row["submission_id"])
            if sub:
                rnd = wm.ReviewRound.objects.create(submission=sub, stage_id=row["stage_id"], round=row["round"], status=row["status"] or wm.ROUND_STATUS_PENDING_REVIEWERS)
                self.rounds[row["review_round_id"]] = rnd
                self.stats["review_rounds"] += 1

        for row in self.r.rows("review_assignments"):
            sub, rnd, rev = self.subs.get(row["submission_id"]), self.rounds.get(row["review_round_id"]), self.user(row["reviewer_id"])
            if not (sub and rnd and rev):
                continue
            ra = wm.ReviewAssignment(submission=sub, review_round=rnd, reviewer=rev)
            self.copy_columns(ra, row, {k: k for k in ("stage_id", "review_method", "date_notified", "date_confirmed", "date_completed",
                                                      "date_acknowledged", "date_response_due", "date_due", "declined", "cancelled",
                                                      "recommendation", "quality", "competing_interests", "step",
                                                      "considered", "date_considered", "request_resent")})
            ra.save()
            self.later_dates(ra, date_assigned=row["date_assigned"])
            self.reviews[row["review_id"]] = ra
            self.stats["review_assignments"] += 1

        for row in self.r.rows("submission_comments"):
            ra = self.reviews.get(row["assoc_id"])
            if row["comment_type"] == COMMENT_TYPE_PEER_REVIEW and ra and row["comments"]:
                c = wm.ReviewComment.objects.create(review_assignment=ra, comments=row["comments"], viewable=bool(row["viewable"]))
                self.later_dates(c, date_posted=row["date_posted"])
                self.stats["review_comments"] += 1

        for row in self.r.rows("edit_decisions"):
            sub = self.subs.get(row["submission_id"])
            if not sub:
                continue
            d = wm.EditorDecision.objects.create(submission=sub, review_round=self.rounds.get(row["review_round_id"]), stage_id=row["stage_id"],
                                                 editor=self.user(row["editor_id"]), decision=row["decision"])
            self.later_dates(d, date_decided=row["date_decided"])
            self.stats["edit_decisions"] += 1

        notes_by_query = defaultdict(list)
        for n in sorted(self.r.rows("notes"), key=lambda n: (n["date_created"] or "", n["note_id"])):
            if n["assoc_type"] == ASSOC_QUERY:
                notes_by_query[n["assoc_id"]].append(n)
        participants = defaultdict(list)
        for p in self.r.rows("query_participants"):
            participants[p["query_id"]].append(p["user_id"])
        for row in self.r.rows("queries"):
            sub = self.subs.get(row["assoc_id"]) if row["assoc_type"] == ASSOC_SUBMISSION else None
            if not sub:
                continue
            notes = notes_by_query.get(row["query_id"], [])
            subject = next((n["title"] for n in notes if n["title"]), "") or "—"
            q = wm.Query.objects.create(submission=sub, stage_id=row["stage_id"], subject=subject[:255], closed=bool(row["closed"]))
            self.later_dates(q, created_at=row["date_posted"])
            users = [self.user(u) for u in participants.get(row["query_id"], []) if self.user(u)]
            if users:
                q.participants.set(users)
            for n in notes:
                qn = wm.QueryNote.objects.create(query=q, user=self.user(n["user_id"]), contents=n["contents"] or "")
                self.later_dates(qn, date_created=n["date_created"])
                self.notes[n["note_id"]] = qn
                self.stats["query_notes"] += 1
            self.stats["queries"] += 1

        # Links of files to review rounds, reviewer attachments and discussion notes.
        round_of = {r["submission_file_id"]: r["review_round_id"] for r in self.r.rows("review_round_files")}
        for old_id, row in self.file_rows.items():
            update = {}
            rnd = self.rounds.get(round_of.get(old_id))
            if row["assoc_type"] == ASSOC_REVIEW_ROUND:
                rnd = self.rounds.get(row["assoc_id"]) or rnd
            elif row["assoc_type"] == ASSOC_REVIEW_ASSIGNMENT and row["assoc_id"] in self.reviews:
                update["review_assignment"] = self.reviews[row["assoc_id"]]
                rnd = rnd or self.reviews[row["assoc_id"]].review_round
            elif row["assoc_type"] == ASSOC_NOTE and row["assoc_id"] in self.notes:
                update["query_note"] = self.notes[row["assoc_id"]]
            if rnd:
                update["review_round"] = rnd
            if update:
                sm.SubmissionFile.objects.filter(pk=self.sfiles[old_id].pk).update(**update)

    # --------------------------------------------------------- announcements
    def import_announcements(self):
        settings = self.r.settings("announcement_settings", "announcement_id")
        for row in self.r.rows("announcements"):
            if row["assoc_type"] != ASSOC_JOURNAL or row["assoc_id"] != self.old_jid:
                continue
            s = settings.get(row["announcement_id"], {})
            a = Announcement(journal=self.journal)
            self.apply_settings(a, s, self.primary, skip={"date_posted", "date_expire"})
            self.setf(a, "date_expire", row["date_expire"])
            a.save()
            self.later_dates(a, date_posted=row["date_posted"])
            self.stats["announcements"] += 1
