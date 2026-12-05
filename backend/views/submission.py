"""Submission wizard — port of OJS 3.4+ pages/submission (SubmissionHandler)."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateformat import format as date_format

from backend.views.common import get_submission, journal_login_required, loc_set
from core.i18n import tr, translate
from frontend.helpers import countries
from submissions.models import FILE_SUBMISSION, Author, SubmissionFile
from workflow import services

STEPS = [
    ("details", "common.details"),
    ("files", "submission.upload.uploadFiles"),
    ("contributors", "publication.contributors"),
    ("editors", "submission.forTheEditors"),
    ("review", "submission.review"),
]


@journal_login_required
def start(request):
    """Port of StartSubmission form (lib/pkp + ojs classes/components/forms/submission/StartSubmission.php)."""
    journal = request.journal
    sections = journal.sections.filter(is_inactive=False)
    if not request.user.is_editor(journal):
        sections = sections.filter(editor_restricted=False)
    errors = {}
    p = request.POST
    if request.method == "POST":
        title = p.get("title", "").strip()
        if not title:
            errors["title"] = translate("validator.required")
        section = sections.first() if sections.count() == 1 else sections.filter(pk=p.get("sectionId") or 0).first()
        if section is None:
            errors["sectionId"] = translate("validator.required")
        if journal.loc("submission_checklist") and not p.get("submissionRequirements"):
            errors["submissionRequirements"] = translate("validator.required")
        if journal.loc("privacy_statement") and not p.get("privacyConsent"):
            errors["privacyConsent"] = translate("validator.required")
        locale = p.get("locale") or journal.primary_locale
        if not errors:
            sub = services.start_submission(journal, request.user, section, locale)
            pub = sub.current_publication
            pub.title = loc_set(pub.title, locale, title)
            pub.save(update_fields=["title"])
            return redirect("submission_wizard", journal.path, sub.pk, "details")
    return render(request, "backend/submission_start.html", {
        "sections": sections, "errors": errors, "values": p,
        "selectedSection": p.get("sectionId") or "", "selectedLocale": p.get("locale") or request.locale,
        # PKPStartSubmission: {$submissionGuidelinesUrl} in the checklist points to about/submissions
        "checklist": (journal.loc("submission_checklist") or "").replace("{$submissionGuidelinesUrl}", f"/{journal.path}/about/submissions"),
        "errorCount": len(errors),
    })


@journal_login_required
def wizard(request, submission_id, step):
    sub = get_submission(request, submission_id, check="author")
    if not sub.is_incomplete:
        return redirect("authorDashboard_submission", request.journal.path, sub.pk)
    if sub.submitter_id != request.user.pk and not request.user.is_editor(request.journal):
        raise PermissionDenied
    step_keys = [s[0] for s in STEPS]
    if step not in step_keys:
        step = "details"
    pub = sub.current_publication
    loc = sub.locale
    journal = request.journal
    errors = []

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if step == "details":
            p = request.POST
            pub.prefix = loc_set(pub.prefix, loc, p.get("prefix", "").strip())
            pub.title = loc_set(pub.title, loc, p.get("title", "").strip())
            pub.subtitle = loc_set(pub.subtitle, loc, p.get("subtitle", "").strip())
            pub.abstract = loc_set(pub.abstract, loc, p.get("abstract", "").strip())
            pub.keywords = loc_set(pub.keywords, loc, [k.strip() for k in p.get("keywords", "").split(",") if k.strip()])
            pub.citations_raw = p.get("citationsRaw", "")
            pub.data_availability = loc_set(pub.data_availability, loc, p.get("dataAvailability", "").strip())
            pub.save()
        elif step == "files":
            if action == "upload" and request.FILES.get("file"):
                upload = request.FILES["file"]
                genre = journal.genres.filter(pk=request.POST.get("genreId") or 0).first()
                SubmissionFile.objects.create(submission=sub, file=upload, file_stage=FILE_SUBMISSION, genre=genre, name={loc: upload.name}, uploader=request.user)
                return redirect("submission_wizard", journal.path, sub.pk, step)
            if action == "delete":
                sub.files.filter(pk=request.POST.get("fileId") or 0, file_stage=FILE_SUBMISSION).delete()
                return redirect("submission_wizard", journal.path, sub.pk, step)
            if action == "genre":
                f = sub.files.filter(pk=request.POST.get("fileId") or 0).first()
                if f:
                    f.genre = journal.genres.filter(pk=request.POST.get("genreId") or 0).first()
                    f.save()
                return redirect("submission_wizard", journal.path, sub.pk, step)
        elif step == "contributors":
            if action in ("addAuthor", "editAuthor"):
                author = pub.authors.filter(pk=request.POST.get("authorId") or 0).first() if action == "editAuthor" else Author(publication=pub, seq=pub.authors.count())
                save_author_from_post(author, request.POST, loc, journal)
                return redirect("submission_wizard", journal.path, sub.pk, step)
            if action == "deleteAuthor":
                pub.authors.filter(pk=request.POST.get("authorId") or 0).delete()
                return redirect("submission_wizard", journal.path, sub.pk, step)
            if action == "primaryContact":
                pub.primary_contact = pub.authors.filter(pk=request.POST.get("authorId") or 0).first()
                pub.save()
                return redirect("submission_wizard", journal.path, sub.pk, step)
        elif step == "editors":
            sub.comments_for_editor = request.POST.get("commentsForTheEditors", "")
            sub.save()
            pub.categories.set(journal.categories.filter(pk__in=request.POST.getlist("categoryIds")))
        elif step == "review" and action == "submit":
            errors = validate(sub)
            if journal.loc("copyright_notice") and not request.POST.get("copyrightNoticeAgree"):
                errors.append(translate("submission.copyright") + ": " + translate("validator.required"))
            if not errors:
                services.complete_submission(sub, request.user)
                return render(request, "backend/submission_complete.html", {"submission": sub})
        idx = step_keys.index(step)
        if action == "back" and idx > 0:
            return redirect("submission_wizard", journal.path, sub.pk, step_keys[idx - 1])
        if action == "next" and step != "review":
            # startedSteps: remember the furthest step reached
            if step_keys.index(sub.submission_progress if sub.submission_progress in step_keys else "details") <= idx:
                sub.submission_progress = step_keys[idx + 1]
                sub.save(update_fields=["submission_progress"])
            return redirect("submission_wizard", journal.path, sub.pk, step_keys[idx + 1])
        if action == "save":
            # saveForLater(): submission/saved.tpl
            return render(request, "backend/submission_saved.html", {"submission": sub})
        return redirect("submission_wizard", journal.path, sub.pk, step)

    edit_author = pub.authors.filter(pk=request.GET.get("editAuthor") or 0).first()
    idx = step_keys.index(step)
    progress = step_keys.index(sub.submission_progress) if sub.submission_progress in step_keys else 0
    steps = [{"key": k, "label": translate(label), "number": i + 1, "current": k == step,
              "started": i <= max(progress, idx), "completed": i < max(progress, idx) and k != step}
             for i, (k, label) in enumerate(STEPS)]
    section_title = pub.section.loc("title") if pub.section else ""
    from django.conf import settings as dj_settings
    language = dj_settings.OJS_LOCALES.get(loc, loc)
    if len(journal.supported_locales or []) > 1:
        submitting_to = translate("submission.wizard.submittingToSectionInLanguage", section=section_title, language=language)
    else:
        submitting_to = translate("submission.wizard.submittingToSection", section=section_title)
    files = sub.files.filter(file_stage=FILE_SUBMISSION).select_related("genre")
    review_errors = (errors or validate(sub)) if step == "review" else errors
    return render(request, "backend/submission_wizard.html", {
        "submission": sub, "publication": pub, "step": step, "steps": steps, "stepIndex": idx,
        "currentStep": steps[idx], "isFirstStep": idx == 0, "isLastStep": idx == len(steps) - 1,
        "pageTitle": translate("submission.wizard.titleWithStep", step=steps[idx]["label"]),
        "submittingTo": submitting_to, "errors": review_errors,
        "lastSaved": date_format(timezone.localtime(sub.date_last_activity), "Y-m-d H:i") if sub.date_last_activity else "",
        "files": files, "genres": journal.genres.filter(enabled=True, dependent=False),
        "primaryGenres": journal.genres.filter(enabled=True, dependent=False, supplementary=False),
        "authors": pub.authors.select_related("user_group"), "editAuthor": edit_author,
        "showAuthorForm": bool(edit_author) or request.GET.get("addAuthor") == "1",
        "categories": journal.categories.all(), "locale": loc,
        "selectedCategories": set(pub.categories.values_list("pk", flat=True)),
        "authorGroups": journal.user_groups.filter(role_id=65536), "countries": countries(),
        "keywordsString": ", ".join(pub.localized_keywords(loc)),
        "citations": [c for c in (pub.citations_raw or "").splitlines() if c.strip()],
    })


def save_author_from_post(author, post, loc, journal):
    author.given_name = loc_set(author.given_name, loc, post.get("givenName", "").strip())
    author.family_name = loc_set(author.family_name, loc, post.get("familyName", "").strip())
    author.preferred_public_name = loc_set(author.preferred_public_name, loc, post.get("preferredPublicName", "").strip())
    author.affiliation = loc_set(author.affiliation, loc, post.get("affiliation", "").strip())
    author.biography = loc_set(author.biography, loc, post.get("biography", "").strip())
    author.email = post.get("email", "").strip()
    author.country = post.get("country", "")
    author.orcid = post.get("orcid", "").strip()
    author.url = post.get("url", "").strip()
    author.include_in_browse = bool(post.get("includeInBrowse"))
    group = journal.user_groups.filter(pk=post.get("userGroupId") or 0, role_id=65536).first()
    author.user_group = group or services.default_group(journal, 65536)
    author.save()
    return author


def validate(sub):
    """Port of SubmissionService::validateSubmission()."""
    pub = sub.current_publication
    errors = []
    if not pub.loc("title"):
        errors.append(tr("submission.wizard.title.required", "Title is required"))
    if not (pub.section and pub.section.abstracts_not_required) and not pub.loc("abstract"):
        errors.append(tr("author.submit.form.abstractRequired", "Abstract is required"))
    files = sub.files.filter(file_stage=FILE_SUBMISSION)
    if not files.exists():
        errors.append(tr("submission.wizard.missingFiles", "Upload at least one file"))
    elif files.filter(genre__isnull=True).exists():
        errors.append(tr("submission.wizard.genre.required", "Choose a file type (component) for every file"))
    if not pub.authors.exists():
        errors.append(tr("submission.wizard.missingContributors", "Add at least one contributor"))
    for a in pub.authors.all():
        if not a.loc("given_name") or not a.email:
            errors.append(f"{a.full_name or '?'}: " + tr("user.profile.form.givenNameRequired", "Given name and e-mail are required"))
    return errors
