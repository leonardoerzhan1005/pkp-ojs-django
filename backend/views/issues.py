"""Issue management — port of OJS ManageIssuesHandler / IssueGridHandler."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from backend.views.common import editor_required, loc_set
from core.i18n import translate
from issues.models import Issue, IssueGalley
from submissions.models import STATUS_PUBLISHED, STATUS_SCHEDULED, Publication
from workflow import services


@editor_required
def index(request):
    journal = request.journal
    # IssueGridCellProvider 'numArticles': submissions assigned to the issue (current publication)
    from django.db.models import Count, F, Q
    qs = journal.issues.annotate(num_articles=Count(
        "publications__submission", distinct=True,
        filter=Q(publications__pk=F("publications__submission__current_publication_id")),
    ))
    return render(request, "backend/issues.html", {
        "future": qs.filter(published=False).order_by("-year", "-volume", "-number"),
        # BackIssueGridHandler: custom order (seq) first, then newest
        "back": qs.filter(published=True).order_by("seq", "-date_published"),
    })


@editor_required
def edit(request, issue_id=None):
    journal = request.journal
    issue = get_object_or_404(Issue, pk=issue_id, journal=journal) if issue_id else Issue(journal=journal)
    loc = request.locale
    if request.method == "POST":
        p = request.POST
        if p.get("action") == "addGalley" and issue.pk and request.FILES.get("file"):
            IssueGalley.objects.create(issue=issue, label=p.get("label") or "PDF", file=request.FILES["file"], locale=loc, seq=issue.galleys.count())
            return redirect("manageIssues_edit", journal.path, issue.pk)
        if p.get("action") == "deleteGalley":
            issue.galleys.filter(pk=p.get("galleyId")).delete()
            return redirect("manageIssues_edit", journal.path, issue.pk)
        if p.get("action") == "order":
            for pub in Publication.objects.filter(issue=issue):
                val = p.get(f"seq_{pub.pk}")
                if val is not None and val.lstrip("-").isdigit():
                    pub.seq = int(val)
                    pub.save(update_fields=["seq"])
            return redirect("manageIssues_edit", journal.path, issue.pk)
        issue.volume = int(p["volume"]) if p.get("volume", "").isdigit() else None
        issue.number = p.get("number", "").strip()
        issue.year = int(p["year"]) if p.get("year", "").isdigit() else None
        issue.title = loc_set(issue.title, loc, p.get("title", "").strip())
        issue.description = loc_set(issue.description, loc, p.get("description", "").strip())
        issue.show_volume = bool(p.get("showVolume"))
        issue.show_number = bool(p.get("showNumber"))
        issue.show_year = bool(p.get("showYear"))
        issue.show_title = bool(p.get("showTitle"))
        issue.url_path = p.get("urlPath", "").strip()
        issue.doi = p.get("doi", "").strip()
        if request.FILES.get("coverImage"):
            issue.cover_image = request.FILES["coverImage"]
        issue.save()
        messages.success(request, translate("common.changesSaved"))
        return redirect("manageIssues_edit", journal.path, issue.pk)
    articles = Publication.objects.filter(issue=issue, status__in=[STATUS_PUBLISHED, STATUS_SCHEDULED]).select_related("submission", "section").order_by("section__seq", "seq") if issue.pk else []
    return render(request, "backend/issue_edit.html", {"issue": issue, "articles": articles})


@editor_required
@require_POST
def action(request, issue_id, op):
    issue = get_object_or_404(Issue, pk=issue_id, journal=request.journal)
    if op == "publish":
        services.publish_issue(issue, request.user)
        messages.success(request, f"{issue.identification()} — {translate('editor.issues.published')}")
    elif op == "unpublish":
        services.unpublish_issue(issue, request.user)
    elif op == "current":
        services.set_current_issue(issue)
    elif op == "delete" and not issue.published:
        Publication.objects.filter(issue=issue).update(issue=None)
        issue.delete()
    return redirect("manageIssues_index", request.journal.path)
