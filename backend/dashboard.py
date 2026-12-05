"""Port of the OJS 3.5 dashboards (lib/pkp/classes/submission/DashboardView.php,
Repository::getDashboardViews(), submission/Collector filters and the ui-library
dashboard cells: extended stage, editorial activity, review indicators).

Three pages, as in OJS: dashboard/editorial, dashboard/mySubmissions,
dashboard/reviewAssignments. Each page has "views" (filtered lists) with counts.
"""
from dataclasses import dataclass, field
from datetime import timedelta

from django.db.models import Count, Exists, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from accounts.models import ROLE_ID_ASSISTANT, ROLE_ID_AUTHOR, ROLE_ID_MANAGER, ROLE_ID_REVIEWER, ROLE_ID_SITE_ADMIN, ROLE_ID_SUB_EDITOR
from core.i18n import translate
from submissions import models as sm
from workflow import models as wm

EDITORIAL_ROLES = [ROLE_ID_SITE_ADMIN, ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR, ROLE_ID_ASSISTANT]
EDITOR_ROLES = [ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR]
REVIEW_STAGES = [sm.STAGE_EXTERNAL_REVIEW]  # Application::getReviewStages() in OJS
REVIEWS_REQUIRED_COUNT = 1  # Context::REVIEWS_REQUIRED_COUNT (numReviewsPerSubmission default)
PER_PAGE = 30

PAGE_EDITORIAL, PAGE_MY_SUBMISSIONS, PAGE_REVIEW_ASSIGNMENTS = "editorial", "mySubmissions", "reviewAssignments"


# --------------------------------------------------------------- collector
def _current_round(stage_ref="stage_id"):
    """Latest review round of the submission's active stage (agrr subquery in Collector)."""
    return wm.ReviewRound.objects.filter(submission=OuterRef("pk"), stage_id=OuterRef(stage_ref)).order_by("-round").values("pk")[:1]


def _ra_in_current_round(**filters):
    return wm.ReviewAssignment.objects.filter(review_round=OuterRef("cur_round_id"), **filters)


def assigned_to(qs, user, role_ids=None):
    """Collector::assignedTo(): stage assignment (optionally with given roles) or, without roles, a review assignment."""
    sa = wm.StageAssignment.objects.filter(submission=OuterRef("pk"), user=user)
    if role_ids:
        sa = sa.filter(user_group__role_id__in=role_ids)
        return qs.filter(Exists(sa))
    ra = wm.ReviewAssignment.objects.filter(submission=OuterRef("pk"), reviewer=user, declined=False, cancelled=False)
    return qs.filter(Exists(sa) | Exists(ra))


def submissions(journal):
    return sm.Submission.objects.filter(journal=journal).annotate(cur_round_id=Subquery(_current_round()))


def f_status(qs, *statuses):
    return qs.filter(status__in=statuses)


def f_unassigned(qs):
    eds = wm.StageAssignment.objects.filter(submission=OuterRef("pk"), user_group__role_id__in=EDITOR_ROLES)
    return qs.filter(date_submitted__isnull=False).exclude(Exists(eds))


def f_review_stage(qs):
    return qs.filter(stage_id__in=REVIEW_STAGES)


def f_needs_reviews(qs, limit=REVIEWS_REQUIRED_COUNT):
    """Fewer considered/acknowledged reviews in the current round than required (filterByNumReviewsConfirmedLimit)."""
    confirmed = (_ra_in_current_round().filter(Q(date_considered__isnull=False) | Q(date_acknowledged__isnull=False))
                 .order_by().values("review_round").annotate(c=Count("pk")).values("c")[:1])
    return f_review_stage(qs).annotate(n_confirmed=Coalesce(Subquery(confirmed, output_field=IntegerField()), 0)).filter(n_confirmed__lt=limit)


def f_awaiting_reviews(qs):
    return f_review_stage(qs).filter(Exists(_ra_in_current_round(date_completed__isnull=True, cancelled=False, declined=False)))


