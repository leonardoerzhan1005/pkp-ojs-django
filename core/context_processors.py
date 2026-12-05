from django.conf import settings

from core.models import Site


def ojs(request):
    journal = getattr(request, "journal", None)
    site = Site.get()
    match = getattr(request, "resolver_match", None)
    url_name = match.url_name if match else ""
    page, _, op = (url_name or "index").partition("_")
    roles = set()
    unread = 0
    if request.user.is_authenticated:
        from workflow.models import Notification

        unread = Notification.objects.filter(user=request.user, date_read__isnull=True).count()
        if journal:
            roles = request.user.role_ids(journal)
    return {
        "currentJournal": journal,
        "currentContext": journal,
        "site": site,
        "requestedPage": page,
        "requestedOp": op or "index",
        "currentLocale": getattr(request, "locale", settings.OJS_DEFAULT_LOCALE),
        "supportedLocales": settings.OJS_LOCALES,
        "userRoles": roles,
        "unreadNotificationCount": unread,
        "brandImage": "templates/images/ojs_brand.png",
    }
