from django.http import Http404

from core import i18n


class ContextMiddleware:
    """Resolves the journal ("context" in OJS terms) from the URL and the UI locale.

    OJS URLs look like /index.php/<journalPath>/<page>/<op>/<args>; here they are
    /<journalPath>/<page>/<op>/<args>. Views receive the journal as request.journal.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.journal = None
        locale = request.GET.get("setLocale") or request.session.get("locale")
        if request.GET.get("setLocale"):
            request.session["locale"] = request.GET["setLocale"]
        i18n.set_locale(locale)
        request.locale = i18n.get_locale()
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        path = view_kwargs.pop("journal_path", None)
        if path is not None:
            from journals.models import Journal

            journal = Journal.objects.filter(path=path, enabled=True).first()
            if journal is None and not (request.user.is_authenticated and request.user.is_superuser):
                raise Http404("Journal not found")
            if journal is None:
                journal = Journal.objects.filter(path=path).first()
                if journal is None:
                    raise Http404("Journal not found")
            request.journal = journal
            if request.session.get("locale") is None and journal.primary_locale:
                i18n.set_locale(journal.primary_locale)
                request.locale = i18n.get_locale()
        return None
