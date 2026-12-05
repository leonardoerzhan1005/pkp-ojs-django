from django.conf import settings
from django.db import models
from django.utils import timezone

from core.i18n import translate

# Decision ids mirror OJS (classes/decision/Decision.php).
# OJS 3.5: lib/pkp/classes/decision/Decision.php
DECISION_EXTERNAL_REVIEW = 3
DECISION_ACCEPT = 2
DECISION_DECLINE = 6
DECISION_INITIAL_DECLINE = 8
DECISION_PENDING_REVISIONS = 4
DECISION_RESUBMIT = 5
DECISION_NEW_EXTERNAL_ROUND = 14
DECISION_SEND_TO_PRODUCTION = 7
DECISION_SKIP_EXTERNAL_REVIEW = 17
DECISION_BACK_FROM_PRODUCTION = 29
DECISION_BACK_FROM_COPYEDITING = 30
DECISION_REVERT_DECLINE = 15
DECISION_RECOMMEND_ACCEPT = 9
DECISION_RECOMMEND_PENDING_REVISIONS = 10
DECISION_RECOMMEND_RESUBMIT = 11
DECISION_RECOMMEND_DECLINE = 12
DECISION_REVERT_INITIAL_DECLINE = 16
DECISION_CANCEL_REVIEW_ROUND = 31

DECISION_CHOICES = [
    (DECISION_EXTERNAL_REVIEW, "Send to review"),
    (DECISION_SKIP_EXTERNAL_REVIEW, "Skip review (accept)"),
    (DECISION_ACCEPT, "Accept submission"),
    (DECISION_DECLINE, "Decline submission"),
    (DECISION_INITIAL_DECLINE, "Decline submission (initial)"),
    (DECISION_PENDING_REVISIONS, "Request revisions"),
    (DECISION_RESUBMIT, "Resubmit for review"),
    (DECISION_NEW_EXTERNAL_ROUND, "New review round"),
    (DECISION_SEND_TO_PRODUCTION, "Send to production"),
    (DECISION_BACK_FROM_PRODUCTION, "Back to copyediting"),
    (DECISION_BACK_FROM_COPYEDITING, "Cancel copyediting"),
    (DECISION_REVERT_DECLINE, "Revert decline"),
    (DECISION_REVERT_INITIAL_DECLINE, "Revert initial decline"),
    (DECISION_CANCEL_REVIEW_ROUND, "Cancel review round"),
    (DECISION_RECOMMEND_ACCEPT, "Recommend accept"),
    (DECISION_RECOMMEND_PENDING_REVISIONS, "Recommend revisions"),
    (DECISION_RECOMMEND_RESUBMIT, "Recommend resubmit"),
    (DECISION_RECOMMEND_DECLINE, "Recommend decline"),
]

# ReviewRound statuses
ROUND_STATUS_REVISIONS_REQUESTED = 1
ROUND_STATUS_RESUBMIT_FOR_REVIEW = 2
ROUND_STATUS_SENT_TO_EXTERNAL = 3
ROUND_STATUS_ACCEPTED = 4
ROUND_STATUS_DECLINED = 5
ROUND_STATUS_PENDING_REVIEWERS = 6
ROUND_STATUS_PENDING_REVIEWS = 7
ROUND_STATUS_REVIEWS_READY = 8
ROUND_STATUS_REVIEWS_COMPLETED = 9
ROUND_STATUS_REVIEWS_OVERDUE = 10
ROUND_STATUS_REVISIONS_SUBMITTED = 11
ROUND_STATUS_PENDING_RECOMMENDATIONS = 12
ROUND_STATUS_RECOMMENDATIONS_READY = 13
ROUND_STATUS_RECOMMENDATIONS_COMPLETED = 14
ROUND_STATUS_RESUBMIT_FOR_REVIEW_SUBMITTED = 15
ROUND_STATUS_RETURNED_TO_REVIEW = 16

