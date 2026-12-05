"""Editorial workflow pages — port of OJS WorkflowHandler / AuthorDashboardHandler."""
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import ROLE_ID_ASSISTANT, ROLE_ID_AUTHOR, ROLE_ID_MANAGER, ROLE_ID_REVIEWER, ROLE_ID_SUB_EDITOR, User, UserGroup
from backend.views.common import get_submission, journal_login_required, loc_set
from backend.views.submission import save_author_from_post
from core.i18n import tr, translate
from frontend.helpers import countries
from submissions import models as sm
from workflow import models as wm
from workflow import services

STAGE_TABS = [
    (sm.STAGE_SUBMISSION, "submission.submission"),
    (sm.STAGE_EXTERNAL_REVIEW, "submission.review"),
    (sm.STAGE_EDITING, "submission.copyediting"),
    (sm.STAGE_PRODUCTION, "submission.production"),
]
STAGE_FILES = {
    sm.STAGE_SUBMISSION: [sm.FILE_SUBMISSION],
    sm.STAGE_EXTERNAL_REVIEW: [sm.FILE_REVIEW_FILE, sm.FILE_REVIEW_REVISION],
    sm.STAGE_EDITING: [sm.FILE_FINAL, sm.FILE_COPYEDIT],
    sm.STAGE_PRODUCTION: [sm.FILE_PRODUCTION_READY, sm.FILE_PROOF],
}


def _back(request, sub, stage=None, anchor="", section=None):
    url = f"/{request.journal.path}/workflow/index/{sub.pk}"
    if section == "publication" and anchor:
        url += f"?section=publication&pub={anchor}"
        anchor = ""
    elif section:
        url += f"?section={section}"
    elif stage:
        url += f"?stage={stage}"
    return redirect(url + (f"#{anchor}" if anchor else ""))

# FileManager configurations (useFileManagerConfig.js): title, description, file stages per workflow stage
FILE_GROUPS = {
    sm.STAGE_SUBMISSION: [("submission.submit.submissionFiles", "fileManager.submissionFilesDescription", sm.FILE_SUBMISSION)],
    sm.STAGE_EXTERNAL_REVIEW: [
        ("fileManager.revisionsUploaded", "fileManager.revisionsUploadedDescription", sm.FILE_REVIEW_REVISION),
        ("fileManager.filesForReview", "fileManager.filesForReviewDescription", sm.FILE_REVIEW_FILE),
    ],
    sm.STAGE_EDITING: [
        ("submission.finalDraft", "fileManager.draftFilesDescription", sm.FILE_FINAL),
        ("fileManager.copyeditedFiles", "fileManager.copyeditedFilesDescription", sm.FILE_COPYEDIT),
    ],
    sm.STAGE_PRODUCTION: [("editor.submission.production.productionReadyFiles", "fileManager.productionReadyFilesDescription", sm.FILE_PRODUCTION_READY)],
}
STAGE_NAME_KEYS = {
    sm.STAGE_EXTERNAL_REVIEW: "workflow.review.externalReview",
    sm.STAGE_EDITING: "submission.copyediting",
    sm.STAGE_PRODUCTION: "submission.production",
}
# useWorkflowNavigationConfigOJS: getPublicationItemsEditorial()
PUBLICATION_ITEMS = [
    ("titleAbstract", "publication.titleAbstract"),
    ("contributors", "publication.contributors"),
    ("metadata", "article.metadata"),
    ("citations", "submission.citations"),
    ("galleys", "submission.layout.galleys"),
    ("license", "publication.publicationLicense"),
    ("issue", "issue.issue"),
]


AUTHOR_PUBLICATION_ITEMS = ["titleAbstract", "contributors", "metadata", "citations", "galleys"]


def _workflow_menu(sub, rounds, stage, round_obj, section, pub_section, base, author=False):
    """Side menu of the workflow page: Workflow (stages, review rounds) + Publication items."""
    stages = [
        (sm.STAGE_SUBMISSION, "manager.publication.submissionStage"),
        (sm.STAGE_EXTERNAL_REVIEW, "manager.publication.reviewStage"),
        (sm.STAGE_EDITING, "submission.copyediting"),
        (sm.STAGE_PRODUCTION, "manager.publication.productionStage"),
    ]
    stripe = {1: "desk-review", 3: "in-review", 4: "copyediting", 5: "production"}
    wf_items, title = [], ""
    for sid, key in stages:
        label = translate(key)
        active = section == "workflow" and sid == stage and not (sid == sm.STAGE_EXTERNAL_REVIEW and round_obj)
        item = {"label": label, "url": f"{base}?stage={sid}", "active": active,
                "stripe": stripe[sid] if sid == sub.stage_id else None, "children": []}
        if section == "workflow" and sid == stage:
            title = f"{translate('semicolon', label=translate('manager.workflow'))} {label}"
        if sid == sm.STAGE_EXTERNAL_REVIEW:
            for r in rounds:
                r_active = section == "workflow" and stage == sid and round_obj and r.pk == round_obj.pk
                item["children"].append({
                    "label": translate("workflow.reviewRoundN", number=r.round), "url": f"{base}?stage={sid}&round={r.pk}",
                    "active": r_active, "stripe": stripe[sid] if sub.stage_id == sid and r is rounds[-1] else None,
                })
                if r_active:
                    title = f"{translate('semicolon', label=translate('manager.workflow'))} {translate('submission.stage.externalReviewWithRound', round=r.round)}"
        wf_items.append(item)
    pub_items = []
    for name, key in PUBLICATION_ITEMS:
        if author and name not in AUTHOR_PUBLICATION_ITEMS:
            continue
        active = section == "publication" and pub_section == name
        pub_items.append({"label": translate(key), "url": f"{base}?section=publication&pub={name}", "active": active})
        if active:
            title = f"{translate('semicolon', label=translate('submission.publication'))} {translate(key)}"
    menu = [
        {"label": translate("manager.workflow"), "children": wf_items},
        {"label": translate("submission.publication"), "children": pub_items},
    ]
    return menu, title


