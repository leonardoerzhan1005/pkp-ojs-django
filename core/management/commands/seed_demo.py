"""Creates a demo journal with users, issues, published articles and submissions in progress.

    python manage.py seed_demo           # idempotent-ish: refuses if the journal exists
    python manage.py seed_demo --reset   # wipes the demo journal first

Demo accounts (development only!) — all share the password in DEMO_PASSWORD below:
    admin (superuser, journal manager), editor, seceditor, reviewer1, reviewer2, author
"""
from datetime import date, timedelta

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import ROLE_ID_AUTHOR, ROLE_ID_MANAGER, ROLE_ID_READER, ROLE_ID_REVIEWER, ROLE_ID_SUB_EDITOR, User
from core.models import Site
from issues.models import Issue
from journals.models import Announcement, Category, Journal
from submissions import models as sm
from workflow import models as wm
from workflow import services

DEMO_PASSWORD = "ojsdemo123"


def tiny_pdf(title):
    """A valid single-page PDF with the article title (no external libs)."""
    text = title.replace("(", "[").replace(")", "]")[:80]
    stream = f"BT /F1 18 Tf 60 750 Td ({text}) Tj ET".encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


ARTICLES = [
    ("Machine Learning Approaches to Protein Folding", "Machine learning methods have transformed structural biology. We review recent deep learning architectures and evaluate them on benchmark datasets.", ["machine learning", "protein folding", "deep learning"], [("Anna", "Ivanova", "Moscow State University", "RU"), ("John", "Smith", "University of Toronto", "CA")]),
    ("Climate Variability in Central Asian Mountain Glaciers", "Using 30 years of satellite observations we quantify glacier mass loss in the Tien Shan and Pamir ranges.", ["glaciers", "climate change", "remote sensing"], [("Aibek", "Nurlanov", "Kyrgyz National University", "KG")]),
    ("Open Access Publishing and Citation Advantage", "We analyse two million articles to test whether open access articles receive more citations than subscription articles.", ["open access", "bibliometrics", "scholarly communication"], [("Maria", "Garcia", "Universidad de Barcelona", "ES"), ("Li", "Wei", "Peking University", "CN"), ("Sara", "Johnson", "Simon Fraser University", "CA")]),
    ("Цифровая трансформация научных журналов", "В статье рассматриваются современные тенденции цифровизации научных журналов в России и роль платформ с открытым исходным кодом.", ["цифровизация", "научные журналы", "OJS"], [("Пётр", "Сидоров", "Санкт-Петербургский государственный университет", "RU")]),
    ("A Survey of Byzantine Fault Tolerant Consensus", "We survey consensus protocols tolerant to Byzantine faults, from PBFT to modern chained-HotStuff variants, comparing throughput and latency.", ["distributed systems", "consensus", "BFT"], [("David", "Chen", "ETH Zurich", "CH")]),
]


