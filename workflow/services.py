"""Editorial workflow business logic — the port of OJS' Decision/Repo services.

Views stay thin: everything that changes the state of a submission goes
through these functions so it can be reused by an API later.
"""
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Max, Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import (
    ROLE_ID_ASSISTANT,
    ROLE_ID_AUTHOR,
    ROLE_ID_MANAGER,
    ROLE_ID_READER,
    ROLE_ID_REVIEWER,
    ROLE_ID_SUB_EDITOR,
    ROLE_ID_SUBSCRIPTION_MANAGER,
    User,
    UserGroup,
    UserUserGroup,
)
from core.i18n import tr, translate
from journals.models import Genre, Journal, Section
from submissions import models as sm
from workflow import models as wm

# ---------------------------------------------------------------- journal setup

DEFAULT_USER_GROUPS = [
    # (name_key, role, abbrev, stages, self_registration, masthead, show_title)
    ("default.groups.name.manager", ROLE_ID_MANAGER, "JM", [1, 3, 4, 5], False, True, True),
    ("default.groups.name.editor", ROLE_ID_MANAGER, "JE", [1, 3, 4, 5], False, True, True),
    ("default.groups.name.productionEditor", ROLE_ID_MANAGER, "ProdE", [4, 5], False, True, True),
    ("default.groups.name.sectionEditor", ROLE_ID_SUB_EDITOR, "SecE", [1, 3, 4, 5], False, True, True),
    ("default.groups.name.guestEditor", ROLE_ID_SUB_EDITOR, "GE", [1, 3, 4, 5], False, True, True),
    ("default.groups.name.copyeditor", ROLE_ID_ASSISTANT, "CE", [4], False, False, True),
    ("default.groups.name.layoutEditor", ROLE_ID_ASSISTANT, "LE", [5], False, False, True),
    ("default.groups.name.proofreader", ROLE_ID_ASSISTANT, "PR", [5], False, False, True),
    ("default.groups.name.author", ROLE_ID_AUTHOR, "AU", [1, 3, 4, 5], True, False, False),
    ("default.groups.name.translator", ROLE_ID_AUTHOR, "Trans", [1, 3, 4, 5], True, False, True),
    ("default.groups.name.externalReviewer", ROLE_ID_REVIEWER, "R", [3], True, False, True),
    ("default.groups.name.reader", ROLE_ID_READER, "Read", [], True, False, True),
    ("default.groups.name.subscriptionManager", ROLE_ID_SUBSCRIPTION_MANAGER, "SubM", [], False, False, True),
]

DEFAULT_GENRES = [
    # (entry_key, en name, category, supplementary, dependent, required)
    ("SUBMISSION", "Article Text", 1, False, False, True),
    ("RESEARCHINSTRUMENT", "Research Instrument", 3, True, False, False),
    ("RESEARCHMATERIALS", "Research Materials", 3, True, False, False),
    ("RESEARCHRESULTS", "Research Results", 3, True, False, False),
    ("TRANSCRIPTS", "Transcripts", 3, True, False, False),
    ("DATAANALYSIS", "Data Analysis", 3, True, False, False),
    ("DATASET", "Data Set", 3, True, False, False),
    ("SOURCETEXTS", "Source Texts", 3, True, False, False),
    ("MULTIMEDIA", "Multimedia", 2, True, False, False),
    ("IMAGE", "Image", 2, False, True, False),
    ("STYLE", "HTML Stylesheet", 1, False, True, False),
    ("OTHER", "Other", 3, True, False, False),
]


@transaction.atomic
def install_journal_defaults(journal: Journal):
    """Equivalent of ContextService::add() default data installation."""
    if not journal.user_groups.exists():
        for seq, (key, role, abbrev, stages, selfreg, masthead, show_title) in enumerate(DEFAULT_USER_GROUPS):
            UserGroup.objects.create(
                journal=journal, role_id=role, name_key=key, abbrev={"en": abbrev}, stages=stages,
                permit_self_registration=selfreg, masthead=masthead, show_title=show_title,
                is_default=True, seq=seq, permit_metadata_edit=role in (ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR),
            )
    if not journal.genres.exists():
        for seq, (key, name, cat, supp, dep, req) in enumerate(DEFAULT_GENRES):
            Genre.objects.create(journal=journal, entry_key=key, name={"en": name}, category=cat, supplementary=supp, dependent=dep, required=req, seq=seq)
    if not journal.sections.exists():
        Section.objects.create(journal=journal, title={"en": "Articles", "ru": "Статьи"}, abbrev={"en": "ART"}, seq=0)


