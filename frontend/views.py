"""Public (reader-facing) pages — port of OJS pages/{index,issue,article,search,about,...}."""
import secrets
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.clickjacking import xframe_options_sameorigin

from accounts.models import ROLE_ID_REVIEWER, User, UserUserGroup
from core.i18n import tr, translate
from core.models import Site
from frontend.helpers import cc_license_badge, countries, is_restricted, issue_toc_sections, message_page
from issues.models import Issue
from journals.models import Announcement, Category, Journal
from submissions.models import STATUS_PUBLISHED, Galley, Publication, Submission
from workflow import services
from workflow.models import ReviewAssignment


# ------------------------------------------------------------------ index


def index_site(request):
    site = Site.get()
    journals = Journal.objects.filter(enabled=True)
    if site.redirect_journal_id:
        return redirect("index", site.redirect_journal.path)
    if journals.count() == 1:
        return redirect("index", journals.first().path)
    return render(request, "frontend/pages/indexSite.html", {"journals": journals})


def _announcements(journal, limit=None):
    if not journal.enable_announcements:
        return []
    qs = Announcement.objects.filter(journal=journal).filter(Q(date_expire__isnull=True) | Q(date_expire__gte=date.today()))
    return list(qs[:limit] if limit else qs)


def index(request):
    journal = request.journal
    issue = journal.issues.filter(published=True, is_current=True).first()
    ctx = {"announcements": _announcements(journal, journal.num_announcements_homepage)}
    if issue:
        ctx.update(issue=issue, publishedSubmissions=issue_toc_sections(issue, request.user))
    return render(request, "frontend/pages/indexJournal.html", ctx)


# ------------------------------------------------------------------ issues


def _get_issue(journal, best_id, user):
    qs = journal.issues.all()
    issue = qs.filter(url_path=best_id).first() if not str(best_id).isdigit() else qs.filter(pk=best_id).first() or qs.filter(url_path=best_id).first()
    if issue is None:
        raise Http404
    if not issue.published and not (user.is_authenticated and user.is_editor(journal)):
        raise Http404
    return issue


def issue_current(request):
    issue = request.journal.issues.filter(published=True, is_current=True).first()
    if issue:
        return redirect("issue_view", request.journal.path, issue.best_id)
    return render(request, "frontend/pages/issue.html", {"issue": None})


def issue_archive(request, page=1):
    journal = request.journal
    per_page = journal.items_per_page or 25
    qs = journal.issues.filter(published=True).order_by("seq", "-year", "-volume", "-number", "-date_published")
    paginator = Paginator(qs, per_page)
    if page > max(1, paginator.num_pages):
        raise Http404
    page_obj = paginator.page(page)
    title = translate("archive.archivesPageNumber", pageNumber=page) if page > 1 else translate("archive.archives")
    ctx = {"issues": page_obj.object_list, "pageTitle": title, "total": paginator.count,
           "showingStart": page_obj.start_index(), "showingEnd": page_obj.end_index()}
    if page_obj.has_previous():
        ctx["prevUrl"] = reverse("issue_archive", args=[journal.path, page - 1]) if page > 2 else reverse("issue_archive", args=[journal.path])
    if page_obj.has_next():
        ctx["nextUrl"] = reverse("issue_archive", args=[journal.path, page + 1])
    return render(request, "frontend/pages/issueArchive.html", ctx)


def issue_view(request, issue_id, galley_id=None):
    issue = _get_issue(request.journal, issue_id, request.user)
    if galley_id:
        galley = get_object_or_404(issue.galleys, Q(url_path=galley_id) | Q(pk=int(galley_id) if galley_id.isdigit() else 0))
        return render(request, "frontend/pages/galley_view.html", {
            "title": issue.identification(), "galley": galley, "isIssue": True,
            "parentUrl": reverse("issue_view", args=[request.journal.path, issue.best_id]),
            "downloadUrl": galley.file.url, "inlineUrl": galley.file.url,
        })
    return render(request, "frontend/pages/issue.html", {"issue": issue, "publishedSubmissions": issue_toc_sections(issue, request.user)})


# ------------------------------------------------------------------ articles


def _get_article(request, best_id):
    journal = request.journal
    qs = Submission.objects.filter(journal=journal).select_related("current_publication")
    sub = qs.filter(publications__url_path=best_id).first()
    if sub is None and str(best_id).isdigit():
        sub = qs.filter(pk=best_id).first()
    if sub is None:
        raise Http404
    return sub


def _can_preview(user, submission):
    return user.is_authenticated and services.can_access_workflow(user, submission)