class Command(BaseCommand):
    help = "Seed a demo journal"

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true")

    def handle(self, *args, reset=False, **opts):
        if reset:
            Journal.objects.filter(path="demo").delete()
        if Journal.objects.filter(path="demo").exists():
            self.stdout.write("Demo journal already exists (use --reset).")
            return
        site = Site.get()
        site.title = {"en": "OJS Demo Site", "ru": "Демо-сайт OJS"}
        site.save()

        j = Journal.objects.create(
            path="demo", primary_locale="en", supported_locales=["en", "ru"],
            name={"en": "Journal of Open Research", "ru": "Журнал открытых исследований"},
            acronym={"en": "JOR"},
            description={"en": "<p>The <strong>Journal of Open Research</strong> is a peer-reviewed open access journal publishing original research across the sciences and humanities.</p>",
                         "ru": "<p><strong>Журнал открытых исследований</strong> — рецензируемый журнал открытого доступа, публикующий оригинальные исследования в естественных и гуманитарных науках.</p>"},
            about={"en": "<p>Founded in 2024, the journal publishes two issues a year. All articles are published under a CC BY 4.0 license.</p><h2>Peer review</h2><p>All submissions undergo double-anonymous peer review by at least two reviewers.</p>",
                   "ru": "<p>Журнал основан в 2024 году и выходит два раза в год. Все статьи публикуются по лицензии CC BY 4.0.</p>"},
            author_guidelines={"en": "<p>Manuscripts should be 4000–8000 words, formatted according to APA 7th edition.</p>"},
            submission_checklist={"en": "<ul><li>The submission has not been previously published.</li><li>The file is in Microsoft Word or PDF format.</li><li>References include DOIs where available.</li></ul>"},
            copyright_notice={"en": "<p>Authors retain copyright and grant the journal right of first publication under CC BY 4.0.</p>"},
            privacy_statement={"en": "<p>The names and email addresses entered in this journal site will be used exclusively for the stated purposes of this journal.</p>"},
            review_guidelines={"en": "<p>Please assess originality, methodology, clarity and significance. Be constructive and specific.</p>"},
            license_terms={},
            page_footer={"en": "<p>Journal of Open Research · ISSN 1234-5678 (online)</p>"},
            online_issn="1234-5678", publisher_institution="Open Research Foundation",
            contact_name="Dr. Elena Petrova", contact_email="editor@example.org", mailing_address="Open Research Foundation\n1 University Ave\nToronto, Canada",
            support_name="Tech Support", support_email="support@example.org",
            license_url="https://creativecommons.org/licenses/by/4.0/",
        )
        services.install_journal_defaults(j)
        art = j.sections.first()
        rev = j.sections.create(title={"en": "Reviews", "ru": "Обзоры"}, abbrev={"en": "REV"}, seq=1, policy={"en": "<p>Critical reviews of recent literature.</p>"})
        cat = Category.objects.create(journal=j, path="computing", title={"en": "Computing", "ru": "Информатика"})

        def mk(username, given, family, aff, roles, superuser=False):
            u = User.objects.filter(username=username).first() or User.objects.create_user(
                username=username, email=f"{username}@example.org", password=DEMO_PASSWORD,
                given_name={"en": given}, family_name={"en": family}, affiliation={"en": aff}, country="CA",
                first_name=given, last_name=family, is_superuser=superuser, is_staff=superuser,
            )
            for r in roles:
                services.enroll(u, j, r)
            return u

        admin = mk("admin", "Site", "Administrator", "OJS", [ROLE_ID_MANAGER], superuser=True)
        editor = mk("editor", "Elena", "Petrova", "University of Toronto", [ROLE_ID_MANAGER])
        sec = mk("seceditor", "Omar", "Haddad", "Cairo University", [ROLE_ID_SUB_EDITOR])
        r1 = mk("reviewer1", "Julia", "Becker", "University of Vienna", [ROLE_ID_REVIEWER])
        r2 = mk("reviewer2", "Hiro", "Tanaka", "Kyoto University", [ROLE_ID_REVIEWER])
        author = mk("author", "Alex", "Morgan", "University of Edinburgh", [ROLE_ID_AUTHOR, ROLE_ID_READER])
        art.editors.add(sec)
        r1.interests = "machine learning, bioinformatics"
        r1.save()
        r2.interests = "climate, remote sensing"
        r2.save()

        now = timezone.now()
        i1 = Issue.objects.create(journal=j, volume=1, number="1", year=2025, title={"en": "Inaugural Issue", "ru": "Первый выпуск"}, description={"en": "<p>Our first issue.</p>"}, published=True, date_published=now - timedelta(days=300))
        i2 = Issue.objects.create(journal=j, volume=1, number="2", year=2025, title={"en": "Data and Society"}, published=True, date_published=now - timedelta(days=60))
        i3 = Issue.objects.create(journal=j, volume=2, number="1", year=2026, published=False)
        services.set_current_issue(i2)
        genre = j.genres.get(entry_key="SUBMISSION")

        for idx, (title, abstract, kws, authors) in enumerate(ARTICLES):
            issue = i1 if idx < 2 else i2
            sub = services.start_submission(j, author, art if idx != 4 else rev, "ru" if idx == 3 else "en")
            pub = sub.current_publication
            loc = sub.locale
            pub.title = {loc: title}
            pub.abstract = {loc: f"<p>{abstract}</p>"}
            pub.keywords = {loc: kws}
            pub.citations_raw = "Smith, J. (2020). An example reference. Journal of Examples, 1(1), 1–10. https://doi.org/10.1234/example\nDoe, A. (2019). Another reference. Press."
            pub.pages = f"{idx * 12 + 1}-{idx * 12 + 12}"
            pub.issue = issue
            pub.seq = idx
            pub.save()
            if idx == 4:
                pub.categories.add(cat)
            pub.authors.all().delete()
            for seq, (g, f, aff, c) in enumerate(authors):
                a = sm.Author.objects.create(publication=pub, given_name={loc: g}, family_name={loc: f}, affiliation={loc: aff}, country=c, email=f"{f.lower()}@example.org", seq=seq, user_group=services.default_group(j, ROLE_ID_AUTHOR),
                                             biography={loc: f"{g} {f} is a researcher at {aff}."} if seq == 0 else {})
                if seq == 0:
                    pub.primary_contact = a
                    pub.save()
            f = sm.SubmissionFile.objects.create(submission=sub, file_stage=sm.FILE_PROOF, genre=genre, name={loc: f"article-{sub.pk}.pdf"}, uploader=editor)
            f.file.save(f"article-{sub.pk}.pdf", ContentFile(tiny_pdf(title)), save=True)
            sm.Galley.objects.create(publication=pub, label="PDF", locale=loc, submission_file=f)
            sub.submission_progress = ""
            sub.date_submitted = now - timedelta(days=400 - idx * 30)
            sub.stage_id = sm.STAGE_PRODUCTION
            sub.save()
            services.publish(pub, editor)
            pub.date_published = issue.date_published.date()
            pub.save()

        # In review: submitted by author, sent to review, one reviewer assigned and done, one pending.
        s1 = services.start_submission(j, author, art, "en")
        p1 = s1.current_publication
        p1.title = {"en": "Graph Neural Networks for Molecular Property Prediction"}
        p1.abstract = {"en": "<p>We benchmark message passing neural networks on QM9 and propose a new attention-based readout.</p>"}
        p1.keywords = {"en": ["graph neural networks", "chemistry"]}
        p1.save()
        fs = sm.SubmissionFile.objects.create(submission=s1, file_stage=sm.FILE_SUBMISSION, genre=genre, name={"en": "manuscript.pdf"}, uploader=author)
        fs.file.save("manuscript.pdf", ContentFile(tiny_pdf("GNN manuscript")), save=True)
        services.complete_submission(s1, author)
        services.record_decision(s1, editor, wm.DECISION_EXTERNAL_REVIEW, "Your submission has been sent to review.")
        rnd = s1.review_rounds.first()
        ra1 = services.assign_reviewer(rnd, r1, editor)
        services.reviewer_respond(ra1, True)
        services.submit_review(ra1, 2, "Solid work. Please add an ablation study and compare with SchNet.", "Minor concerns only.")
        services.assign_reviewer(rnd, r2, editor)

        # Fresh submission waiting for the editor.
        s2 = services.start_submission(j, author, art, "en")
        p2 = s2.current_publication
        p2.title = {"en": "Urban Heat Islands and Green Roofs: A Meta-analysis"}
        p2.abstract = {"en": "<p>A meta-analysis of 87 studies on the cooling effect of green roofs.</p>"}
        p2.save()
        fs2 = sm.SubmissionFile.objects.create(submission=s2, file_stage=sm.FILE_SUBMISSION, genre=genre, name={"en": "green-roofs.pdf"}, uploader=author)
        fs2.file.save("green-roofs.pdf", ContentFile(tiny_pdf("Green roofs")), save=True)
        services.complete_submission(s2, author)

        Announcement.objects.create(journal=j, title={"en": "Call for papers: Volume 2", "ru": "Приём статей во 2-й том"}, description_short={"en": "<p>We invite submissions for Volume 2 (2026). Deadline: March 1.</p>", "ru": "<p>Приглашаем авторов подавать статьи во 2-й том. Срок — 1 марта.</p>"}, description={"en": "<p>We invite submissions for Volume 2 (2026). Topics include data science, climate and open scholarship.</p>"})
        Announcement.objects.create(journal=j, title={"en": "Journal indexed in DOAJ"}, description_short={"en": "<p>We are happy to announce indexing in the Directory of Open Access Journals.</p>"})
        self.stdout.write(self.style.SUCCESS(f"Demo journal created at /demo/  (users: admin, editor, seceditor, reviewer1, reviewer2, author; password: see DEMO_PASSWORD in {__file__})"))
