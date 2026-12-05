"""Minimal allow-list HTML sanitizer (equivalent of OJS strip_unsafe_html)."""
from html import escape
from html.parser import HTMLParser

ALLOWED_TAGS = {
    "a", "b", "blockquote", "br", "code", "div", "em", "h1", "h2", "h3", "h4", "h5", "h6",
    "hr", "i", "img", "li", "ol", "p", "pre", "span", "strong", "sub", "sup", "table", "tbody",
    "td", "th", "thead", "tr", "u", "ul", "abbr", "cite", "q", "small", "figure", "figcaption",
}
ALLOWED_ATTRS = {"href", "title", "src", "alt", "class", "id", "target", "rel", "width", "height", "colspan", "rowspan"}
VOID = {"br", "hr", "img"}


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
            return
        if tag not in ALLOWED_TAGS:
            return
        parts = []
        for name, value in attrs:
            if name not in ALLOWED_ATTRS or value is None:
                continue
            if name in ("href", "src") and value.strip().lower().startswith(("javascript:", "data:", "vbscript:")):
                continue
            parts.append(f' {name}="{escape(value, quote=True)}"')
        self.out.append(f"<{tag}{''.join(parts)}>")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
            return
        if tag in ALLOWED_TAGS and tag not in VOID:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(escape(data, quote=False))


def strip_unsafe_html(value):
    if not value:
        return ""
    parser = _Sanitizer()
    parser.feed(str(value))
    parser.close()
    return "".join(parser.out)