def f_reviews_submitted(qs):
    return f_review_stage(qs).filter(Exists(_ra_in_current_round(date_completed__isnull=False)))


def f_reviews_overdue(qs):
    today = timezone.localdate()
    late = _ra_in_current_round(declined=False, cancelled=False).filter(
        Q(date_due__lte=today, date_completed__isnull=True) | Q(date_response_due__lte=today, date_confirmed__isnull=True))
    return f_review_stage(qs).filter(Exists(late))


def f_round_status(qs, *statuses):
    rr = wm.ReviewRound.objects.filter(pk=OuterRef("cur_round_id"), status__in=statuses)
    return f_review_stage(qs).filter(Exists(rr))


@dataclass
class View:
    id: str
    label_key: str
    roles: list
    build: object  # callable(base_qs) -> queryset
    label_params: dict = field(default_factory=dict)
    show_count: bool = True
    count: int = 0

    @property
    def name(self):
        return translate(self.label_key, **self.label_params)


def user_roles(user, journal):
    roles = set(user.role_ids(journal))
    if user.is_superuser:
        roles.add(ROLE_ID_SITE_ADMIN)
    return roles


def editorial_views(journal, user):
    """Repository::getDashboardViews() with roles [manager, admin, sub-editor, assistant]."""
    roles = user_roles(user, journal) & set(EDITORIAL_ROLES)
    can_all = bool(roles & {ROLE_ID_SITE_ADMIN, ROLE_ID_MANAGER})
    sel = sorted(roles)

    def scoped(fn):
        return (lambda qs: fn(qs)) if can_all else (lambda qs: fn(assigned_to(qs, user, sel)))

    queued = lambda qs: f_status(qs, sm.STATUS_QUEUED)
    views = [
        View("assigned-to-me", "submission.dashboard.view.assigned", EDITORIAL_ROLES, lambda qs: assigned_to(queued(qs), user, sel)),
        View("active", "submission.dashboard.view.active", EDITORIAL_ROLES, scoped(queued)),
        View("needs-editor", "submission.dashboard.view.needsEditor", [ROLE_ID_SITE_ADMIN, ROLE_ID_MANAGER], lambda qs: f_unassigned(queued(qs))),
        View("initial-review", "submission.dashboard.view.submissionStageAll", EDITORIAL_ROLES, scoped(lambda qs: queued(qs).filter(stage_id=sm.STAGE_SUBMISSION))),
        View("needs-reviews", "submission.dashboard.view.needsReviews", EDITORIAL_ROLES, scoped(lambda qs: f_needs_reviews(queued(qs)))),
        View("awaiting-reviews", "submission.dashboard.view.awaitingReviews", EDITORIAL_ROLES, scoped(lambda qs: f_awaiting_reviews(queued(qs)))),
        View("reviews-submitted", "submission.dashboard.view.reviewsSubmitted", EDITORIAL_ROLES, scoped(lambda qs: f_reviews_submitted(queued(qs)))),
        View("reviews-overdue", "submission.dashboard.view.reviewsOverdue", EDITORIAL_ROLES, scoped(lambda qs: f_reviews_overdue(queued(qs)))),
        View("revisions-submitted", "submission.dashboard.view.revisionsSubmitted", EDITORIAL_ROLES, scoped(lambda qs: f_round_status(queued(qs), wm.ROUND_STATUS_REVISIONS_SUBMITTED))),
        View("external-review", "submission.dashboard.view.reviewAll", EDITORIAL_ROLES, scoped(lambda qs: queued(qs).filter(stage_id=sm.STAGE_EXTERNAL_REVIEW))),
        View("copyediting", "submission.dashboard.view.copyediting", EDITORIAL_ROLES, scoped(lambda qs: queued(qs).filter(stage_id=sm.STAGE_EDITING))),
        View("production", "submission.dashboard.view.production", EDITORIAL_ROLES, scoped(lambda qs: queued(qs).filter(stage_id=sm.STAGE_PRODUCTION))),
        View("scheduled", "submission.dashboard.view.scheduled", EDITORIAL_ROLES, scoped(lambda qs: f_status(qs, sm.STATUS_SCHEDULED))),
        View("published", "submission.dashboard.view.published", EDITORIAL_ROLES, scoped(lambda qs: f_status(qs, sm.STATUS_PUBLISHED))),
        View("declined", "submission.dashboard.view.declined", [ROLE_ID_SITE_ADMIN, ROLE_ID_MANAGER], scoped(lambda qs: f_status(qs, sm.STATUS_DECLINED))),
        View("deleted", "submission.dashboard.view.deleted", [ROLE_ID_SITE_ADMIN, ROLE_ID_MANAGER], lambda qs: f_status(qs, sm.STATUS_DELETED), show_count=False),
    ]
    return [v for v in views if roles & set(v.roles)]