def _reviewer_rows(assignments):
    """ReviewerManager status column: indicator + title/description/recommendation (useReviewerManagerConfig.js)."""
    from backend import dashboard as D
    from core.templatetags.ojs import date_short
    W = wm
    rows = []
    for ra in assignments:
        sid = ra.status_id
        title_key, desc, negative, rec = None, "", False, ""
        if sid == W.RA_STATUS_AWAITING_RESPONSE:
            title_key, desc = "editor.review.requestSent", translate("editor.review.responseDue", date=date_short(ra.date_response_due))
        elif sid == W.RA_STATUS_ACCEPTED:
            title_key, desc = "editor.review.requestAccepted", translate("editor.review.reviewDue", date=date_short(ra.date_due))
        elif sid == W.RA_STATUS_REVIEW_OVERDUE:
            title_key, negative, desc = "common.overdue", True, translate("editor.review.reviewDue", date=date_short(ra.date_due))
        elif sid == W.RA_STATUS_RESPONSE_OVERDUE:
            title_key, negative, desc = "common.overdue", True, translate("editor.review.responseDue", date=date_short(ra.date_response_due))
        elif sid == W.RA_STATUS_DECLINED:
            title_key = "editor.review.requestDeclined"
        elif sid == W.RA_STATUS_CANCELLED:
            title_key = "editor.review.requestCancelled"
        elif sid == W.RA_STATUS_REQUEST_RESEND:
            title_key, desc = "editor.review.ReviewerResendRequest", translate("editor.review.responseDue", date=date_short(ra.date_due))
        else:
            title_key = {W.RA_STATUS_COMPLETE: "common.complete", W.RA_STATUS_RECEIVED: "editor.review.reviewSubmitted",
                         W.RA_STATUS_THANKED: "editor.review.reviewerThanked", W.RA_STATUS_VIEWED: "editor.review.reviewViewed"}.get(sid)
            if ra.recommendation:
                rec = translate("submission.recommendation", recommendation=ra.recommendation_label())
        rows.append({"ra": ra, "ind": D.indicator(ra), "title": translate(title_key) if title_key else "", "description": desc,
                     "negative": negative, "recommendation": rec, "method": translate(ra.get_review_method_display())})
    return rows


def _with_notes(queries):
    out = list(queries)
    for q in out:
        q.note_list = list(q.notes.all())
    return out


def _stage_status(sub, stage, round_obj, rounds):
    """WorkflowSubmissionStatus.vue: heading + body for the selected stage."""
    heading = translate("common.status")
    if stage > sub.stage_id:
        return {"heading": heading, "body": translate("workflow.stageNotStarted", stage=translate(STAGE_NAME_KEYS.get(stage, "submission.submission")))}
    if stage < sub.stage_id:
        key = "workflow.submissionInFutureStage"
        if stage == sm.STAGE_EXTERNAL_REVIEW and round_obj and rounds and round_obj.pk != rounds[-1].pk:
            key = "workflow.submissionNextReviewRoundInFutureStage"
        return {"heading": heading, "body": translate(key, stage=translate(STAGE_NAME_KEYS.get(sub.stage_id, "submission.submission")))}
    if stage == sm.STAGE_EXTERNAL_REVIEW and round_obj:
        if rounds and round_obj.pk != rounds[-1].pk:
            return {"heading": heading, "body": translate("workflow.submissionInNextReviewRound")}
        return {"heading": translate("notification.type.roundStatusTitle", round=round_obj.round), "body": round_obj.status_label()}
    return None