def default_group(journal, role_id):
    return journal.user_groups.filter(role_id=role_id).order_by("seq").first()


def enroll(user, journal, role_id):
    group = default_group(journal, role_id)
    if group:
        UserUserGroup.objects.get_or_create(user=user, user_group=group)
        user.__dict__.pop("_role_cache", None)
    return group


# ---------------------------------------------------------------- helpers


def log(submission, user, message):
    wm.EventLog.objects.create(submission=submission, user=user if user and user.is_authenticated else None, message=message[:512])


def notify(user, submission, message, url="", email_subject=None, email_body=None):
    wm.Notification.objects.create(user=user, journal=submission.journal, submission=submission, message=message[:512], url=url)
    if user.email and (email_subject or email_body):
        send_mail(email_subject or message, email_body or message, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True)


def workflow_url(submission):
    return reverse("workflow_index", args=[submission.journal.path, submission.pk])


def editors_of(submission):
    """Users assigned as editors (manager/sub-editor groups) on the submission."""
    return User.objects.filter(
        stage_assignments__submission=submission,
        stage_assignments__user_group__role_id__in=[ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR],
    ).distinct()


def authors_of(submission):
    return User.objects.filter(stage_assignments__submission=submission, stage_assignments__user_group__role_id=ROLE_ID_AUTHOR).distinct()


def can_access_workflow(user, submission):
    if not user.is_authenticated:
        return False
    if user.is_manager(submission.journal):
        return True
    return submission.stage_assignments.filter(user=user).exists()


def is_editor_of(user, submission):
    if not user.is_authenticated:
        return False
    if user.is_manager(submission.journal):
        return True
    return submission.stage_assignments.filter(user=user, user_group__role_id__in=[ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR], recommend_only=False).exists()


def is_recommend_only(user, submission):
    return (
        not user.is_manager(submission.journal)
        and submission.stage_assignments.filter(user=user, recommend_only=True).exists()
        and not submission.stage_assignments.filter(user=user, recommend_only=False, user_group__role_id__in=[ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR]).exists()
    )


def is_author_of(user, submission):
    return user.is_authenticated and submission.stage_assignments.filter(user=user, user_group__role_id=ROLE_ID_AUTHOR).exists()


def copy_files(submission, from_stages, to_stage, review_round=None, user=None):
    """Promote files between stages (OJS copies them as new SubmissionFile rows)."""
    for f in submission.files.filter(file_stage__in=from_stages):
        sm.SubmissionFile.objects.create(
            submission=submission, file=f.file.name, file_stage=to_stage, genre=f.genre, name=f.name,
            uploader=user or f.uploader, source_file=f, review_round=review_round,
        )


def current_review_round(submission):
    return submission.review_rounds.order_by("-round").first()


# ---------------------------------------------------------------- submission


@transaction.atomic
def start_submission(journal, user, section, locale="en"):
    submission = sm.Submission.objects.create(journal=journal, submitter=user, locale=locale, submission_progress="details")
    publication = sm.Publication.objects.create(
        submission=submission, section=section, version=1,
        license_url=journal.license_url,
    )
    submission.current_publication = publication
    submission.save(update_fields=["current_publication"])
    author_group = enroll(user, journal, ROLE_ID_AUTHOR)
    author = sm.Author.objects.create(
        publication=publication, user_group=author_group, email=user.email,
        given_name=user.given_name or {locale: user.first_name or user.username},
        family_name=user.family_name or ({locale: user.last_name} if user.last_name else {}),
        affiliation=user.affiliation, country=user.country, orcid=user.orcid, seq=0,
    )
    publication.primary_contact = author
    publication.save(update_fields=["primary_contact"])
    wm.StageAssignment.objects.create(submission=submission, user=user, user_group=author_group)
    return submission