def author_views(journal, user):
    if ROLE_ID_AUTHOR not in user_roles(user, journal) and not wm.StageAssignment.objects.filter(user=user, submission__journal=journal, user_group__role_id=ROLE_ID_AUTHOR).exists():
        return []
    mine = lambda qs: assigned_to(qs, user, [ROLE_ID_AUTHOR])
    return [
        View("active", "submission.dashboard.view.active", [ROLE_ID_AUTHOR], lambda qs: mine(f_status(qs, sm.STATUS_QUEUED))),
        View("revisions-requested", "submission.dashboard.view.revisionsRequested", [ROLE_ID_AUTHOR], lambda qs: f_round_status(mine(f_status(qs, sm.STATUS_QUEUED)), wm.ROUND_STATUS_REVISIONS_REQUESTED, wm.ROUND_STATUS_RESUBMIT_FOR_REVIEW)),
        View("revisions-submitted", "submission.list.revisionsSubmitted", [ROLE_ID_AUTHOR], lambda qs: f_round_status(mine(f_status(qs, sm.STATUS_QUEUED)), wm.ROUND_STATUS_REVISIONS_SUBMITTED)),
        View("incomplete-submissions", "submission.dashboard.view.incompleteSubmissions", [ROLE_ID_AUTHOR], lambda qs: mine(qs).exclude(submission_progress="").exclude(status=sm.STATUS_DELETED)),
        View("scheduled", "submission.dashboard.view.scheduled", [ROLE_ID_AUTHOR], lambda qs: mine(f_status(qs, sm.STATUS_SCHEDULED))),
        View("published", "submission.dashboard.view.published", [ROLE_ID_AUTHOR], lambda qs: mine(f_status(qs, sm.STATUS_PUBLISHED))),
        View("declined", "submission.dashboard.view.declined", [ROLE_ID_AUTHOR], lambda qs: mine(f_status(qs, sm.STATUS_DECLINED))),
    ]


def review_assignments(journal, user):
    return wm.ReviewAssignment.objects.filter(reviewer=user, submission__journal=journal).select_related(
        "submission__current_publication", "review_round")