@journal_login_required
def workflow_index(request, submission_id):
    sub = get_submission(request, submission_id)
    user = request.user
    if sub.is_incomplete:
        return redirect("submission_wizard", request.journal.path, sub.pk, sub.submission_progress or "details")
    is_editor = services.is_editor_of(user, sub) or services.is_recommend_only(user, sub)
    if not is_editor and services.is_author_of(user, sub) and not sub.stage_assignments.filter(user=user, user_group__role_id=ROLE_ID_ASSISTANT).exists():
        qs = request.META.get("QUERY_STRING")
        return redirect(f"/{request.journal.path}/authorDashboard/submission/{sub.pk}" + (f"?{qs}" if qs else ""))
    stage = int(request.GET.get("stage") or sub.stage_id)
    section = request.GET.get("section", "workflow")
    if section not in ("workflow", "publication", "activity"):
        section = "workflow"
    pub_section = request.GET.get("pub") or ("contributors" if request.GET.get("editAuthor") else "titleAbstract")
    pub = sub.current_publication
    rounds = list(sub.review_rounds.all())
    round_id = request.GET.get("round")
    current_round = next((r for r in rounds if str(r.pk) == round_id), rounds[-1] if rounds else None)
    if current_round:
        current_round.recompute_status()

    journal = request.journal
    round_obj = current_round if stage == sm.STAGE_EXTERNAL_REVIEW else None
    base = f"/{journal.path}/workflow/index/{sub.pk}"
    menu, menu_title = _workflow_menu(sub, rounds, stage, round_obj, section, pub_section, base)
    file_groups = []
    if stage <= sub.stage_id:
        for title_key, desc_key, fs in FILE_GROUPS.get(stage, []):
            qs = sub.files.filter(file_stage=fs).select_related("genre", "uploader")
            if stage == sm.STAGE_EXTERNAL_REVIEW:
                qs = qs.filter(review_round=current_round) if current_round else qs.none()
            file_groups.append({"title": translate(title_key), "description": translate(desc_key), "files": qs, "file_stage": fs})
    from backend import dashboard as D
    stage_key, stage_label = D.extended_stage(sub, rounds[-1] if rounds else None)
    stage_files = sub.files.filter(file_stage__in=STAGE_FILES.get(stage, [])).select_related("genre", "uploader")
    if stage == sm.STAGE_EXTERNAL_REVIEW and current_round:
        stage_files = stage_files.filter(review_round=current_round)

    reviewers_qs = User.objects.filter(group_memberships__user_group__journal=journal, group_memberships__user_group__role_id=ROLE_ID_REVIEWER).distinct()
    reviewers_qs = reviewers_qs.annotate(
        active_reviews=Count("review_assignments", filter=Q(review_assignments__date_completed__isnull=True, review_assignments__declined=False, review_assignments__cancelled=False)),
        completed_reviews=Count("review_assignments", filter=Q(review_assignments__date_completed__isnull=False)),
    ).exclude(pk__in=services.authors_of(sub).values("pk"))

    ctx = {
        "submission": sub, "publication": pub, "stage": stage, "stageTabs": STAGE_TABS, "section": section,
        "pubSection": pub_section, "workflowMenu": menu, "menuTitle": menu_title, "fileGroups": file_groups,
        "stageStatus": _stage_status(sub, stage, current_round, rounds), "stageKey": stage_key, "stageLabel": stage_label,
        "workflowBase": base,
        "isEditor": is_editor, "canDecide": services.is_editor_of(user, sub),
        "decisions": [(d, services.decision_label(d)) for d in services.available_decisions(sub, user)] if stage == sub.stage_id else [],
        "stageFiles": stage_files,
        "rounds": rounds, "currentRound": current_round,
        "reviewAssignments": current_round.assignments.select_related("reviewer").prefetch_related("comments", "files") if current_round else [],
        "reviewerRows": _reviewer_rows(current_round.assignments.select_related("reviewer").prefetch_related("comments", "files")) if current_round else [],
        "revisionFiles": sub.files.filter(file_stage=sm.FILE_REVIEW_REVISION, review_round=current_round) if current_round else [],
        "availableReviewers": reviewers_qs,
        "participants": sub.stage_assignments.select_related("user", "user_group"),
        "assignableGroups": journal.user_groups.filter(role_id__in=[ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR, ROLE_ID_ASSISTANT, ROLE_ID_AUTHOR]),
        "journalUsers": User.objects.filter(group_memberships__user_group__journal=journal).distinct().order_by("last_name", "username"),
        "queries": _with_notes(sub.queries.filter(stage_id=stage).prefetch_related("notes__user", "notes__files", "participants")) if stage else [],
        "decisionHistory": sub.decisions.select_related("editor"),
        "events": sub.events.select_related("user")[:50],
        "genres": journal.genres.filter(enabled=True),
        "uploadStages": _upload_stages(stage),
        "reviewMethods": [(k, translate(v)) for k, v in wm.REVIEW_METHOD_CHOICES],
        "defaultResponseDue": date.today() + timezone.timedelta(weeks=journal.num_weeks_per_response),
        "defaultReviewDue": date.today() + timezone.timedelta(weeks=journal.num_weeks_per_review),
        # publication tab
        "issues": journal.issues.all().order_by("published", "-year", "-volume", "-number"),
        "sections": journal.sections.all(),
        "categories": journal.categories.all(),
        "selectedCategories": set(pub.categories.values_list("pk", flat=True)),
        "authors": pub.authors.select_related("user_group"),
        "authorGroups": journal.user_groups.filter(role_id=ROLE_ID_AUTHOR),
        "editAuthor": pub.authors.filter(pk=request.GET.get("editAuthor") or 0).first(),
        "galleys": pub.galleys.select_related("submission_file"),
        "galleyFiles": sub.files.filter(file_stage__in=[sm.FILE_PROOF, sm.FILE_PRODUCTION_READY]),
        "publications": sub.publications.order_by("-version"),
        "publishErrors": services.publish_errors(pub),
        "countries": countries(),
        "locale": sub.locale,
        "keywordsString": ", ".join(pub.localized_keywords(sub.locale)),
        "canEditPublication": pub.status != sm.STATUS_PUBLISHED and (services.is_editor_of(user, sub) or sub.stage_assignments.filter(user=user, can_change_metadata=True).exists()),
    }
    return render(request, "backend/workflow.html", ctx)


