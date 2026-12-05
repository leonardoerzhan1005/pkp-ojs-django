"""End-to-end test of the editorial workflow through the HTTP layer."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from accounts.models import ROLE_ID_MANAGER, ROLE_ID_REVIEWER, User
from issues.models import Issue
from journals.models import Journal
from submissions import models as sm
from workflow import models as wm
from workflow import services


class WorkflowTest(TestCase):
    def setUp(self):
        self.j = Journal.objects.create(path="t", name={"en": "Test Journal"}, license_url="https://creativecommons.org/licenses/by/4.0/")
        services.install_journal_defaults(self.j)
        self.editor = User.objects.create_user("ed", "ed@x.org", "pw123456", given_name={"en": "Ed"})
        services.enroll(self.editor, self.j, ROLE_ID_MANAGER)
        self.rev = User.objects.create_user("rev", "rev@x.org", "pw123456", given_name={"en": "Rev"})
        services.enroll(self.rev, self.j, ROLE_ID_REVIEWER)
        self.issue = Issue.objects.create(journal=self.j, volume=1, number="1", year=2026)

    def test_full_cycle(self):
        c = self.client
        # 1. register an author
        r = c.post("/t/user/register", {"givenName": "Ann", "familyName": "Author", "affiliation": "Uni", "country": "CA",
                                        "email": "ann@x.org", "username": "ann", "password": "secret123", "password2": "secret123"})
        self.assertEqual(r.status_code, 200)
        ann = User.objects.get(username="ann")
        self.assertTrue(ann.has_role(self.j, 65536))

        # 2. submission wizard
        section = self.j.sections.first()
        r = c.post("/t/submission", {"sectionId": section.pk, "title": "My Paper"})
        sub = sm.Submission.objects.get(submitter=ann)
        self.assertRedirects(r, f"/t/submission/{sub.pk}/details")
        c.post(f"/t/submission/{sub.pk}/details", {"title": "My Paper", "abstract": "Abstract text", "keywords": "a, b", "action": "next"})
        genre = self.j.genres.get(entry_key="SUBMISSION")
        c.post(f"/t/submission/{sub.pk}/files", {"action": "upload", "genreId": genre.pk, "file": SimpleUploadedFile("paper.pdf", b"%PDF-1.4 test")})
        r = c.post(f"/t/submission/{sub.pk}/review", {"action": "submit"})
        sub.refresh_from_db()
        self.assertEqual(sub.submission_progress, "", r.content[:2000])
        self.assertTrue(sub.stage_assignments.filter(user=self.editor).exists())

        # 3. editor sends to review and assigns a reviewer
        c.force_login(self.editor)
        c.post(f"/t/workflow/{sub.pk}/decision/{wm.DECISION_EXTERNAL_REVIEW}", {"message": "to review"})
        sub.refresh_from_db()
        self.assertEqual(sub.stage_id, sm.STAGE_EXTERNAL_REVIEW)
        rnd = sub.review_rounds.get()
        self.assertTrue(sub.files.filter(file_stage=sm.FILE_REVIEW_FILE, review_round=rnd).exists())
        c.post(f"/t/workflow/{sub.pk}/reviewer/add", {"reviewRoundId": rnd.pk, "reviewerId": self.rev.pk, "reviewMethod": 2})
        ra = wm.ReviewAssignment.objects.get(reviewer=self.rev)

        # 4. reviewer accepts, downloads file and submits
        c.force_login(self.rev)
        c.post(f"/t/reviewer/submission/{ra.pk}", {"action": "accept"})
        f = sub.files.filter(file_stage=sm.FILE_REVIEW_FILE).first()
        self.assertEqual(c.get(f"/t/file/{f.pk}").status_code, 200)
        c.post(f"/t/reviewer/submission/{ra.pk}", {"action": "submit", "recommendation": 1, "comments": "Great"})
        ra.refresh_from_db()
        self.assertIsNotNone(ra.date_completed)
        rnd.refresh_from_db()
        # As in OJS: a submitted review is "ready" until an editor confirms it.
        self.assertEqual(ra.status_id, wm.RA_STATUS_RECEIVED)
        self.assertEqual(rnd.status, wm.ROUND_STATUS_REVIEWS_READY)
        # reviewer cannot open the editorial workflow
        self.assertEqual(c.get(f"/t/workflow/index/{sub.pk}").status_code, 403)
        c.force_login(self.editor)
        c.post(f"/t/workflow/{sub.pk}/reviewer/{ra.pk}/thank")
        rnd.refresh_from_db()
        self.assertEqual(rnd.status, wm.ROUND_STATUS_REVIEWS_COMPLETED)

        # 5. accept -> copyediting -> production
        c.force_login(self.editor)
        c.post(f"/t/workflow/{sub.pk}/decision/{wm.DECISION_ACCEPT}")
        c.post(f"/t/workflow/{sub.pk}/decision/{wm.DECISION_SEND_TO_PRODUCTION}")
        sub.refresh_from_db()
        self.assertEqual(sub.stage_id, sm.STAGE_PRODUCTION)

        # 6. galley + issue + publish (scheduled until issue is published)
        c.post(f"/t/workflow/{sub.pk}/galley", {"action": "add", "label": "PDF", "file": SimpleUploadedFile("final.pdf", b"%PDF-1.4 final")})
        c.post(f"/t/workflow/{sub.pk}/publication", {"part": "issue", "issueId": self.issue.pk, "sectionId": section.pk})
        c.post(f"/t/workflow/{sub.pk}/publish", {"action": "publish"})
        sub.refresh_from_db()
        self.assertEqual(sub.status, sm.STATUS_SCHEDULED)
        c.logout()
        self.assertEqual(c.get(f"/t/article/view/{sub.pk}").status_code, 404)

        c.force_login(self.editor)
        c.post(f"/t/manageIssues/{self.issue.pk}/publish")
        sub.refresh_from_db()
        self.assertEqual(sub.status, sm.STATUS_PUBLISHED)

        # 7. public pages
        c.logout()
        r = c.get(f"/t/article/view/{sub.pk}")
        self.assertContains(r, "My Paper")
        self.assertContains(r, "obj_galley_link")
        self.assertContains(c.get("/t/"), "My Paper")  # current issue TOC on the homepage
        self.assertContains(c.get("/t/search/search?query=Paper"), "My Paper")
        galley = sub.current_publication.galleys.get()
        self.assertEqual(c.get(f"/t/article/download/{sub.pk}/{galley.pk}").status_code, 200)

    def test_decline_and_revert(self):
        author = User.objects.create_user("a", "a@x.org", "pw123456")
        sub = services.start_submission(self.j, author, self.j.sections.first())
        services.complete_submission(sub, author)
        services.record_decision(sub, self.editor, wm.DECISION_INITIAL_DECLINE)
        self.assertEqual(sub.status, sm.STATUS_DECLINED)
        services.record_decision(sub, self.editor, wm.DECISION_REVERT_INITIAL_DECLINE)
        self.assertEqual(sub.status, sm.STATUS_QUEUED)
        with self.assertRaises(PermissionError):
            services.record_decision(sub, author, wm.DECISION_ACCEPT)