def reviewer_views(journal, user):
    """reviewAssignment\\Collector filters for the reviewer's own assignments."""
    if ROLE_ID_REVIEWER not in user_roles(user, journal) and not wm.ReviewAssignment.objects.filter(reviewer=user, submission__journal=journal).exists():
        return []
    from django.db.models import F

    open_ = Q(declined=False, cancelled=False)
    return [
        View("reviewer-action-required", "submission.dashboard.view.reviewAssignments.actionRequired", [ROLE_ID_REVIEWER],
             lambda qs: qs.filter(open_, date_completed__isnull=True, submission__stage_id=F("stage_id"))),
        View("reviewer-assignments-all", "submission.dashboard.view.reviewAssignments.all", [ROLE_ID_REVIEWER],
             lambda qs: qs.filter(open_).filter(Q(submission__stage_id=F("stage_id")) | (~Q(submission__status=sm.STATUS_PUBLISHED) & Q(date_completed__isnull=False)))),
        View("reviewer-assignments-completed", "submission.dashboard.view.reviewAssignments.completed", [ROLE_ID_REVIEWER],
             lambda qs: qs.filter(date_completed__isnull=False).exclude(submission__status=sm.STATUS_PUBLISHED).exclude(submission__stage_id=sm.STAGE_SUBMISSION)),
        View("reviewer-assignments-declined", "submission.dashboard.view.reviewAssignments.declined", [ROLE_ID_REVIEWER], lambda qs: qs.filter(declined=True)),
        View("reviewer-assignments-published", "submission.dashboard.view.reviewAssignments.published", [ROLE_ID_REVIEWER],
             lambda qs: qs.filter(date_completed__isnull=False, submission__status=sm.STATUS_PUBLISHED)),
        View("reviewer-assignments-archived", "submission.dashboard.view.reviewAssignments.archived", [ROLE_ID_REVIEWER],
             lambda qs: qs.filter(date_completed__isnull=True, submission__stage_id__in=[sm.STAGE_EDITING, sm.STAGE_PRODUCTION])),
    ]


# ------------------------------------------------------------------ filters
def apply_filters(qs, params):
    """PKPSubmissionFilters + search (Collector::searchPhrase)."""
    q = (params.get("searchPhrase") or "").strip()
    if q:
        cond = Q(current_publication__title__icontains=q) | Q(current_publication__authors__given_name__icontains=q) | Q(current_publication__authors__family_name__icontains=q) | Q(current_publication__authors__email__icontains=q)
        if q.isdigit():
            cond |= Q(pk=int(q))
        qs = qs.filter(cond).distinct()
    ids = lambda key: [int(x) for x in params.getlist(key) if str(x).isdigit()]
    if ids("sectionIds"):
        qs = qs.filter(current_publication__section_id__in=ids("sectionIds"))
    if ids("issueIds"):
        qs = qs.filter(current_publication__issue_id__in=ids("issueIds"))
    if ids("categoryIds"):
        qs = qs.filter(current_publication__categories__in=ids("categoryIds")).distinct()
    if ids("assignedTo"):
        sa = wm.StageAssignment.objects.filter(submission=OuterRef("pk"), user_id__in=ids("assignedTo"))
        qs = qs.filter(Exists(sa))
    days = params.get("daysInactive")
    if days and days.isdigit() and int(days) > 0:
        qs = qs.filter(date_last_activity__lt=timezone.now() - timedelta(days=int(days)))
    return qs


SORTS = {"id": "pk", "lastActivity": "date_last_activity", "dateSubmitted": "date_submitted"}


def apply_sort(qs, column, direction):
    col = SORTS.get(column, "date_submitted")
    return qs.order_by(("-" if direction != "asc" else "") + col, "-pk")


# --------------------------------------------------------------- row cells
EXTENDED_STAGE_LABELS = {
    "incomplete": "submissions.incomplete",
    "submission": "manager.publication.submissionStage",
    "externalReview": "submission.stage.externalReviewWithRound",
    "editing": "submission.copyediting",
    "productionQueued": "manager.publication.productionStage",
    "productionScheduled": "submission.status.scheduled",
    "productionPublished": "submission.stage.published",
    "declined": "submissions.declined",
}
STAGE_LABELS = {1: "submission.submission", 3: "submission.review", 4: "submission.copyediting", 5: "submission.production"}