ROUND_STATUS_KEYS = {
    ROUND_STATUS_REVISIONS_REQUESTED: "editor.submission.roundStatus.revisionsRequested",
    ROUND_STATUS_REVISIONS_SUBMITTED: "editor.submission.roundStatus.revisionsSubmitted",
    ROUND_STATUS_RESUBMIT_FOR_REVIEW: "editor.submission.roundStatus.resubmitForReview",
    ROUND_STATUS_RESUBMIT_FOR_REVIEW_SUBMITTED: "editor.submission.roundStatus.submissionResubmitted",
    ROUND_STATUS_SENT_TO_EXTERNAL: "editor.submission.roundStatus.sentToExternal",
    ROUND_STATUS_ACCEPTED: "editor.submission.roundStatus.accepted",
    ROUND_STATUS_DECLINED: "editor.submission.roundStatus.declined",
    ROUND_STATUS_PENDING_REVIEWERS: "editor.submission.roundStatus.pendingReviewers",
    ROUND_STATUS_PENDING_REVIEWS: "editor.submission.roundStatus.pendingReviews",
    ROUND_STATUS_REVIEWS_READY: "editor.submission.roundStatus.reviewsReady",
    ROUND_STATUS_REVIEWS_COMPLETED: "editor.submission.roundStatus.reviewsCompleted",
    ROUND_STATUS_REVIEWS_OVERDUE: "editor.submission.roundStatus.reviewOverdue",
    ROUND_STATUS_PENDING_RECOMMENDATIONS: "editor.submission.roundStatus.pendingRecommendations",
    ROUND_STATUS_RECOMMENDATIONS_READY: "editor.submission.roundStatus.recommendationsReady",
    ROUND_STATUS_RECOMMENDATIONS_COMPLETED: "editor.submission.roundStatus.recommendationsCompleted",
    ROUND_STATUS_RETURNED_TO_REVIEW: "editor.submission.roundStatus.returnedToReview",
}

# ReviewAssignment::REVIEW_ASSIGNMENT_STATUS_*
RA_STATUS_AWAITING_RESPONSE = 0
RA_STATUS_DECLINED = 1
RA_STATUS_RESPONSE_OVERDUE = 4
RA_STATUS_ACCEPTED = 5
RA_STATUS_REVIEW_OVERDUE = 6
RA_STATUS_RECEIVED = 7
RA_STATUS_COMPLETE = 8
RA_STATUS_THANKED = 9
RA_STATUS_CANCELLED = 10
RA_STATUS_REQUEST_RESEND = 11
RA_STATUS_VIEWED = 12

RA_STATUS_KEYS = {
    RA_STATUS_AWAITING_RESPONSE: "submission.review.status.awaitingResponse",
    RA_STATUS_CANCELLED: "common.cancelled",
    RA_STATUS_DECLINED: "submission.review.status.declined",
    RA_STATUS_RESPONSE_OVERDUE: "submission.review.status.responseOverdue",
    RA_STATUS_REVIEW_OVERDUE: "submission.review.status.reviewOverdue",
    RA_STATUS_ACCEPTED: "submission.review.status.accepted",
    RA_STATUS_RECEIVED: "submission.review.status.received",
    RA_STATUS_VIEWED: "submission.review.status.viewed",
    RA_STATUS_COMPLETE: "submission.review.status.complete",
    RA_STATUS_THANKED: "submission.review.status.thanked",
    RA_STATUS_REQUEST_RESEND: "submission.review.status.awaitingResponse",
}

# ReviewAssignment::REVIEW_ASSIGNMENT_* ("considered" column)
RA_NEW = 0
RA_UNCONSIDERED = 1
RA_RECONSIDERED = 2
RA_CONSIDERED = 3
RA_VIEWED = 4

# Reviewer recommendations (ReviewAssignment::SUBMISSION_REVIEWER_RECOMMENDATION_*)
RECOMMENDATION_CHOICES = [
    (1, "reviewer.article.decision.accept"),
    (2, "reviewer.article.decision.pendingRevisions"),
    (3, "reviewer.article.decision.resubmitHere"),
    (4, "reviewer.article.decision.resubmitElsewhere"),
    (5, "reviewer.article.decision.decline"),
    (6, "reviewer.article.decision.seeComments"),
]

REVIEW_METHOD_ANONYMOUS = 1
REVIEW_METHOD_DOUBLEANONYMOUS = 2
REVIEW_METHOD_OPEN = 3
REVIEW_METHOD_CHOICES = [
    (REVIEW_METHOD_DOUBLEANONYMOUS, "editor.submissionReview.doubleAnonymous"),
    (REVIEW_METHOD_ANONYMOUS, "editor.submissionReview.anonymous"),
    (REVIEW_METHOD_OPEN, "editor.submissionReview.open"),
]


class StageAssignment(models.Model):
    """Participants of a submission (editor, author, copyeditor...)."""

    submission = models.ForeignKey("submissions.Submission", on_delete=models.CASCADE, related_name="stage_assignments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="stage_assignments")
    user_group = models.ForeignKey("accounts.UserGroup", on_delete=models.CASCADE)
    recommend_only = models.BooleanField(default=False)
    can_change_metadata = models.BooleanField(default=False)
    date_assigned = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("submission", "user", "user_group")]

    def __str__(self):
        return f"{self.user} as {self.user_group.display_name}"


