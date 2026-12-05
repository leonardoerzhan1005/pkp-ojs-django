"""Template helpers mirroring the OJS Smarty plugins ({translate}, {url}, ...)."""
from django import template
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe

from core import i18n
from core.sanitize import strip_unsafe_html as _strip_unsafe

register = template.Library()


@register.simple_tag
def translate(key, **params):
    """{% translate "common.search" %} — same keys as OJS .po files."""
    return mark_safe(i18n.translate(str(key), **params))


@register.filter
def loc(value, locale=None):
    """{{ publication.title|loc }} — pick current locale from a multilingual field."""
    return i18n.localized(value, locale)


@register.filter
def strip_unsafe_html(value):
    return mark_safe(_strip_unsafe(value))


@register.filter
def striptags_plain(value):
    return strip_tags(value or "")


@register.filter
def date_short(value):
    return value.strftime("%Y-%m-%d") if value else ""


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.simple_tag(takes_context=True)
def jurl(context, name, *args, journal=None):
    """{% jurl "issue_view" issue.best_id %} — URL inside the current journal."""
    journal = journal or context.get("currentJournal")
    args = [a for a in args if a not in (None, "")]
    if journal is not None:
        return reverse(name, args=[journal.path, *args])
    return reverse(name, args=args)


@register.simple_tag
def query_merge(request, **kwargs):
    params = request.GET.copy()
    for k, v in kwargs.items():
        params[k] = v
    return "?" + params.urlencode()