def _upload_stages(stage):
    choices = dict(sm.FILE_STAGE_CHOICES)
    return [(fs, choices[fs]) for fs in STAGE_FILES.get(stage, [])]


@journal_login_required
@require_POST
def record_decision(request, submission_id, decision):
    sub = get_submission(request, submission_id, check="editor")
    try:
        services.record_decision(sub, request.user, decision, request.POST.get("message", ""), notify_authors=not request.POST.get("skipEmail"))
        messages.success(request, f"{tr('editor.submission.decision', 'Decision')}: {services.decision_label(decision)}")
    except PermissionError:
        raise PermissionDenied
    return _back(request, sub)


@journal_login_required
@require_POST
def add_reviewer(request, submission_id):
    sub = get_submission(request, submission_id, check="editor")
    if not services.is_editor_of(request.user, sub):
        raise PermissionDenied
    rnd = get_object_or_404(sub.review_rounds, pk=request.POST.get("reviewRoundId"))
    reviewer = get_object_or_404(User, pk=request.POST.get("reviewerId"))
    if services.is_author_of(reviewer, sub):
        messages.error(request, "The author cannot review their own submission")
        return _back(request, sub, sm.STAGE_EXTERNAL_REVIEW)
    services.assign_reviewer(
        rnd, reviewer, request.user, int(request.POST.get("reviewMethod") or request.journal.default_review_mode),
        request.POST.get("responseDueDate") or None, request.POST.get("reviewDueDate") or None, request.POST.get("personalMessage", ""),
    )
    messages.success(request, tr("editor.review.reviewerAssigned", f"Reviewer {reviewer.full_name} assigned"))
    return _back(request, sub, sm.STAGE_EXTERNAL_REVIEW)


@journal_login_required
@require_POST
def reviewer_action(request, submission_id, review_id, action):
    sub = get_submission(request, submission_id, check="editor")
    if not services.is_editor_of(request.user, sub):
        raise PermissionDenied
    ra = get_object_or_404(sub.review_assignments, pk=review_id)
    if action == "cancel":
        services.cancel_review(ra, request.user)
    elif action == "reinstate":
        ra.cancelled = False
        ra.save()
        ra.review_round.recompute_status()
    elif action == "thank":
        services.thank_reviewer(ra, request.user)
    elif action == "rate":
        ra.quality = int(request.POST.get("quality") or 0) or None
        ra.save(update_fields=["quality"])
    elif action == "reopen":
        ra.date_completed = None
        ra.step = 3
        ra.save()
        ra.review_round.recompute_status()
    return _back(request, sub, sm.STAGE_EXTERNAL_REVIEW)


@journal_login_required
@require_POST
def participant(request, submission_id):
    sub = get_submission(request, submission_id, check="editor")
    if not services.is_editor_of(request.user, sub):
        raise PermissionDenied
    if request.POST.get("action") == "remove":
        sub.stage_assignments.filter(pk=request.POST.get("stageAssignmentId")).delete()
    else:
        user = get_object_or_404(User, pk=request.POST.get("userId"))
        group = get_object_or_404(UserGroup, pk=request.POST.get("userGroupId"), journal=request.journal)
        wm.StageAssignment.objects.get_or_create(
            submission=sub, user=user, user_group=group,
            defaults={"recommend_only": bool(request.POST.get("recommendOnly")), "can_change_metadata": bool(request.POST.get("canChangeMetadata")) or group.permit_metadata_edit},
        )
        services.notify(user, sub, f"You have been assigned to \"{sub.current_publication.localized_title()}\" as {group.display_name}", services.workflow_url(sub),
                        email_subject="Submission assignment", email_body=request.POST.get("message") or None)
        services.log(sub, request.user, f"{user.full_name} assigned as {group.display_name}")
    return _back(request, sub, request.POST.get("stage"))