class ReviewRound(models.Model):
    submission = models.ForeignKey("submissions.Submission", on_delete=models.CASCADE, related_name="review_rounds")
    stage_id = models.PositiveSmallIntegerField(default=3)
    round = models.PositiveSmallIntegerField(default=1)
    status = models.PositiveSmallIntegerField(default=ROUND_STATUS_PENDING_REVIEWERS)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["submission", "stage_id", "round"]
        unique_together = [("submission", "stage_id", "round")]

    def __str__(self):
        return f"Round {self.round}"

    def determine_status(self):
        """Port of ReviewRound::determineStatus() (OJS 3.5)."""
        from submissions.models import FILE_REVIEW_REVISION

        def revisions_uploaded_since(decision_ids):
            d = self.submission.decisions.filter(stage_id=self.stage_id, review_round=self, decision__in=decision_ids).order_by("-date_decided", "-id").first()
            if d is None:
                return False
            return self.submission.files.filter(file_stage=FILE_REVIEW_REVISION, review_round=self, created_at__gt=d.date_decided).exists()

        if self.status in (ROUND_STATUS_REVISIONS_REQUESTED, ROUND_STATUS_REVISIONS_SUBMITTED):
            return ROUND_STATUS_REVISIONS_SUBMITTED if revisions_uploaded_since([DECISION_PENDING_REVISIONS]) else ROUND_STATUS_REVISIONS_REQUESTED
        if self.status in (ROUND_STATUS_RESUBMIT_FOR_REVIEW, ROUND_STATUS_RESUBMIT_FOR_REVIEW_SUBMITTED):
            return ROUND_STATUS_RESUBMIT_FOR_REVIEW_SUBMITTED if revisions_uploaded_since([DECISION_RESUBMIT]) else ROUND_STATUS_RESUBMIT_FOR_REVIEW
        if self.status in (ROUND_STATUS_SENT_TO_EXTERNAL, ROUND_STATUS_ACCEPTED, ROUND_STATUS_DECLINED):
            return self.status

        # recommendOnly editors assigned to this stage
        pending_recs, recs_finished, recs_ready = False, True, False
        for sa in self.submission.stage_assignments.filter(recommend_only=True, user_group__role_id__in=[16, 17]):
            if self.stage_id not in (sa.user_group.stages or [self.stage_id]):
                continue
            pending_recs = True
            if self.submission.decisions.filter(stage_id=self.stage_id, review_round=self, editor=sa.user).exists():
                recs_ready = True
            else:
                recs_finished = False
        if pending_recs:
            if recs_finished:
                return ROUND_STATUS_RECOMMENDATIONS_COMPLETED
            if recs_ready:
                return ROUND_STATUS_RECOMMENDATIONS_READY

        assignments = list(self.assignments.all())
        overdue = incomplete = unread = False
        for ra in assignments:
            st = ra.status_id
            if st in (RA_STATUS_RESPONSE_OVERDUE, RA_STATUS_REVIEW_OVERDUE):
                overdue = True
            elif st in (RA_STATUS_AWAITING_RESPONSE, RA_STATUS_REQUEST_RESEND, RA_STATUS_ACCEPTED):
                incomplete = True
            elif st in (RA_STATUS_RECEIVED, RA_STATUS_VIEWED):
                unread = True
        if not assignments:
            return ROUND_STATUS_PENDING_REVIEWERS
        if overdue:
            return ROUND_STATUS_REVIEWS_OVERDUE
        if unread:
            return ROUND_STATUS_REVIEWS_READY
        if incomplete:
            return ROUND_STATUS_PENDING_REVIEWS
        if pending_recs:
            return ROUND_STATUS_PENDING_RECOMMENDATIONS
        if self.status == ROUND_STATUS_RETURNED_TO_REVIEW:
            return ROUND_STATUS_RETURNED_TO_REVIEW
        return ROUND_STATUS_REVIEWS_COMPLETED

    def recompute_status(self):
        """ReviewRoundDAO::updateStatus(): store determineStatus()."""
        status = self.determine_status()
        if status != self.status:
            self.status = status
            self.save(update_fields=["status"])
        return status

    def status_label(self):
        return translate(ROUND_STATUS_KEYS.get(self.status, "editor.submission.roundStatus.pendingReviewers"))


