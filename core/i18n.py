"""OJS-compatible localisation.

Loads the original OJS/pkp-lib gettext catalogues (locale_src/<locale>/*.po)
and exposes ``translate(key, **params)`` with the same ``{$param}`` placeholder
syntax that OJS uses. Missing keys render as ``##key##`` just like OJS.
"""
import re
import threading
from functools import lru_cache

import polib
from django.conf import settings

_state = threading.local()
_PARAM_RE = re.compile(r"\{\$(\w+)\}")


@lru_cache(maxsize=None)
def _catalog(locale):
    catalog = {}
    folder = settings.OJS_LOCALE_DIR / locale
    if folder.exists():
        # pkp_* (library) first so application strings override them, as in OJS.
        files = sorted(folder.glob("*.po"), key=lambda p: (not p.name.startswith("pkp_"), p.name))
        for path in files:
            for entry in polib.pofile(str(path)):
                if entry.msgstr:
                    catalog[entry.msgid] = entry.msgstr
    return catalog


def set_locale(locale):
    _state.locale = locale if locale in settings.OJS_LOCALES else settings.OJS_DEFAULT_LOCALE


def get_locale():
    return getattr(_state, "locale", settings.OJS_DEFAULT_LOCALE)


def translate(key, locale=None, **params):
    locale = locale or get_locale()
    text = _catalog(locale).get(key)
    if text is None and locale != settings.OJS_DEFAULT_LOCALE:
        text = _catalog(settings.OJS_DEFAULT_LOCALE).get(key)
    if text is None:
        return f"##{key}##"
    if params:
        text = _PARAM_RE.sub(lambda m: str(params.get(m.group(1), m.group(0))), text)
    return text


__ = translate


def localized(value, locale=None):
    """Return the localised entry of a multilingual JSON field ({locale: value})."""
    if not isinstance(value, dict):
        return value or ""
    locale = locale or get_locale()
    if value.get(locale):
        return value[locale]
    if value.get(settings.OJS_DEFAULT_LOCALE):
        return value[settings.OJS_DEFAULT_LOCALE]
    for v in value.values():
        if v:
            return v
    return ""


def tr(key, fallback=None, **params):
    """translate() that falls back to a plain string when the OJS key does not exist."""
    text = translate(key, **params)
    if text.startswith("##") and fallback is not None:
        return fallback
    return text