# ReviewActivityIndicator config per review assignment status (useDashboardConfigReviewActivity.js):
# (colorVariant, displayVariant, icon or None, title key, date shown)
RA_INDICATOR = {
    wm.RA_STATUS_AWAITING_RESPONSE: ("stage-in-review", "progress", None, "dashboard.reviewAssignment.statusAwaitingResponse.title", "date_response_due"),
    wm.RA_STATUS_REQUEST_RESEND: ("stage-in-review", "progress", None, "dashboard.reviewAssignment.statusRequestResend.title", "date_response_due"),
    wm.RA_STATUS_DECLINED: ("negative", "fill", "ReviewRequestDeclined", "dashboard.reviewAssignment.statusDeclined.title", "date_confirmed"),
    wm.RA_STATUS_RESPONSE_OVERDUE: ("attention", "progress", None, "dashboard.reviewAssignment.statusResponseOverdue.title", "date_response_due"),
    wm.RA_STATUS_ACCEPTED: ("primary", "progress", None, "dashboard.reviewAssignment.statusAccepted.title", "date_due"),
    wm.RA_STATUS_REVIEW_OVERDUE: ("attention", "fill", None, "dashboard.reviewAssignment.statusReviewOverdue.title", "date_due"),
    wm.RA_STATUS_RECEIVED: ("success", "fill", "Email", "dashboard.reviewAssignment.statusReceived.title", "date_completed"),
    wm.RA_STATUS_VIEWED: ("success", "fill", "EmailOpened", "dashboard.reviewAssignment.statusReceived.title", "date_completed"),
    wm.RA_STATUS_COMPLETE: ("success", "fill", "Complete", "dashboard.reviewAssignment.statusComplete.title", "date_considered"),
    wm.RA_STATUS_THANKED: ("success", "fill", "Complete", "dashboard.reviewAssignment.statusComplete.title", "date_considered"),
    wm.RA_STATUS_CANCELLED: ("negative", "fill", "Cancel", "dashboard.reviewAssignment.statusCancelled.title", None),
}

# Geometry of ReviewActivityIndicator.vue: 24px box, 1.5px colour stroke, 1px grey shadow stroke
_R_COLOR = (24 - 1.5) / 2
_CIRC = 2 * 3.141592653589793 * _R_COLOR


def _as_date(v):
    if v is None:
        return None
    return timezone.localtime(v).date() if hasattr(v, "hour") else v


def extended_stage(sub, current_round):
    """useSubmission.getExtendedStage() + getExtendedStageLabel()."""
    if sub.status == sm.STATUS_DECLINED:
        key = "declined"
    elif sub.stage_id == sm.STAGE_SUBMISSION:
        key = "incomplete" if sub.submission_progress else "submission"
    elif sub.stage_id == sm.STAGE_EXTERNAL_REVIEW:
        key = "externalReview"
    elif sub.stage_id == sm.STAGE_EDITING:
        key = {sm.STATUS_SCHEDULED: "productionScheduled", sm.STATUS_PUBLISHED: "productionPublished"}.get(sub.status, "editing")
    else:
        key = {sm.STATUS_SCHEDULED: "productionScheduled", sm.STATUS_PUBLISHED: "productionPublished"}.get(sub.status, "productionQueued")
    label = translate(EXTENDED_STAGE_LABELS[key], round=current_round.round if current_round else 1)
    return key, label


def _alert(text=None, action_label=None, url=None):
    return {"type": "alert", "text": text, "action_label": action_label, "url": url}


def indicator(ra):
    """getReviewActivityIndicatorProps(): colour, fill/progress ring, days or icon, label."""
    from core.templatetags.ojs import date_short

    colour, display, icon, title_key, date_field = RA_INDICATOR.get(ra.status_id, RA_INDICATOR[wm.RA_STATUS_AWAITING_RESPONSE])
    today = timezone.localdate()
    date = _as_date(getattr(ra, date_field)) if date_field else None
    days = (date - today).days if date else None
    dasharray = None
    if display == "progress":
        start = _as_date(ra.date_assigned) or today
        progress = 100.0
        if date and date != start:
            progress = 100 * (1 - (today - start).days / (date - start).days)
        progress = max(0.0, min(100.0, progress))
        arc = progress / 100 * _CIRC
        origin = 0.75 * _CIRC
        dasharray = f"0 {origin - arc:.2f} {arc:.2f} {_CIRC - arc:.2f}" if progress <= 75 else f"{origin:.2f} {_CIRC - arc:.2f}"
    return {
        "colour": colour, "display": display, "icon": icon, "text": None if icon else ("" if days is None else str(days)),
        "dasharray": dasharray, "r_color": _R_COLOR,
        "title": translate(title_key, date=date_short(date) if date else "", days=abs(days) if days is not None else ""),
        "reviewer": ra.reviewer.full_name, "ra": ra,
    }


