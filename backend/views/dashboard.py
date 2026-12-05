from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR, User
from backend import dashboard as D
from backend.views.common import journal_login_required
from issues.models import Issue
from journals.models import Section
from submissions import models as sm
from workflow.models import Notification, ReviewAssignment, StageAssignment


def _pages(journal, user):
    """Left menu of the OJS 3.5 backend: Dashboards / Review assignments / My submissions."""
    pages = []
    for key, label, views in (
        (D.PAGE_EDITORIAL, "navigation.dashboards", D.editorial_views(journal, user)),
        (D.PAGE_REVIEW_ASSIGNMENTS, "navigation.reviewAssignments", D.reviewer_views(journal, user)),
        (D.PAGE_MY_SUBMISSIONS, "navigation.mySubmissions", D.author_views(journal, user)),
    ):
        if views:
            pages.append({"key": key, "label": label, "views": views})
    return pages


@journal_login_required
def dashboard(request):
    pages = _pages(request.journal, request.user)
    if not pages:
        return redirect("submission_start", request.journal.path)
    return redirect(reverse(f"dashboard_{pages[0]['key']}", args=[request.journal.path]))


def _urls(journal, sub):
    j = journal.path
    return {
        "workflow": reverse("workflow_index", args=[j, sub.pk]),
        "author": reverse("authorDashboard_submission", args=[j, sub.pk]),
        "wizard": reverse("submission_wizard", args=[j, sub.pk, sub.submission_progress or "details"]),
        "participants": reverse("workflow_index", args=[j, sub.pk]) + "#participants",
        "review": reverse("workflow_index", args=[j, sub.pk]) + "#reviewers",
    }


def _submission_rows(request, page_key, subs):
    rows = []
    for sub in subs:
        rounds = [r for r in sub.review_rounds.all() if r.stage_id == sub.stage_id]
        current_round = max(rounds, key=lambda r: r.round) if rounds else None
        assignments = [ra for ra in sub.review_assignments.all() if current_round and ra.review_round_id == current_round.pk]
        stage_key, stage_label = D.extended_stage(sub, current_round)
        urls = _urls(request.journal, sub)
        if page_key == D.PAGE_EDITORIAL:
            activity = D.editorial_activity(sub, request.user, current_round, assignments, urls)
            my_roles = {sa.user_group.role_id for sa in sub.stage_assignments.all() if sa.user_id == request.user.pk}
            noaccess = any(a.get("text") in (D.translate("dashboard.noAccessBeingAuthor"), D.translate("dashboard.noAccessBeingReviewer")) for a in activity)
            view_url = None if sub.submission_progress or noaccess else urls["workflow"]
        else:
            activity = D.author_activity(sub, current_round, assignments, urls)
            view_url = None if sub.submission_progress else urls["author"]
        days = (timezone.now() - sub.date_last_activity).days if sub.date_last_activity else None
        rows.append({"s": sub, "pub": sub.current_publication, "stage_key": stage_key, "stage_label": stage_label,
                     "days": days, "activity": activity, "view_url": view_url})
    return rows


def _filter_options(journal):
    editor_ids = StageAssignment.objects.filter(submission__journal=journal, user_group__role_id__in=[ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR]).values("user_id")
    return {
        "sections": Section.objects.filter(journal=journal).order_by("seq"),
        "issues": Issue.objects.filter(journal=journal).order_by("-published", "-year", "-volume", "-number"),
        "editors": sorted(User.objects.filter(pk__in=editor_ids), key=lambda u: u.full_name.lower()),
    }


def _render(request, page_key):
    journal, user = request.journal, request.user
    pages = _pages(journal, user)
    page = next((p for p in pages if p["key"] == page_key), None)
    if page is None:
        raise Http404
    views = page["views"]
    reviewer = page_key == D.PAGE_REVIEW_ASSIGNMENTS
    base = D.review_assignments(journal, user) if reviewer else D.submissions(journal)
    for v in views:
        v.count = v.build(base).count()
    view = next((v for v in views if v.id == request.GET.get("currentViewId")), views[0])
    qs = view.build(base)

    if reviewer:
        qs = qs.order_by("date_completed", "-date_assigned")
        page_obj = Paginator(qs, D.PER_PAGE).get_page(request.GET.get("page"))
        rows = [{"ra": ra, "activity": D.reviewer_activity(ra), "indicator": D.review_indicators([ra])} for ra in page_obj]
    else:
        qs = D.apply_filters(qs, request.GET)
        sort, direction = request.GET.get("sortColumn") or "dateSubmitted", request.GET.get("sortDirection") or "desc"
        qs = D.apply_sort(qs, sort, direction).select_related("current_publication__issue", "current_publication__section").prefetch_related(
            "current_publication__authors", "stage_assignments__user_group", "review_rounds",
            Prefetch("review_assignments", queryset=ReviewAssignment.objects.order_by("id")),
            Prefetch("files", queryset=sm.SubmissionFile.objects.filter(file_stage=sm.FILE_COPYEDIT)))
        page_obj = Paginator(qs, D.PER_PAGE).get_page(request.GET.get("page"))
        rows = _submission_rows(request, page_key, page_obj)

    params = request.GET.copy()
    params.pop("page", None)
    filters_active = any(request.GET.getlist(k) for k in ("sectionIds", "issueIds", "assignedTo", "categoryIds")) or (request.GET.get("daysInactive") or "0") not in ("", "0")
    return render(request, "backend/dashboard.html", {
        "pages": pages, "pageKey": page_key, "currentView": view, "rows": rows, "page_obj": page_obj,
        "isReviewerPage": reviewer, "isEditorialPage": page_key == D.PAGE_EDITORIAL,
        "sortColumn": request.GET.get("sortColumn") or "dateSubmitted", "sortDirection": request.GET.get("sortDirection") or "desc",
        "searchPhrase": request.GET.get("searchPhrase", ""), "query": params.urlencode(), "filtersActive": filters_active,
        "selected": {k: request.GET.getlist(k) for k in ("sectionIds", "issueIds", "assignedTo")}, "daysInactive": request.GET.get("daysInactive", ""),
        "options": _filter_options(journal) if page_key == D.PAGE_EDITORIAL else {},
        "notifications": Notification.objects.filter(user=user, journal=journal, date_read__isnull=True)[:10],
    })


@journal_login_required
def editorial(request):
    return _render(request, D.PAGE_EDITORIAL)


@journal_login_required
def my_submissions(request):
    return _render(request, D.PAGE_MY_SUBMISSIONS)


@journal_login_required
def review_assignments(request):
    return _render(request, D.PAGE_REVIEW_ASSIGNMENTS)


@journal_login_required
def notifications_read(request):
    Notification.objects.filter(user=request.user, journal=request.journal, date_read__isnull=True).update(date_read=timezone.now())
    return redirect("dashboard_index", request.journal.path)