@journal_login_required
@require_POST
def upload_file(request, submission_id):
    sub = get_submission(request, submission_id)
    upload = request.FILES.get("file")
    file_stage = int(request.POST.get("fileStage") or sm.FILE_SUBMISSION)
    is_editor = services.is_editor_of(request.user, sub)
    if not upload:
        messages.error(request, tr("common.uploadFailed", "No file uploaded"))
        return _back(request, sub, request.POST.get("stage"))
    if file_stage == sm.FILE_REVIEW_REVISION and services.is_author_of(request.user, sub) and not is_editor:
        services.upload_revision(sub, request.user, upload, request.journal.genres.filter(pk=request.POST.get("genreId") or 0).first())
        return redirect(f"/{request.journal.path}/authorDashboard/submission/{sub.pk}?stage={sm.STAGE_EXTERNAL_REVIEW}")
    if not (is_editor or sub.stage_assignments.filter(user=request.user, user_group__role_id=ROLE_ID_ASSISTANT).exists()):
        raise PermissionDenied
    rnd = services.current_review_round(sub) if file_stage in (sm.FILE_REVIEW_FILE, sm.FILE_REVIEW_REVISION) else None
    sm.SubmissionFile.objects.create(
        submission=sub, file=upload, file_stage=file_stage, name={sub.locale: upload.name}, uploader=request.user,
        genre=request.journal.genres.filter(pk=request.POST.get("genreId") or 0).first(), review_round=rnd,
    )
    services.log(sub, request.user, f"File uploaded: {upload.name}")
    sub.touch()
    return _back(request, sub, request.POST.get("stage"))


@journal_login_required
@require_POST
def delete_file(request, submission_id, file_id):
    sub = get_submission(request, submission_id, check="editor")
    if not services.is_editor_of(request.user, sub):
        raise PermissionDenied
    f = get_object_or_404(sub.files, pk=file_id)
    services.log(sub, request.user, f"File removed: {f}")
    f.delete()
    return _back(request, sub, request.POST.get("stage"))


@journal_login_required
@require_POST
def select_review_files(request, submission_id):
    """Editor picks which submission files reviewers can see in the current round."""
    sub = get_submission(request, submission_id, check="editor")
    rnd = services.current_review_round(sub)
    if not rnd:
        raise Http404
    for f in sub.files.filter(pk__in=request.POST.getlist("fileIds")):
        if not sub.files.filter(file_stage=sm.FILE_REVIEW_FILE, review_round=rnd, source_file=f).exists():
            sm.SubmissionFile.objects.create(submission=sub, file=f.file.name, file_stage=sm.FILE_REVIEW_FILE, genre=f.genre, name=f.name, uploader=request.user, source_file=f, review_round=rnd)
    return _back(request, sub, sm.STAGE_EXTERNAL_REVIEW)


@journal_login_required
def download_file(request, file_id):
    f = get_object_or_404(sm.SubmissionFile.objects.select_related("submission"), pk=file_id, submission__journal=request.journal)
    sub, user = f.submission, request.user
    allowed = services.can_access_workflow(user, sub)
    if not allowed:
        # Reviewers may download the files of their round once they accepted.
        ra = sub.review_assignments.filter(reviewer=user, declined=False, cancelled=False, date_confirmed__isnull=False).first()
        allowed = bool(ra and f.file_stage == sm.FILE_REVIEW_FILE and f.review_round_id == ra.review_round_id) or (ra and f.review_assignment_id == ra.pk)
    if allowed and services.is_author_of(user, sub) and not services.is_editor_of(user, sub):
        # Authors never see reviewer identity-bearing attachments unless marked viewable.
        if f.file_stage == sm.FILE_REVIEW_ATTACHMENT and not f.viewable:
            allowed = False
    if not allowed:
        raise PermissionDenied
    if not f.file or not f.file.storage.exists(f.file.name):
        raise Http404("The file is missing from storage")
    return FileResponse(f.file.open("rb"), as_attachment=True, filename=f.filename)


@journal_login_required
@require_POST
def toggle_attachment_visible(request, submission_id, file_id):
    sub = get_submission(request, submission_id, check="editor")
    f = get_object_or_404(sub.files, pk=file_id, file_stage=sm.FILE_REVIEW_ATTACHMENT)
    f.viewable = not f.viewable
    f.save(update_fields=["viewable"])
    return _back(request, sub, sm.STAGE_EXTERNAL_REVIEW)