def article_view(request, article_id, galley_id=None, version=None):
    article = _get_article(request, article_id)
    journal = request.journal
    if version:
        publication = get_object_or_404(article.publications, pk=version)
    else:
        publication = article.current_publication
    preview = _can_preview(request.user, article)
    if publication is None or (publication.status != STATUS_PUBLISHED and not preview):
        raise Http404
    restricted = is_restricted(journal, publication, request.user)

    galleys = list(publication.galleys.select_related("submission_file__genre").filter(is_approved=True) if not preview else publication.galleys.select_related("submission_file__genre"))
    if galley_id:
        galley = next((g for g in galleys if g.best_id == str(galley_id)), None)
        if galley is None:
            raise Http404
        if restricted:
            return redirect(reverse("login_index", args=[journal.path]) + f"?source={request.path}")
        if galley.url_remote:
            return HttpResponseRedirect(galley.url_remote)
        dl = reverse("article_download", args=[journal.path, article.best_id, galley.best_id])
        if galley.is_html:
            return _serve_galley(galley, inline=True)
        return render(request, "frontend/pages/galley_view.html", {
            "title": publication.full_title(), "galley": galley, "isIssue": False,
            "parentUrl": reverse("article_view", args=[journal.path, article.best_id]),
            "downloadUrl": dl, "inlineUrl": dl + "?inline=1",
        })

    published = list(article.published_publications())
    authors = list(publication.authors.select_related("user_group"))
    return render(request, "frontend/pages/article.html", {
        "article": article,
        "publication": publication,
        "currentPublication": article.current_publication,
        "firstPublication": published[0] if published else publication,
        "publishedPublications": list(reversed(published)),
        "issue": publication.issue if publication.issue and (publication.issue.published or preview) else None,
        "section": publication.section,
        "categories": list(publication.categories.all()),
        "authors": authors,
        "biographies": [a for a in authors if a.loc("biography")],
        "keywords": publication.localized_keywords(),
        "primaryGalleys": [g for g in galleys if not g.is_supplementary],
        "supplementaryGalleys": [g for g in galleys if g.is_supplementary],
        "restricted": restricted,
        "ccLicenseBadge": cc_license_badge(publication.license_url),
    })


def _serve_galley(galley, inline=False):
    f = galley.submission_file
    if f is None or not f.file or not f.file.storage.exists(f.file.name):
        raise Http404
    return FileResponse(f.file.open("rb"), as_attachment=not inline, filename=f.filename, content_type=f.mimetype)


@xframe_options_sameorigin
def article_download(request, article_id, galley_id):
    article = _get_article(request, article_id)
    pubs = article.publications.all() if _can_preview(request.user, article) else article.publications.filter(status=STATUS_PUBLISHED)
    galley = Galley.objects.filter(publication__in=pubs).filter(Q(url_path=galley_id) | Q(pk=int(galley_id) if str(galley_id).isdigit() else 0)).first()
    if galley is None:
        raise Http404
    if is_restricted(request.journal, galley.publication, request.user):
        return redirect(reverse("login_index", args=[request.journal.path]) + f"?source={request.path}")
    return _serve_galley(galley, inline=request.GET.get("inline") == "1")


# ------------------------------------------------------------------ search


def search(request):
    journal = request.journal
    query = request.GET.get("query", "").strip()
    authors = request.GET.get("authors", "").strip()
    y_from = request.GET.get("dateFromYear") or ""
    y_to = request.GET.get("dateToYear") or ""
    searched = bool(query or authors or y_from or y_to) or request.resolver_match.url_name == "search_search"
    results = services.search_articles(
        journal, query, authors,
        date(int(y_from), 1, 1) if y_from.isdigit() else None,
        date(int(y_to), 12, 31) if y_to.isdigit() else None,
    ) if searched else Submission.objects.none()
    page_obj = Paginator(results, journal.items_per_page or 25).get_page(request.GET.get("page"))
    years = sorted({p.year for p in Publication.objects.filter(submission__journal=journal, status=STATUS_PUBLISHED).dates("date_published", "year")} or {timezone.now().year}, reverse=True)
    return render(request, "frontend/pages/search.html", {
        "query": query, "authors": authors, "page_obj": page_obj, "searched": searched,
        "years": years, "dateFromYear": int(y_from) if y_from.isdigit() else None, "dateToYear": int(y_to) if y_to.isdigit() else None,
    })


# ------------------------------------------------------------------ about / static


def about(request):
    return render(request, "frontend/pages/about.html")


def about_submissions(request):
    sections = request.journal.sections.filter(is_inactive=False)
    if not (request.user.is_authenticated and request.user.is_editor(request.journal)):
        sections = sections.filter(editor_restricted=False)
    return render(request, "frontend/pages/submissions.html", {"sections": sections})


def about_contact(request):
    return render(request, "frontend/pages/contact.html")