def review_indicators(assignments):
    return [indicator(ra) for ra in assignments]


def editorial_activity(sub, user, current_round, assignments, urls):
    """useDashboardConfigEditorialActivity.getEditorialActivityForEditorialDashboard()."""
    my_roles = {sa.user_group.role_id for sa in sub.stage_assignments.all() if sa.user_id == user.pk}
    editorial_assigned = bool(my_roles & {ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR, ROLE_ID_ASSISTANT})
    if ROLE_ID_AUTHOR in my_roles and not editorial_assigned:
        return [_alert(translate("dashboard.noAccessBeingAuthor"))]
    if any(ra.reviewer_id == user.pk and not ra.declined and not ra.cancelled for ra in sub.review_assignments.all()) and not editorial_assigned:
        return [_alert(translate("dashboard.noAccessBeingReviewer"))]
    if sub.status == sm.STATUS_DECLINED:
        return [_alert(translate("dashboard.declinedDuringStage", stageName=translate(STAGE_LABELS.get(sub.stage_id, "submission.submission"))))]
    if sub.submission_progress:
        return [_alert(action_label=translate("submission.list.completeSubmission"), url=urls["wizard"])]
    if sub.stage_id == sm.STAGE_SUBMISSION:
        if not any(sa.user_group.role_id in EDITOR_ROLES for sa in sub.stage_assignments.all()):
            return [_alert(action_label=translate("submission.list.assignEditor"), url=urls["participants"])]
        return []
    if sub.stage_id in REVIEW_STAGES and current_round:
        status = current_round.status
        reviews = {"type": "reviews", "items": review_indicators(assignments)}
        my_sa = [sa for sa in sub.stage_assignments.all() if sa.user_id == user.pk and sa.user_group.role_id in EDITOR_ROLES]
        recommend_only = bool(my_sa) and all(sa.recommend_only for sa in my_sa)
        deciding = bool(my_sa) and not recommend_only
        has_recommenders = any(sa.recommend_only and sa.user_group.role_id in EDITOR_ROLES for sa in sub.stage_assignments.all())
        if deciding and has_recommenders and status in (wm.ROUND_STATUS_PENDING_REVIEWERS, wm.ROUND_STATUS_PENDING_REVIEWS, wm.ROUND_STATUS_REVIEWS_READY,
                                                         wm.ROUND_STATUS_REVIEWS_COMPLETED, wm.ROUND_STATUS_REVIEWS_OVERDUE, wm.ROUND_STATUS_RETURNED_TO_REVIEW):
            status = wm.ROUND_STATUS_PENDING_RECOMMENDATIONS
        if recommend_only:
            if sub.decisions.filter(editor=user, review_round=current_round).exists():
                return [_alert(translate("editor.submission.roundStatus.recommendationMadeByYou"))]
            if status in (wm.ROUND_STATUS_PENDING_RECOMMENDATIONS, wm.ROUND_STATUS_RECOMMENDATIONS_READY, wm.ROUND_STATUS_RECOMMENDATIONS_COMPLETED):
                active = [ra for ra in assignments if ra.is_active]
                status = wm.ROUND_STATUS_REVIEWS_COMPLETED if active and all(ra.status_id in (wm.RA_STATUS_COMPLETE, wm.RA_STATUS_THANKED) for ra in active) else wm.ROUND_STATUS_PENDING_REVIEWS
        if status == wm.ROUND_STATUS_PENDING_REVIEWERS:
            return [_alert(action_label=translate("dashboard.assignReviewers"), url=urls["review"])]
        if status == wm.ROUND_STATUS_REVISIONS_REQUESTED:
            return [_alert(translate("dashboard.revisionRequestedFromAuthor")), reviews]
        if status == wm.ROUND_STATUS_RESUBMIT_FOR_REVIEW:
            return [_alert(translate("dashboard.revisionsRequestedFromAuthorNextRound"))]
        if status == wm.ROUND_STATUS_REVISIONS_SUBMITTED:
            return [_alert(translate("submission.list.revisionsSubmitted")), reviews]
        if status == wm.ROUND_STATUS_PENDING_RECOMMENDATIONS:
            return [_alert(translate("dashboard.recommendOnly.pendingRecommendations"))]
        if status == wm.ROUND_STATUS_RECOMMENDATIONS_READY:
            return [_alert(translate("dashboard.recommendOnly.recommendationsReady"))]
        if status == wm.ROUND_STATUS_RECOMMENDATIONS_COMPLETED:
            return [_alert(translate("dashboard.recommendOnly.recommendationsCompleted"))]
        if status == wm.ROUND_STATUS_RESUBMIT_FOR_REVIEW_SUBMITTED:
            return [_alert(translate("submission.list.revisionsSubmitted")), _alert(translate("dashboard.newReviewRoundToBeCreated"))]
        if status == wm.ROUND_STATUS_DECLINED:
            return [_alert(translate("dashboard.declinedDuringStage", stageName=translate("manager.publication.reviewStage")))]
        if status == wm.ROUND_STATUS_REVIEWS_COMPLETED:
            return [_alert(translate("editor.submission.roundStatus.reviewsCompleted")), reviews]
        return [reviews]
    if sub.stage_id == sm.STAGE_EDITING:
        count = sum(1 for f in sub.files.all() if f.file_stage == sm.FILE_COPYEDIT)
        return [_alert(translate("dashboard.copyEditedFilesUploaded", count=count))]
    if sub.stage_id == sm.STAGE_PRODUCTION and sub.status == sm.STATUS_SCHEDULED and sub.current_publication and sub.current_publication.issue:
        return [_alert(translate("dashboard.toBePublishedInIssue", issue=sub.current_publication.issue.identification()))]
    return []