@transaction.atomic
def complete_submission(submission, user):
    """SubmissionService::submit() — leaves the wizard and assigns editors."""
    submission.submission_progress = ""
    submission.date_submitted = timezone.now()
    submission.stage_id = sm.STAGE_SUBMISSION
    submission.status = sm.STATUS_QUEUED
    submission.save()
    journal = submission.journal
    pub = submission.current_publication
    # Auto-assign section editors, falling back to journal managers (OJS default behaviour).
    editors = list(pub.section.editors.all()) if pub and pub.section else []
    if editors:
        group = default_group(journal, ROLE_ID_SUB_EDITOR)
    else:
        group = default_group(journal, ROLE_ID_MANAGER)
        editors = list(User.objects.filter(group_memberships__user_group__journal=journal, group_memberships__user_group__role_id=ROLE_ID_MANAGER).distinct())
    for editor in editors:
        wm.StageAssignment.objects.get_or_create(submission=submission, user=editor, user_group=group, defaults={"can_change_metadata": True})
        notify(editor, submission, f"{translate('notification.type.submissionSubmitted', title=pub.localized_title())}", workflow_url(submission),
               email_subject=f"[{journal.loc('acronym') or journal.path}] New submission", email_body=f"A new submission \"{pub.localized_title()}\" was submitted.\n{workflow_url(submission)}")
    log(submission, user, "Submission submitted")
    send_mail(
        tr("emails.submissionAck.subject", "Submission acknowledgement"),
        f"Thank you for submitting \"{pub.localized_title()}\" to {journal}.",
        settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True,
    )


# ---------------------------------------------------------------- decisions

DECISION_LABEL_KEYS = {
    wm.DECISION_EXTERNAL_REVIEW: "editor.submission.decision.sendExternalReview",
    wm.DECISION_SKIP_EXTERNAL_REVIEW: "editor.submission.decision.skipReview",
    wm.DECISION_ACCEPT: "editor.submission.decision.accept",
    wm.DECISION_DECLINE: "editor.submission.decision.decline",
    wm.DECISION_INITIAL_DECLINE: "editor.submission.decision.decline",
    wm.DECISION_PENDING_REVISIONS: "editor.submission.decision.requestRevisions",
    wm.DECISION_RESUBMIT: "editor.submission.decision.resubmit",
    wm.DECISION_NEW_EXTERNAL_ROUND: "editor.submission.decision.newReviewRound",
    wm.DECISION_SEND_TO_PRODUCTION: "editor.submission.decision.sendToProduction",
    wm.DECISION_BACK_FROM_PRODUCTION: "editor.submission.decision.backToCopyediting",
    wm.DECISION_BACK_FROM_COPYEDITING: "editor.submission.decision.backFromCopyediting",
    wm.DECISION_REVERT_DECLINE: "editor.submission.decision.revertDecline",
    wm.DECISION_REVERT_INITIAL_DECLINE: "editor.submission.decision.revertDecline",
    wm.DECISION_CANCEL_REVIEW_ROUND: "editor.submission.decision.cancelReviewRound",
    wm.DECISION_RECOMMEND_ACCEPT: "editor.submission.recommendation.display",
    wm.DECISION_RECOMMEND_PENDING_REVISIONS: "editor.submission.recommendation.display",
    wm.DECISION_RECOMMEND_RESUBMIT: "editor.submission.recommendation.display",
    wm.DECISION_RECOMMEND_DECLINE: "editor.submission.recommendation.display",
}


def decision_label(decision):
    key = DECISION_LABEL_KEYS.get(decision)
    text = translate(key) if key else ""
    if not text or text.startswith("##") or "{$" in text:
        return dict(wm.DECISION_CHOICES).get(decision, str(decision))
    return text