class ReviewAssignment(models.Model):
    submission = models.ForeignKey("submissions.Submission", on_delete=models.CASCADE, related_name="review_assignments")
    review_round = models.ForeignKey(ReviewRound, on_delete=models.CASCADE, related_name="assignments")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_assignments")
    stage_id = models.PositiveSmallIntegerField(default=3)
    review_method = models.PositiveSmallIntegerField(default=REVIEW_METHOD_DOUBLEANONYMOUS, choices=REVIEW_METHOD_CHOICES)
    date_assigned = models.DateTimeField(auto_now_add=True)
    date_notified = models.DateTimeField(null=True, blank=True)
    date_confirmed = models.DateTimeField(null=True, blank=True)
    date_completed = models.DateTimeField(null=True, blank=True)
    date_acknowledged = models.DateTimeField(null=True, blank=True)
    date_response_due = models.DateField(null=True, blank=True)
    date_due = models.DateField(null=True, blank=True)
    declined = models.BooleanField(default=False)
    cancelled = models.BooleanField(default=False)
    recommendation = models.PositiveSmallIntegerField(null=True, blank=True, choices=RECOMMENDATION_CHOICES)
    quality = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Editor's rating of the review, 1-5")
    competing_interests = models.TextField(blank=True)
    step = models.PositiveSmallIntegerField(default=1, help_text="Reviewer wizard step 1-4")
    considered = models.PositiveSmallIntegerField(default=RA_NEW, help_text="ReviewAssignment::REVIEW_ASSIGNMENT_* (editor read/confirmed the review)")
    date_considered = models.DateTimeField(null=True, blank=True)
    request_resent = models.BooleanField(default=False)
    request_message = models.TextField(blank=True)

    class Meta:
        ordering = ["review_round", "id"]

    def __str__(self):
        return f"{self.reviewer} on #{self.submission_id} r{self.review_round.round}"

    @property
    def is_active(self):
        return not self.declined and not self.cancelled

    def recommendation_label(self):
        return translate(dict(RECOMMENDATION_CHOICES)[self.recommendation]) if self.recommendation else ""

    @property
    def status_id(self):
        """Port of ReviewAssignment::getStatus() (OJS 3.5)."""
        if self.declined:
            return RA_STATUS_DECLINED
        if self.cancelled:
            return RA_STATUS_CANCELLED
        if not self.date_confirmed and self.request_resent:
            return RA_STATUS_REQUEST_RESEND
        if not self.date_completed:
            today = timezone.localdate()
            if not self.date_confirmed:
                if self.date_response_due and self.date_response_due < today:
                    return RA_STATUS_RESPONSE_OVERDUE
                if self.date_due and self.date_due <= today:
                    return RA_STATUS_REVIEW_OVERDUE
                return RA_STATUS_AWAITING_RESPONSE
            if self.date_due and self.date_due <= today:
                return RA_STATUS_REVIEW_OVERDUE
            return RA_STATUS_ACCEPTED
        if self.date_acknowledged:
            return RA_STATUS_VIEWED if self.considered == RA_UNCONSIDERED else RA_STATUS_THANKED
        if self.considered != RA_UNCONSIDERED:
            if self.considered in (RA_CONSIDERED, RA_RECONSIDERED):
                return RA_STATUS_COMPLETE
            if self.considered == RA_VIEWED:
                return RA_STATUS_VIEWED
        return RA_STATUS_RECEIVED

    def status_label(self):
        return translate(RA_STATUS_KEYS[self.status_id])


class ReviewComment(models.Model):
    """Reviewer comments (OJS submission_comments with COMMENT_TYPE_PEER_REVIEW)."""

    review_assignment = models.ForeignKey(ReviewAssignment, on_delete=models.CASCADE, related_name="comments")
    comments = models.TextField()
    viewable = models.BooleanField(default=True, help_text="Visible to author (otherwise editor only)")
    date_posted = models.DateTimeField(auto_now_add=True)


class EditorDecision(models.Model):
    submission = models.ForeignKey("submissions.Submission", on_delete=models.CASCADE, related_name="decisions")
    review_round = models.ForeignKey(ReviewRound, null=True, blank=True, on_delete=models.SET_NULL)
    stage_id = models.PositiveSmallIntegerField()
    editor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    decision = models.PositiveSmallIntegerField(choices=DECISION_CHOICES)
    message = models.TextField(blank=True, help_text="E-mail sent to the author")
    date_decided = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_decided"]

    def __str__(self):
        return self.get_decision_display()


class Query(models.Model):
    """Discussions between participants at a given stage."""

    submission = models.ForeignKey("submissions.Submission", on_delete=models.CASCADE, related_name="queries")
    stage_id = models.PositiveSmallIntegerField()
    subject = models.CharField(max_length=255)
    participants = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="queries")
    closed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["stage_id", "-created_at"]
        verbose_name_plural = "queries"

    def __str__(self):
        return self.subject


class QueryNote(models.Model):
    query = models.ForeignKey(Query, on_delete=models.CASCADE, related_name="notes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    contents = models.TextField()
    date_created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date_created"]


class EventLog(models.Model):
    """Submission activity log (OJS event_log)."""

    submission = models.ForeignKey("submissions.Submission", on_delete=models.CASCADE, related_name="events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    message = models.CharField(max_length=512)
    date_logged = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_logged"]


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    journal = models.ForeignKey("journals.Journal", null=True, on_delete=models.CASCADE)
    submission = models.ForeignKey("submissions.Submission", null=True, blank=True, on_delete=models.CASCADE)
    message = models.CharField(max_length=512)
    url = models.CharField(max_length=512, blank=True)
    date_created = models.DateTimeField(auto_now_add=True)
    date_read = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date_created"]