def about_masthead(request):
    journal = request.journal
    roles = []
    for group in journal.user_groups.filter(masthead=True):
        members = list(UserUserGroup.objects.filter(user_group=group, date_end__isnull=True).select_related("user"))
        if members:
            roles.append({"group": group, "members": members})
    year = timezone.now().year - 1
    reviewers = User.objects.filter(
        review_assignments__submission__journal=journal, review_assignments__date_completed__year=year
    ).distinct()
    return render(request, "frontend/pages/editorialMasthead.html", {"mastheadRoles": roles, "reviewers": reviewers, "previousYear": year})


def about_privacy(request):
    journal = request.journal
    text = journal.loc("privacy_statement") if journal else Site.get().loc("privacy_statement")
    return render(request, "frontend/pages/privacy.html", {"privacyStatement": text})


def about_system(request):
    return render(request, "frontend/pages/aboutThisPublishingSystem.html")


def announcement_index(request):
    if not request.journal.enable_announcements:
        raise Http404
    return render(request, "frontend/pages/announcements.html", {"announcements": _announcements(request.journal)})


def announcement_view(request, announcement_id):
    ann = get_object_or_404(Announcement, pk=announcement_id, journal=request.journal)
    return render(request, "frontend/pages/announcement.html", {"announcement": ann})


def catalog_category(request, path):
    category = get_object_or_404(Category, journal=request.journal, path=path)
    articles = Submission.objects.filter(
        journal=request.journal, status=STATUS_PUBLISHED, current_publication__categories=category
    ).select_related("current_publication").order_by("-current_publication__date_published")
    return render(request, "frontend/pages/catalogCategory.html", {"category": category, "articles": articles})


# ------------------------------------------------------------------ auth


def _home(request):
    return reverse("index", args=[request.journal.path]) if request.journal else reverse("index_site")


def _safe_source(request, source):
    if source and url_has_allowed_host_and_scheme(source, allowed_hosts={request.get_host()}):
        return source
    return None


def login_index(request):
    if request.user.is_authenticated:
        return redirect(reverse("dashboard_index", args=[request.journal.path]) if request.journal else _home(request))
    ctx = {"source": request.GET.get("source", ""), "username": ""}
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        user = authenticate(request, username=username, password=request.POST.get("password", ""))
        if user is not None:
            login(request, user)
            user.date_last_login = timezone.now()
            user.save(update_fields=["date_last_login"])
            if not request.POST.get("remember"):
                request.session.set_expiry(0)
            target = _safe_source(request, request.POST.get("source"))
            if target:
                return redirect(target)
            if request.journal:
                return redirect("dashboard_index", request.journal.path)
            first = Journal.objects.filter(enabled=True).first()
            return redirect(reverse("dashboard_index", args=[first.path]) if first else _home(request))
        ctx.update(error="user.login.loginError", username=username, source=request.POST.get("source", ""))
    return render(request, "frontend/pages/userLogin.html", ctx)


def login_signout(request):
    logout(request)
    return redirect(_home(request))


def login_lost_password(request):
    ctx = {}
    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user:
            token = secrets.token_urlsafe(24)
            cache.set(f"pwreset:{token}", user.pk, timeout=3600 * 2)
            path = reverse("login_resetPassword", args=[request.journal.path, token]) if request.journal else reverse("login_resetPassword", args=[token])
            send_mail(translate("user.login.resetPassword"), f"{request.build_absolute_uri(path)}", None, [user.email], fail_silently=True)
        ctx["sent"] = True
    return render(request, "frontend/pages/userLostPassword.html", ctx)


def login_reset_password(request, token):
    user_id = cache.get(f"pwreset:{token}")
    if not user_id:
        return render(request, "frontend/pages/userResetPassword.html", {"invalid": True})
    ctx = {}
    if request.method == "POST":
        p1, p2 = request.POST.get("password", ""), request.POST.get("password2", "")
        if len(p1) < Site.get().min_password_length:
            ctx["error"] = translate("user.register.form.passwordLengthRestriction", length=Site.get().min_password_length)
        elif p1 != p2:
            ctx["error"] = translate("user.register.form.passwordsDoNotMatch")
        else:
            user = User.objects.get(pk=user_id)
            user.set_password(p1)
            user.save()
            cache.delete(f"pwreset:{token}")
            messages.success(request, translate("user.login.resetPassword") + " ✓")
            return redirect(reverse("login_index", args=[request.journal.path]) if request.journal else reverse("login_index"))
    return render(request, "frontend/pages/userResetPassword.html", ctx)