def available_decisions(submission, user):
    """Which decisions the user may take at the current stage (Decision types' getStageId)."""
    if submission.status == sm.STATUS_DECLINED:
        if not is_editor_of(user, submission):
            return []
        return [wm.DECISION_REVERT_INITIAL_DECLINE if submission.stage_id == sm.STAGE_SUBMISSION else wm.DECISION_REVERT_DECLINE]
    if submission.status in (sm.STATUS_PUBLISHED, sm.STATUS_SCHEDULED):
        return []
    stage = submission.stage_id
    if is_recommend_only(user, submission):
        if stage == sm.STAGE_EXTERNAL_REVIEW:
            return [wm.DECISION_RECOMMEND_ACCEPT, wm.DECISION_RECOMMEND_PENDING_REVISIONS, wm.DECISION_RECOMMEND_RESUBMIT, wm.DECISION_RECOMMEND_DECLINE]
        return []
    if not is_editor_of(user, submission):
        return []
    if stage == sm.STAGE_SUBMISSION:
        return [wm.DECISION_EXTERNAL_REVIEW, wm.DECISION_SKIP_EXTERNAL_REVIEW, wm.DECISION_INITIAL_DECLINE]
    if stage == sm.STAGE_EXTERNAL_REVIEW:
        return [wm.DECISION_PENDING_REVISIONS, wm.DECISION_RESUBMIT, wm.DECISION_NEW_EXTERNAL_ROUND, wm.DECISION_ACCEPT, wm.DECISION_DECLINE]
    if stage == sm.STAGE_EDITING:
        return [wm.DECISION_SEND_TO_PRODUCTION, wm.DECISION_BACK_FROM_COPYEDITING]
    if stage == sm.STAGE_PRODUCTION:
        return [wm.DECISION_BACK_FROM_PRODUCTION]
    return []


def _new_round(submission, user, copy_from):
    last = submission.review_rounds.aggregate(m=Max("round"))["m"] or 0
    rnd = wm.ReviewRound.objects.create(submission=submission, stage_id=sm.STAGE_EXTERNAL_REVIEW, round=last + 1)
    copy_files(submission, copy_from, sm.FILE_REVIEW_FILE, review_round=rnd, user=user)
    return rnd


@transaction.atomic
def record_decision(submission, editor, decision, message="", notify_authors=True):
    if decision not in available_decisions(submission, editor):
        raise PermissionError("Decision not allowed at this stage")
    rnd = current_review_round(submission)
    stage_before = submission.stage_id
    D = wm
    if decision == D.DECISION_EXTERNAL_REVIEW:
        submission.stage_id = sm.STAGE_EXTERNAL_REVIEW
        rnd = _new_round(submission, editor, [sm.FILE_SUBMISSION])
    elif decision in (D.DECISION_SKIP_EXTERNAL_REVIEW, D.DECISION_ACCEPT):
        submission.stage_id = sm.STAGE_EDITING
        src = [sm.FILE_SUBMISSION] if decision == D.DECISION_SKIP_EXTERNAL_REVIEW else [sm.FILE_REVIEW_FILE, sm.FILE_REVIEW_REVISION]
        copy_files(submission, src, sm.FILE_FINAL, user=editor)
        if rnd and decision == D.DECISION_ACCEPT:
            rnd.status = D.ROUND_STATUS_ACCEPTED
            rnd.save()
    elif decision in (D.DECISION_DECLINE, D.DECISION_INITIAL_DECLINE):
        submission.status = sm.STATUS_DECLINED
        if rnd and decision == D.DECISION_DECLINE:
            rnd.status = D.ROUND_STATUS_DECLINED
            rnd.save()
    elif decision in (D.DECISION_REVERT_DECLINE, D.DECISION_REVERT_INITIAL_DECLINE):
        submission.status = sm.STATUS_QUEUED
        if rnd and rnd.status == D.ROUND_STATUS_DECLINED:
            rnd.status = D.ROUND_STATUS_PENDING_REVIEWERS
            rnd.save()
            rnd.recompute_status()
    elif decision == D.DECISION_PENDING_REVISIONS:
        rnd.status = D.ROUND_STATUS_REVISIONS_REQUESTED
        rnd.save()
    elif decision == D.DECISION_RESUBMIT:
        rnd.status = D.ROUND_STATUS_RESUBMIT_FOR_REVIEW
        rnd.save()
    elif decision == D.DECISION_NEW_EXTERNAL_ROUND:
        if rnd:
            rnd.status = D.ROUND_STATUS_RESUBMIT_FOR_REVIEW
            rnd.save()
        rnd = _new_round(submission, editor, [sm.FILE_REVIEW_REVISION] if submission.files.filter(file_stage=sm.FILE_REVIEW_REVISION, review_round=rnd).exists() else [sm.FILE_REVIEW_FILE])
    elif decision == D.DECISION_SEND_TO_PRODUCTION:
        submission.stage_id = sm.STAGE_PRODUCTION
        copy_files(submission, [sm.FILE_COPYEDIT], sm.FILE_PRODUCTION_READY, user=editor)
    elif decision == D.DECISION_BACK_FROM_PRODUCTION:
        submission.stage_id = sm.STAGE_EDITING
    elif decision == D.DECISION_BACK_FROM_COPYEDITING:
        submission.stage_id = sm.STAGE_EXTERNAL_REVIEW if submission.review_rounds.exists() else sm.STAGE_SUBMISSION
    submission.date_last_activity = timezone.now()
    submission.save()
    record = wm.EditorDecision.objects.create(
        submission=submission, review_round=rnd if stage_before == sm.STAGE_EXTERNAL_REVIEW or decision == D.DECISION_EXTERNAL_REVIEW else None,
        stage_id=stage_before, editor=editor, decision=decision, message=message,
    )
    log(submission, editor, f"Editorial decision: {decision_label(decision)}")
    title = submission.current_publication.localized_title()
    if decision in (D.DECISION_RECOMMEND_ACCEPT, D.DECISION_RECOMMEND_PENDING_REVISIONS, D.DECISION_RECOMMEND_RESUBMIT, D.DECISION_RECOMMEND_DECLINE):
        for ed in editors_of(submission).exclude(pk=editor.pk):
            notify(ed, submission, f"Recommendation on \"{title}\": {record.get_decision_display()}", workflow_url(submission), email_body=message or None)
    elif notify_authors and decision not in (D.DECISION_BACK_FROM_PRODUCTION, D.DECISION_BACK_FROM_COPYEDITING):
        for author in authors_of(submission):
            notify(author, submission, f"Editor decision on \"{title}\": {decision_label(decision)}",
                   reverse("authorDashboard_submission", args=[submission.journal.path, submission.pk]),
                   email_subject=f"Editor decision: {title}", email_body=message or decision_label(decision))
    return record