@journal_login_required
@require_POST
def query(request, submission_id):
    """Discussions (OJS "queries")."""
    sub = get_submission(request, submission_id, check="author")
    action = request.POST.get("action")
    if action == "reply":
        q = get_object_or_404(sub.queries, pk=request.POST.get("queryId"))
        if not (services.is_editor_of(request.user, sub) or q.participants.filter(pk=request.user.pk).exists()):
            raise PermissionDenied
        note = wm.QueryNote.objects.create(query=q, user=request.user, contents=request.POST.get("contents", ""))
        if request.FILES.get("file"):
            sm.SubmissionFile.objects.create(submission=sub, file=request.FILES["file"], file_stage=sm.FILE_QUERY, name={sub.locale: request.FILES["file"].name}, uploader=request.user, query_note=note)
        for p in q.participants.exclude(pk=request.user.pk):
            services.notify(p, sub, f"New reply in discussion \"{q.subject}\"", services.workflow_url(sub))
    elif action == "close":
        q = get_object_or_404(sub.queries, pk=request.POST.get("queryId"))
        q.closed = not q.closed
        q.save()
    else:
        stage = int(request.POST.get("stage") or sub.stage_id)
        q = wm.Query.objects.create(submission=sub, stage_id=stage, subject=request.POST.get("subject", "")[:255] or "Discussion")
        ids = set(request.POST.getlist("participantIds")) | {str(request.user.pk)}
        q.participants.set(User.objects.filter(pk__in=ids, stage_assignments__submission=sub).distinct() | User.objects.filter(pk=request.user.pk))
        wm.QueryNote.objects.create(query=q, user=request.user, contents=request.POST.get("contents", ""))
        for p in q.participants.exclude(pk=request.user.pk):
            services.notify(p, sub, f"New discussion: \"{q.subject}\"", services.workflow_url(sub), email_subject=q.subject, email_body=request.POST.get("contents", ""))
    sub.touch()
    if services.is_author_of(request.user, sub) and not services.is_editor_of(request.user, sub):
        return redirect(f"/{request.journal.path}/authorDashboard/submission/{sub.pk}?stage={request.POST.get('stage') or sub.stage_id}#discussions")
    return _back(request, sub, request.POST.get("stage"))


# ------------------------------------------------------------------ publication tab


def _check_pub_edit(request, sub):
    if not (services.is_editor_of(request.user, sub) or sub.stage_assignments.filter(user=request.user, can_change_metadata=True).exists()):
        raise PermissionDenied


@journal_login_required
@require_POST
def publication_save(request, submission_id):
    sub = get_submission(request, submission_id)
    _check_pub_edit(request, sub)
    pub = sub.current_publication
    if pub.status == sm.STATUS_PUBLISHED:
        messages.error(request, tr("publication.editDisabled", "This version has been published and can not be edited."))
        return _back(request, sub, section="publication")
    p, loc, part = request.POST, sub.locale, request.POST.get("part")
    if part == "titleAbstract":
        pub.prefix = loc_set(pub.prefix, loc, p.get("prefix", "").strip())
        pub.title = loc_set(pub.title, loc, p.get("title", "").strip())
        pub.subtitle = loc_set(pub.subtitle, loc, p.get("subtitle", "").strip())
        pub.abstract = loc_set(pub.abstract, loc, p.get("abstract", "").strip())
    elif part == "metadata":
        pub.keywords = loc_set(pub.keywords, loc, [k.strip() for k in p.get("keywords", "").split(",") if k.strip()])
        pub.subjects = loc_set(pub.subjects, loc, p.get("subjects", "").strip())
        pub.disciplines = loc_set(pub.disciplines, loc, p.get("disciplines", "").strip())
        pub.data_availability = loc_set(pub.data_availability, loc, p.get("dataAvailability", "").strip())
    elif part == "citations":
        pub.citations_raw = p.get("citationsRaw", "")
    elif part == "license":
        pub.copyright_holder = loc_set(pub.copyright_holder, loc, p.get("copyrightHolder", "").strip())
        pub.copyright_year = int(p["copyrightYear"]) if p.get("copyrightYear", "").isdigit() else None
        pub.license_url = p.get("licenseUrl", "").strip()
    elif part == "issue":
        pub.issue = request.journal.issues.filter(pk=p.get("issueId") or 0).first()
        pub.section = request.journal.sections.filter(pk=p.get("sectionId") or 0).first() or pub.section
        pub.pages = p.get("pages", "").strip()
        pub.url_path = p.get("urlPath", "").strip()
        pub.date_published = p.get("datePublished") or None
        pub.seq = int(p.get("seq") or 0)
        pub.categories.set(request.journal.categories.filter(pk__in=p.getlist("categoryIds")))
        if request.FILES.get("coverImage"):
            pub.cover_image = request.FILES["coverImage"]
        if p.get("doi") is not None:
            pub.doi = p.get("doi", "").strip()
    pub.save()
    services.log(sub, request.user, f"Publication metadata updated ({part})")
    messages.success(request, translate("common.changesSaved"))
    return _back(request, sub, section="publication", anchor=part or "")