def user_register(request):
    journal = request.journal
    if journal and journal.disable_user_reg:
        return message_page(request, "user.register", "user.register.registrationDisabled")
    if request.user.is_authenticated:
        return redirect(_home(request))
    reviewer_group = journal.user_groups.filter(role_id=ROLE_ID_REVIEWER, permit_self_registration=True).first() if journal else None
    form = request.POST if request.method == "POST" else {}
    errors = []
    if request.method == "POST":
        min_len = Site.get().min_password_length
        username = form.get("username", "").strip()
        email = form.get("email", "").strip()
        if not form.get("givenName", "").strip():
            errors.append(translate("user.profile.form.givenNameRequired"))
        if not form.get("affiliation", "").strip():
            errors.append(tr("user.profile.form.affiliationRequired", "Affiliation is required"))
        if not form.get("country"):
            errors.append(translate("user.profile.form.countryRequired"))
        if not username or not username.replace("_", "").replace("-", "").replace(".", "").isalnum() or username.lower() != username:
            errors.append(translate("user.register.form.usernameAlphaNumeric"))
        elif User.objects.filter(username__iexact=username).exists():
            errors.append(translate("user.register.form.usernameExists"))
        if not email:
            errors.append(translate("user.profile.form.emailRequired"))
        elif User.objects.filter(email__iexact=email).exists():
            errors.append(translate("user.register.form.emailExists"))
        if len(form.get("password", "")) < min_len:
            errors.append(translate("user.register.form.passwordLengthRestriction", length=min_len))
        elif form.get("password") != form.get("password2"):
            errors.append(translate("user.register.form.passwordsDoNotMatch"))
        if journal and journal.loc("privacy_statement") and not form.get("privacyConsent"):
            errors.append(translate("user.profile.form.privacyConsentRequired"))
        if not errors:
            loc = request.locale
            user = User.objects.create_user(
                username=username, email=email, password=form["password"],
                given_name={loc: form["givenName"].strip()}, family_name={loc: form.get("familyName", "").strip()} if form.get("familyName") else {},
                affiliation={loc: form["affiliation"].strip()}, country=form["country"], interests=form.get("interests", ""),
                first_name=form["givenName"].strip()[:150], last_name=form.get("familyName", "").strip()[:150],
            )
            if journal:
                from accounts.models import ROLE_ID_AUTHOR, ROLE_ID_READER

                services.enroll(user, journal, ROLE_ID_READER)
                services.enroll(user, journal, ROLE_ID_AUTHOR)
                if reviewer_group and form.get("reviewerGroup"):
                    UserUserGroup.objects.get_or_create(user=user, user_group=reviewer_group)
            login(request, user, backend="accounts.backends.UsernameOrEmailBackend")
            target = _safe_source(request, form.get("source"))
            if target:
                return redirect(target)
            return message_page(request, "user.login.registrationComplete", "user.login.registrationComplete.instructions",
                                back=reverse("dashboard_index", args=[journal.path]) if journal else _home(request))
    return render(request, "frontend/pages/userRegister.html", {
        "form": form, "errors": errors, "countries": countries(), "reviewerGroup": reviewer_group, "source": request.GET.get("source", form.get("source", "") if form else ""),
    })


def user_profile(request):
    if not request.user.is_authenticated:
        return redirect((reverse("login_index", args=[request.journal.path]) if request.journal else reverse("login_index")) + f"?source={request.path}")
    user = request.user
    if request.method == "POST":
        loc = request.locale
        p = request.POST
        user.given_name = {**user.given_name, loc: p.get("givenName", "").strip()}
        user.family_name = {**user.family_name, loc: p.get("familyName", "").strip()}
        user.affiliation = {**user.affiliation, loc: p.get("affiliation", "").strip()}
        user.biography = {**user.biography, loc: p.get("biography", "").strip()}
        user.country = p.get("country", "")
        user.orcid = p.get("orcid", "").strip()
        user.url = p.get("url", "").strip()
        user.interests = p.get("interests", "").strip()
        email = p.get("email", "").strip()
        error = None
        if email and email.lower() != user.email.lower() and User.objects.filter(email__iexact=email).exists():
            error = translate("user.register.form.emailExists")
        else:
            user.email = email or user.email
        if p.get("password"):
            if not user.check_password(p.get("oldPassword", "")):
                error = translate("user.profile.form.oldPasswordInvalid")
            elif p["password"] != p.get("password2"):
                error = translate("user.register.form.passwordsDoNotMatch")
            else:
                user.set_password(p["password"])
        if error:
            messages.error(request, error)
        else:
            user.save()
            if p.get("password"):
                login(request, user, backend="accounts.backends.UsernameOrEmailBackend")
            messages.success(request, tr("user.profile.updatedProfile", "Profile updated"))
        return redirect(request.path)
    roles = UserUserGroup.objects.filter(user=user).select_related("user_group__journal")
    return render(request, "frontend/pages/userProfile.html", {"countries": countries(), "roles": roles})