# ---------------------------------------------------------------- reviews


@transaction.atomic
def assign_reviewer(review_round, reviewer, editor, review_method=None, response_due=None, review_due=None, message=""):
    submission = review_round.submission
    journal = submission.journal
    today = timezone.now().date()
    ra, created = wm.ReviewAssignment.objects.get_or_create(
        review_round=review_round, reviewer=reviewer,
        defaults=dict(
            submission=submission, stage_id=review_round.stage_id,
            review_method=review_method or journal.default_review_mode,
            date_response_due=response_due or today + timedelta(weeks=journal.num_weeks_per_response),
            date_due=review_due or today + timedelta(weeks=journal.num_weeks_per_review),
            date_notified=timezone.now(), request_message=message,
        ),
    )
    if not created and ra.cancelled:
        ra.cancelled = False
        ra.declined = False
        ra.date_notified = timezone.now()
        ra.save()
    enroll(reviewer, journal, ROLE_ID_REVIEWER)
    review_round.recompute_status()
    title = submission.current_publication.localized_title()
    url = reverse("reviewer_submission", args=[journal.path, ra.pk])
    notify(reviewer, submission, f"Review request: \"{title}\"", url,
           email_subject=f"[{journal}] Article review request", email_body=(message or f"You have been invited to review \"{title}\".") + f"\n\n{url}")
    log(submission, editor, f"Reviewer {reviewer.full_name} assigned to round {review_round.round}")
    return ra


def cancel_review(ra, editor):
    ra.cancelled = True
    ra.save(update_fields=["cancelled"])
    ra.review_round.recompute_status()
    log(ra.submission, editor, f"Review assignment for {ra.reviewer.full_name} cancelled")


def reviewer_respond(ra, accept, competing_interests=""):
    if accept:
        ra.date_confirmed = timezone.now()
        ra.declined = False
        ra.step = max(ra.step, 2)
    else:
        ra.declined = True
        ra.date_confirmed = timezone.now()
    ra.competing_interests = competing_interests
    ra.save()
    ra.review_round.recompute_status()
    verb = "accepted" if accept else "declined"
    log(ra.submission, ra.reviewer, f"Reviewer {ra.reviewer.full_name} {verb} the review request")
    for ed in editors_of(ra.submission):
        notify(ed, ra.submission, f"{ra.reviewer.full_name} {verb} a review request", workflow_url(ra.submission))