@journal_login_required
@require_POST
def contributor(request, submission_id):
    sub = get_submission(request, submission_id)
    _check_pub_edit(request, sub)
    pub = sub.current_publication
    action = request.POST.get("action")
    if action in ("add", "edit"):
        author = pub.authors.filter(pk=request.POST.get("authorId") or 0).first() if action == "edit" else sm.Author(publication=pub, seq=pub.authors.count())
        if author is None:
            raise Http404
        save_author_from_post(author, request.POST, sub.locale, request.journal)
    elif action == "delete":
        pub.authors.filter(pk=request.POST.get("authorId")).delete()
    elif action == "primary":
        pub.primary_contact = pub.authors.filter(pk=request.POST.get("authorId")).first()
        pub.save(update_fields=["primary_contact"])
    elif action in ("up", "down"):
        authors = list(pub.authors.all())
        idx = next((i for i, a in enumerate(authors) if str(a.pk) == request.POST.get("authorId")), None)
        if idx is not None:
            j = idx - 1 if action == "up" else idx + 1
            if 0 <= j < len(authors):
                authors[idx], authors[j] = authors[j], authors[idx]
                for i, a in enumerate(authors):
                    if a.seq != i:
                        a.seq = i
                        a.save(update_fields=["seq"])
    if request.POST.get("returnTo") == "wizard":
        return redirect("submission_wizard", request.journal.path, sub.pk, "contributors")
    return _back(request, sub, section="publication", anchor="contributors")


@journal_login_required
@require_POST
def galley(request, submission_id):
    sub = get_submission(request, submission_id)
    _check_pub_edit(request, sub)
    pub = sub.current_publication
    action = request.POST.get("action")
    if action == "delete":
        pub.galleys.filter(pk=request.POST.get("galleyId")).delete()
    else:
        f = None
        if request.FILES.get("file"):
            upload = request.FILES["file"]
            f = sm.SubmissionFile.objects.create(
                submission=sub, file=upload, file_stage=sm.FILE_PROOF, name={sub.locale: upload.name}, uploader=request.user,
                genre=request.journal.genres.filter(pk=request.POST.get("genreId") or 0).first() or request.journal.genres.filter(entry_key="SUBMISSION").first(),
            )
        elif request.POST.get("fileId"):
            f = sub.files.filter(pk=request.POST["fileId"]).first()
        sm.Galley.objects.create(
            publication=pub, label=request.POST.get("label", "PDF")[:255] or "PDF", locale=request.POST.get("locale") or sub.locale,
            submission_file=f, url_remote=request.POST.get("urlRemote", "").strip(), url_path=request.POST.get("urlPath", "").strip(),
            seq=pub.galleys.count(),
        )
        services.log(sub, request.user, "Galley created")
    return _back(request, sub, section="publication", anchor="galleys")


@journal_login_required
@require_POST
def publish(request, submission_id):
    sub = get_submission(request, submission_id, check="editor")
    if not services.is_editor_of(request.user, sub):
        raise PermissionDenied
    action = request.POST.get("action", "publish")
    pub = sub.current_publication
    if action == "publish":
        errors = services.publish_errors(pub)
        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            services.publish(pub, request.user)
            messages.success(request, tr("publication.publish.success", "Published") if pub.status == sm.STATUS_PUBLISHED else tr("publication.scheduledIn", "Scheduled for publication in {$issueName}", issueName=pub.issue.identification(), issueUrl="").replace("{$issueName}", pub.issue.identification()))
    elif action == "unpublish":
        services.unpublish(pub, request.user)
    elif action == "version":
        services.create_version(pub, request.user)
    return _back(request, sub, section="publication")


# ------------------------------------------------------------------ author dashboard


