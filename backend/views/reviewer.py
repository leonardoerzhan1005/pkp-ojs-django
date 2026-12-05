"""Reviewer workflow — port of OJS ReviewerHandler (4-step review wizard)."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from backend.views.common import journal_login_required
from core.i18n import tr
from submissions import models as sm
from workflow import models as wm
from workflow import services

STEPS = [(1, "reviewer.reviewSteps.request"), (2, "reviewer.reviewSteps.guidelines"), (3, "reviewer.reviewSteps.download"), (4, "reviewer.reviewSteps.completion")]


@journal_login_required
def review(request, review_id):
    ra = get_object_or_404(wm.ReviewAssignment.objects.select_related("submission__current_publication", "review_round"), pk=review_id, submission__journal=request.journal)
    if ra.reviewer_id != request.user.pk:
        raise PermissionDenied
    sub = ra.submission
    if ra.cancelled:
        return render(request, "frontend/pages/message.html", {"pageTitleKey": "reviewer.submission.reviewRequest", "message": tr("submission.review.status.cancelled", "This review request was cancelled.")})
    step = int(request.GET.get("step") or ra.step)
    if ra.date_completed:
        step = 4
    if not ra.date_confirmed and step > 1:
        step = 1
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "accept":
            services.reviewer_respond(ra, True, request.POST.get("competingInterests", ""))
            return redirect(f"/{request.journal.path}/reviewer/submission/{ra.pk}?step=2")
        if action == "decline":
            services.reviewer_respond(ra, False)
            messages.info(request, tr("reviewer.submission.reviewDeclined", "Review request declined"))
            return redirect("dashboard_index", request.journal.path)
        if action == "guidelines":
            ra.step = max(ra.step, 3)
            ra.save(update_fields=["step"])
            return redirect(f"/{request.journal.path}/reviewer/submission/{ra.pk}?step=3")
        if action == "submit" and not ra.date_completed:
            rec = request.POST.get("recommendation")
            if not rec or not rec.isdigit():
                messages.error(request, tr("reviewer.submission.recommendation.required", "Please select a recommendation"))
            elif not request.POST.get("comments", "").strip() and not request.FILES.getlist("files"):
                messages.error(request, tr("reviewer.submission.reviewFormResponse.form.responseRequired", "Please enter your review or upload a file"))
            else:
                services.submit_review(ra, int(rec), request.POST.get("comments", ""), request.POST.get("commentsPrivate", ""), request.FILES.getlist("files"))
                return redirect(f"/{request.journal.path}/reviewer/submission/{ra.pk}?step=4")
    pub = sub.current_publication
    anonymous = ra.review_method == wm.REVIEW_METHOD_DOUBLEANONYMOUS
    return render(request, "backend/reviewer.html", {
        "ra": ra, "submission": sub, "publication": pub, "step": step, "steps": STEPS,
        "reviewFiles": sub.files.filter(file_stage=sm.FILE_REVIEW_FILE, review_round=ra.review_round) if ra.date_confirmed else [],
        "authors": [] if anonymous else pub.authors.all(),
        "recommendations": [(k, tr(v, v)) for k, v in wm.RECOMMENDATION_CHOICES],
        "comments": ra.comments.all(),
        "attachments": ra.files.all(),
        "reviewMethodLabel": tr(dict(wm.REVIEW_METHOD_CHOICES)[ra.review_method], ""),
    })