@transaction.atomic
def submit_review(ra, recommendation, comments_author, comments_editor="", files=()):
    ra.recommendation = recommendation
    ra.date_completed = timezone.now()
    ra.step = 4
    ra.save()
    if comments_author:
        wm.ReviewComment.objects.create(review_assignment=ra, comments=comments_author, viewable=True)
    if comments_editor:
        wm.ReviewComment.objects.create(review_assignment=ra, comments=comments_editor, viewable=False)
    for upload in files:
        sm.SubmissionFile.objects.create(
            submission=ra.submission, file=upload, file_stage=sm.FILE_REVIEW_ATTACHMENT, name={"en": upload.name},
            uploader=ra.reviewer, review_round=ra.review_round, review_assignment=ra,
        )
    ra.review_round.recompute_status()
    log(ra.submission, ra.reviewer, f"Review completed by {ra.reviewer.full_name}")
    for ed in editors_of(ra.submission):
        notify(ed, ra.submission, f"Review completed by {ra.reviewer.full_name}", workflow_url(ra.submission),
               email_subject="Review completed", email_body=f"Recommendation: {ra.recommendation_label()}")


def thank_reviewer(ra, editor):
    ra.date_acknowledged = timezone.now()
    if ra.considered not in (wm.RA_CONSIDERED, wm.RA_RECONSIDERED):
        ra.considered = wm.RA_CONSIDERED
        ra.date_considered = ra.date_acknowledged
    ra.save(update_fields=["date_acknowledged", "considered", "date_considered"])
    ra.review_round.recompute_status()
    notify(ra.reviewer, ra.submission, "Thank you for your review", "", email_subject="Thank you for your review",
           email_body=f"Thank you for completing the review of \"{ra.submission.current_publication.localized_title()}\".")


def upload_revision(submission, user, upload, genre=None):
    rnd = current_review_round(submission)
    f = sm.SubmissionFile.objects.create(
        submission=submission, file=upload, file_stage=sm.FILE_REVIEW_REVISION, name={"en": upload.name},
        genre=genre, uploader=user, review_round=rnd,
    )
    if rnd:
        rnd.recompute_status()  # -> revisions submitted / resubmitted, as determineStatus()
    submission.touch()
    log(submission, user, f"Revision uploaded: {upload.name}")
    for ed in editors_of(submission):
        notify(ed, submission, "Revisions uploaded by the author", workflow_url(submission))
    return f


# ---------------------------------------------------------------- publication


def publish_errors(publication):
    errors = []
    if not publication.localized_title():
        errors.append(tr("publication.required.title", "Title is required"))
    if not publication.issue_id:
        errors.append(translate("publication.required.issue"))
    if not publication.section_id:
        errors.append("Section is required")
    return errors


@transaction.atomic
def publish(publication, user):
    """Port of Repo::publication()->publish(): scheduled until its issue is published."""
    submission = publication.submission
    if publish_errors(publication):
        raise ValueError("; ".join(publish_errors(publication)))
    issue = publication.issue
    if issue.published:
        publication.status = sm.STATUS_PUBLISHED
        publication.date_published = publication.date_published or timezone.now().date()
    else:
        publication.status = sm.STATUS_SCHEDULED
    if not publication.copyright_year:
        publication.copyright_year = (issue.year if submission.journal.copyright_year_basis == "issue" and issue.year else timezone.now().year)
    if not publication.copyright_holder:
        if submission.journal.copyright_holder_type == "context":
            publication.copyright_holder = submission.journal.name
        else:
            publication.copyright_holder = {submission.locale: publication.author_string()}
    publication.save()
    submission.status = publication.status
    submission.current_publication = publication
    submission.save()
    log(submission, user, f"Publication v{publication.version} {'published' if publication.status == sm.STATUS_PUBLISHED else 'scheduled for publication'}")