def author_activity(sub, current_round, assignments, urls):
    """getEditorialActivityForMySubmissions()."""
    if sub.submission_progress:
        return [_alert(action_label=translate("submission.list.completeSubmission"), url=urls["wizard"])]
    if sub.stage_id in REVIEW_STAGES and current_round:
        if current_round.status in (wm.ROUND_STATUS_REVISIONS_REQUESTED, wm.ROUND_STATUS_RESUBMIT_FOR_REVIEW):
            return [_alert(translate("dashboard.revisionRequested"), translate("dashboard.submitRevisions"), urls["author"])]
        done = sum(1 for ra in assignments if ra.is_active and ra.date_completed)
        active = sum(1 for ra in assignments if ra.is_active)
        if active:
            return [_alert(translate("submission.list.reviewsCompleted") + f": {done}/{active}")]
        return []
    if sub.stage_id == sm.STAGE_EDITING:
        count = sum(1 for f in sub.files.all() if f.file_stage == sm.FILE_COPYEDIT)
        return [_alert(translate("dashboard.copyEditedFilesUploaded", count=count))]
    if sub.stage_id == sm.STAGE_PRODUCTION and sub.status == sm.STATUS_SCHEDULED and sub.current_publication and sub.current_publication.issue:
        return [_alert(translate("dashboard.toBePublishedInIssue", issue=sub.current_publication.issue.identification()))]
    return []


def reviewer_activity(ra):
    """getEditorialActivityForMyReviewAssignments(), main cases."""
    from core.templatetags.ojs import date_short

    st = ra.status_id
    if st == wm.RA_STATUS_DECLINED:
        return translate("dashboard.reviewAssignment.declined", date=date_short(ra.date_confirmed))
    return ra.status_label()