@journal_login_required
def author_dashboard(request, submission_id):
    """OJS 3.5 shows authors the same WorkflowPage, configured by workflowConfigAuthorOJS.js."""
    sub = get_submission(request, submission_id, check="author")
    if sub.is_incomplete:
        return redirect("submission_wizard", request.journal.path, sub.pk, sub.submission_progress or "details")
    journal, user = request.journal, request.user
    pub = sub.current_publication
    loc = sub.locale
    stage = int(request.GET.get("stage") or sub.stage_id)
    section = request.GET.get("section", "workflow")
    if section not in ("workflow", "publication"):
        section = "workflow"
    pub_section = request.GET.get("pub") or ("contributors" if request.GET.get("editAuthor") else "titleAbstract")
    if pub_section not in AUTHOR_PUBLICATION_ITEMS:
        pub_section = "titleAbstract"
    rounds = list(sub.review_rounds.all())
    current_round = next((r for r in rounds if str(r.pk) == request.GET.get("round")), rounds[-1] if rounds else None)
    round_obj = current_round if stage == sm.STAGE_EXTERNAL_REVIEW else None
    base = f"/{journal.path}/authorDashboard/submission/{sub.pk}"
    menu, menu_title = _workflow_menu(sub, rounds, stage, round_obj, section, pub_section, base, author=True)

    # FileManager namespaces for authors: SUBMISSION_FILES, WORKFLOW_REVIEW_REVISIONS, COPYEDITED_FILES
    author_groups = {
        sm.STAGE_SUBMISSION: [("submission.submit.submissionFiles", "fileManager.submissionFilesDescription", sm.FILE_SUBMISSION)],
        sm.STAGE_EXTERNAL_REVIEW: [("fileManager.revisionsUploaded", "fileManager.revisionsUploadedDescription", sm.FILE_REVIEW_REVISION)],
        sm.STAGE_EDITING: [("fileManager.copyeditedFiles", "fileManager.copyeditedFilesDescription", sm.FILE_COPYEDIT)],
    }
    file_groups = []
    if stage <= sub.stage_id:
        for title_key, desc_key, fs in author_groups.get(stage, []):
            qs = sub.files.filter(file_stage=fs).select_related("genre", "uploader")
            if stage == sm.STAGE_EXTERNAL_REVIEW:
                qs = qs.filter(review_round=current_round) if current_round else qs.none()
            file_groups.append({"title": translate(title_key), "description": translate(desc_key), "files": qs, "file_stage": fs})

    # Reviews: listed redacted; "Read Review" only once the editor made a decision on the round
    decided_rounds = set(sub.decisions.exclude(review_round=None).values_list("review_round_id", flat=True))
    reviewer_rows = []
    if round_obj:
        open_or_done = [ra for ra in round_obj.assignments.select_related("reviewer").prefetch_related("comments", "files")
                        if not ra.declined and not ra.cancelled]
        for i, ra in enumerate(open_or_done, 1):
            name = ra.reviewer.full_name if ra.review_method == wm.REVIEW_METHOD_OPEN else f"{translate('user.role.reviewer')} {i}"
            reviewer_rows.append({"ra": ra, "name": name, "method": translate(ra.get_review_method_display()),
                                  "can_read": ra.status_id in (wm.RA_STATUS_COMPLETE, wm.RA_STATUS_THANKED, wm.RA_STATUS_RECEIVED, wm.RA_STATUS_VIEWED)
                                  and ra.review_round_id in decided_rounds})

    recommend = [wm.DECISION_RECOMMEND_ACCEPT, wm.DECISION_RECOMMEND_PENDING_REVISIONS, wm.DECISION_RECOMMEND_RESUBMIT, wm.DECISION_RECOMMEND_DECLINE]
    notifications = sub.decisions.exclude(decision__in=recommend).select_related("editor").order_by("-date_decided")
    if stage == sm.STAGE_EXTERNAL_REVIEW:
        notifications = notifications.filter(review_round=round_obj) if round_obj else notifications.none()
    else:
        notifications = notifications.none()  # WorkflowListingEmails is shown on the review stage only

    from backend import dashboard as D
    stage_key, stage_label = D.extended_stage(sub, rounds[-1] if rounds else None)
    status = _stage_status(sub, stage, current_round, rounds)
    if stage == sm.STAGE_SUBMISSION and sub.stage_id == sm.STAGE_SUBMISSION:
        status = None  # authors see no status box while the submission is in desk review
    can_upload_revisions = (round_obj is not None and sub.stage_id == sm.STAGE_EXTERNAL_REVIEW and round_obj.pk == rounds[-1].pk
                            and round_obj.status in (wm.ROUND_STATUS_REVISIONS_REQUESTED, wm.ROUND_STATUS_RESUBMIT_FOR_REVIEW, wm.ROUND_STATUS_REVISIONS_SUBMITTED))
    ctx = {
        "isAuthorView": True, "submission": sub, "publication": pub, "stage": stage, "section": section,
        "pubSection": pub_section, "workflowMenu": menu, "menuTitle": menu_title, "fileGroups": file_groups,
        "stageStatus": status, "stageKey": stage_key, "stageLabel": stage_label, "workflowBase": base,
        "isEditor": False, "canDecide": False, "decisions": [],
        "rounds": rounds, "currentRound": current_round, "authorReviewerRows": reviewer_rows,
        "authorNotifications": notifications, "canUploadRevisions": can_upload_revisions,
        "queries": _with_notes(sub.queries.filter(stage_id=stage, participants=user).prefetch_related("notes__user", "notes__files", "participants")),
        "queryEditors": services.editors_of(sub),
        "genres": journal.genres.filter(enabled=True),
        # publication sections
        "issues": [], "sections": journal.sections.all(), "categories": journal.categories.all(),
        "selectedCategories": set(pub.categories.values_list("pk", flat=True)),
        "authors": pub.authors.select_related("user_group"),
        "authorGroups": journal.user_groups.filter(role_id=ROLE_ID_AUTHOR),
        "editAuthor": pub.authors.filter(pk=request.GET.get("editAuthor") or 0).first(),
        "galleys": pub.galleys.select_related("submission_file"), "galleyFiles": [],
        "publications": sub.publications.order_by("-version"), "publishErrors": [],
        "countries": countries(), "locale": loc, "keywordsString": ", ".join(pub.localized_keywords(loc)),
        "canEditPublication": pub.status != sm.STATUS_PUBLISHED and sub.stage_assignments.filter(user=user, can_change_metadata=True).exists(),
    }
    return render(request, "backend/workflow.html", ctx)