@transaction.atomic
def unpublish(publication, user):
    publication.status = sm.STATUS_QUEUED
    publication.save(update_fields=["status"])
    sub = publication.submission
    latest = sub.publications.filter(status=sm.STATUS_PUBLISHED).exclude(pk=publication.pk).order_by("-version").first()
    sub.status = sm.STATUS_PUBLISHED if latest else sm.STATUS_QUEUED
    if latest:
        sub.current_publication = latest
    sub.save()
    log(sub, user, f"Publication v{publication.version} unpublished")


@transaction.atomic
def create_version(publication, user):
    """Create a new version (copy of metadata, authors and galleys)."""
    sub = publication.submission
    authors = list(publication.authors.all())
    galleys = list(publication.galleys.all())
    categories = list(publication.categories.all())
    new = sm.Publication.objects.get(pk=publication.pk)
    new.pk = None
    new.version = (sub.publications.aggregate(m=Max("version"))["m"] or 0) + 1
    new.status = sm.STATUS_QUEUED
    new.date_published = None
    new.primary_contact = None
    new.save()
    new.categories.set(categories)
    mapping = {}
    for a in authors:
        old_id = a.pk
        a.pk = None
        a.publication = new
        a.save()
        mapping[old_id] = a
    if publication.primary_contact_id in mapping:
        new.primary_contact = mapping[publication.primary_contact_id]
        new.save(update_fields=["primary_contact"])
    for g in galleys:
        g.pk = None
        g.publication = new
        g.save()
    sub.current_publication = new
    sub.save(update_fields=["current_publication"])
    log(sub, user, f"New version v{new.version} created")
    return new


@transaction.atomic
def publish_issue(issue, user=None):
    """Port of IssueService publish: publishes scheduled articles and makes it current."""
    issue.published = True
    issue.date_published = issue.date_published or timezone.now()
    issue.save()
    set_current_issue(issue)
    for pub in sm.Publication.objects.filter(issue=issue, status=sm.STATUS_SCHEDULED):
        pub.status = sm.STATUS_PUBLISHED
        pub.date_published = pub.date_published or issue.date_published.date()
        pub.save()
        sub = pub.submission
        sub.status = sm.STATUS_PUBLISHED
        sub.save(update_fields=["status"])
        log(sub, user, "Published with issue " + issue.identification())


@transaction.atomic
def unpublish_issue(issue, user=None):
    issue.published = False
    issue.is_current = False
    issue.save()
    for pub in sm.Publication.objects.filter(issue=issue, status=sm.STATUS_PUBLISHED):
        pub.status = sm.STATUS_SCHEDULED
        pub.save()
        sub = pub.submission
        sub.status = sm.STATUS_SCHEDULED
        sub.save(update_fields=["status"])


def set_current_issue(issue):
    issue.journal.issues.exclude(pk=issue.pk).update(is_current=False)
    issue.is_current = True
    issue.save(update_fields=["is_current"])


# ---------------------------------------------------------------- search


def search_articles(journal, query="", authors="", date_from=None, date_to=None):
    """Simplified port of ArticleSearch: matches title/abstract/keywords/authors/citations."""
    qs = sm.Submission.objects.filter(status=sm.STATUS_PUBLISHED, current_publication__status=sm.STATUS_PUBLISHED)
    if journal is not None:
        qs = qs.filter(journal=journal)
    for term in query.split():
        qs = qs.filter(
            Q(current_publication__title__icontains=term)
            | Q(current_publication__subtitle__icontains=term)
            | Q(current_publication__abstract__icontains=term)
            | Q(current_publication__keywords__icontains=term)
            | Q(current_publication__subjects__icontains=term)
            | Q(current_publication__disciplines__icontains=term)
            | Q(current_publication__citations_raw__icontains=term)
            | Q(current_publication__authors__given_name__icontains=term)
            | Q(current_publication__authors__family_name__icontains=term)
        )
    for term in authors.split():
        qs = qs.filter(Q(current_publication__authors__given_name__icontains=term) | Q(current_publication__authors__family_name__icontains=term) | Q(current_publication__authors__affiliation__icontains=term))
    if date_from:
        qs = qs.filter(current_publication__date_published__gte=date_from)
    if date_to:
        qs = qs.filter(current_publication__date_published__lte=date_to)
    return qs.select_related("current_publication", "journal").distinct().order_by("-current_publication__date_published", "-id")
