"""Journal back office (dashboard, submission wizard, workflow, reviewer, issues)."""
from django.urls import path

from backend.views import dashboard, issues, reviewer, submission, workflow

urlpatterns = [
    path("dashboard", dashboard.dashboard, name="dashboard_index"),
    path("dashboard/editorial", dashboard.editorial, name="dashboard_editorial"),
    path("dashboard/mySubmissions", dashboard.my_submissions, name="dashboard_mySubmissions"),
    path("dashboard/reviewAssignments", dashboard.review_assignments, name="dashboard_reviewAssignments"),
    path("dashboard/notificationsRead", dashboard.notifications_read, name="dashboard_notificationsRead"),
    path("submission", submission.start, name="submission_start"),
    path("submission/<int:submission_id>/<str:step>", submission.wizard, name="submission_wizard"),
    path("authorDashboard/submission/<int:submission_id>", workflow.author_dashboard, name="authorDashboard_submission"),
    path("workflow/index/<int:submission_id>", workflow.workflow_index, name="workflow_index"),
    path("workflow/<int:submission_id>/decision/<int:decision>", workflow.record_decision, name="workflow_decision"),
    path("workflow/<int:submission_id>/reviewer/add", workflow.add_reviewer, name="workflow_addReviewer"),
    path("workflow/<int:submission_id>/reviewer/<int:review_id>/<str:action>", workflow.reviewer_action, name="workflow_reviewerAction"),
    path("workflow/<int:submission_id>/participant", workflow.participant, name="workflow_participant"),
    path("workflow/<int:submission_id>/upload", workflow.upload_file, name="workflow_upload"),
    path("workflow/<int:submission_id>/file/<int:file_id>/delete", workflow.delete_file, name="workflow_deleteFile"),
    path("workflow/<int:submission_id>/file/<int:file_id>/toggleVisible", workflow.toggle_attachment_visible, name="workflow_toggleVisible"),
    path("workflow/<int:submission_id>/reviewFiles", workflow.select_review_files, name="workflow_reviewFiles"),
    path("workflow/<int:submission_id>/query", workflow.query, name="workflow_query"),
    path("workflow/<int:submission_id>/publication", workflow.publication_save, name="workflow_publication"),
    path("workflow/<int:submission_id>/contributor", workflow.contributor, name="workflow_contributor"),
    path("workflow/<int:submission_id>/galley", workflow.galley, name="workflow_galley"),
    path("workflow/<int:submission_id>/publish", workflow.publish, name="workflow_publish"),
    path("file/<int:file_id>", workflow.download_file, name="file_download"),
    path("reviewer/submission/<int:review_id>", reviewer.review, name="reviewer_submission"),
    path("manageIssues", issues.index, name="manageIssues_index"),
    path("manageIssues/new", issues.edit, name="manageIssues_new"),
    path("manageIssues/<int:issue_id>", issues.edit, name="manageIssues_edit"),
    path("manageIssues/<int:issue_id>/<str:op>", issues.action, name="manageIssues_action"),
]
