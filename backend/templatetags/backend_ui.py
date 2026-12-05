"""Backend shell of OJS 3.5: side menu (PKPTemplateManager::setupBackendPage + SideMenu.vue)."""
from django import template
from django.urls import reverse

from accounts.models import ROLE_ID_MANAGER, ROLE_ID_SITE_ADMIN, ROLE_ID_SUB_EDITOR, ROLE_ID_ASSISTANT
from backend import dashboard as D
from core.i18n import translate

register = template.Library()


@register.inclusion_tag("backend/_side_menu.html", takes_context=True)
def backend_menu(context):
    request = context["request"]
    journal, user = request.journal, request.user
    j = journal.path
    match = request.resolver_match
    url_name = match.url_name if match else ""
    current_view = request.GET.get("currentViewId")
    roles = D.user_roles(user, journal)
    items = []

    def views_group(page_key, label, icon, views):
        if not views:
            return
        base = D.review_assignments(journal, user) if page_key == D.PAGE_REVIEW_ASSIGNMENTS else D.submissions(journal)
        is_page = url_name == f"dashboard_{page_key}"
        first = views[0].id
        children = []
        for v in views:
            children.append({
                "label": v.name, "url": reverse(f"dashboard_{page_key}", args=[j]) + f"?currentViewId={v.id}",
                "badge": v.build(base).count() if v.show_count else None,
                "badge_attention": v.id == "reviews-overdue",
                "active": is_page and (current_view or first) == v.id,
            })
        if page_key != D.PAGE_REVIEW_ASSIGNMENTS:
            children.append({"label": translate("dashboard.startNewSubmission"), "url": reverse("submission_start", args=[j]), "active": url_name == "submission_start"})
        items.append({"label": translate(label), "icon": icon, "children": children, "open": is_page or not items})

    views_group(D.PAGE_EDITORIAL, "navigation.dashboards", "Dashboard", D.editorial_views(journal, user))
    views_group(D.PAGE_REVIEW_ASSIGNMENTS, "navigation.reviewAssignments", "ReviewAssignments", D.reviewer_views(journal, user))
    views_group(D.PAGE_MY_SUBMISSIONS, "navigation.mySubmissions", "MySubmissions", D.author_views(journal, user))
    # The menu opens the group of the current page; if none is current, the first one.
    if any(i.get("children") and any(c["active"] for c in i["children"]) for i in items):
        for i in items:
            i["open"] = any(c["active"] for c in i.get("children", []))

    editorial = roles & {ROLE_ID_SITE_ADMIN, ROLE_ID_MANAGER, ROLE_ID_SUB_EDITOR, ROLE_ID_ASSISTANT}
    if editorial:
        items.append({"label": translate("editor.navigation.issues"), "icon": "Issues", "url": reverse("manageIssues_index", args=[j]),
                      "active": (url_name or "").startswith("manageIssues")})
    if roles & {ROLE_ID_SITE_ADMIN, ROLE_ID_MANAGER}:
        items.append({"label": translate("announcement.announcements"), "icon": "Announcements", "url": reverse("admin:journals_announcement_changelist")})
        items.append({"label": translate("navigation.settings"), "icon": "Settings", "children": [
            {"label": translate("context.context"), "url": reverse("admin:journals_journal_change", args=[journal.pk])},
            {"label": translate("manager.users"), "url": reverse("admin:accounts_user_changelist")},
        ], "open": False})
    if user.is_superuser:
        items.append({"label": translate("navigation.admin"), "icon": "NavAdmin", "url": reverse("admin:index")})
    return {"items": items}


@register.simple_tag
def icon(name, cls="h-5 w-5"):
    from django.utils.html import format_html

    return format_html('<svg class="{}" aria-hidden="true" focusable="false"><use href="#icon-{}"></use></svg>', cls, name)
