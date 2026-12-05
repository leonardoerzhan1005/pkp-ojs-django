from functools import lru_cache

from django.shortcuts import render

from journals.models import PUBLISHING_MODE_SUBSCRIPTION
from submissions.models import ACCESS_OPEN, STATUS_PUBLISHED


@lru_cache(maxsize=1)
def countries():
    import pycountry

    return sorted(((c.alpha_2, c.name) for c in pycountry.countries), key=lambda x: x[1])


def message_page(request, title_key, message_key=None, message=None, back=None, status=200):
    return render(
        request, "frontend/pages/message.html",
        {"pageTitleKey": title_key, "messageKey": message_key, "message": message, "backLink": back}, status=status,
    )


def is_restricted(journal, publication, user=None):
    """Simplified IssueAction::subscribedUser — open access unless subscription mode."""
    if journal.publishing_mode != PUBLISHING_MODE_SUBSCRIPTION:
        return False
    if publication.access_status == ACCESS_OPEN:
        return False
    if publication.issue and publication.issue.access_status == 1:
        return False
    if user and user.is_authenticated and (user.is_editor(journal) or user.has_role(journal, 2097152)):
        return False
    return True


def issue_toc_sections(issue, user=None):
    """Port of IssueHandler::_setupIssueTemplate()'s publishedSubmissions grouping."""
    from submissions.models import Publication

    pubs = Publication.objects.filter(issue=issue, status__in=[STATUS_PUBLISHED, 5])  # published or scheduled
    pubs = pubs.select_related("submission", "section").prefetch_related("authors", "galleys__submission_file__genre")
    pubs = [p for p in pubs if p.submission.current_publication_id == p.id]
    pubs.sort(key=lambda p: ((p.section.seq if p.section else 999), p.seq, p.id))
    sections, index = [], {}
    for p in pubs:
        key = p.section_id
        if key not in index:
            title = "" if (p.section is None or p.section.hide_title) else p.section.loc("title")
            index[key] = {"title": title, "articles": []}
            sections.append(index[key])
        article = p.submission
        article.restricted = is_restricted(issue.journal, p, user)
        index[key]["articles"].append(article)
    return sections


CC_LICENSES = {
    "creativecommons.org/licenses/by-nc-nd/4.0": ("by-nc-nd", "Attribution-NonCommercial-NoDerivatives 4.0"),
    "creativecommons.org/licenses/by-nc/4.0": ("by-nc", "Attribution-NonCommercial 4.0"),
    "creativecommons.org/licenses/by-nc-sa/4.0": ("by-nc-sa", "Attribution-NonCommercial-ShareAlike 4.0"),
    "creativecommons.org/licenses/by-nd/4.0": ("by-nd", "Attribution-NoDerivatives 4.0"),
    "creativecommons.org/licenses/by/4.0": ("by", "Attribution 4.0"),
    "creativecommons.org/licenses/by-sa/4.0": ("by-sa", "Attribution-ShareAlike 4.0"),
}


def cc_license_badge(url):
    """Port of PKPApplication::getCCLicenseBadge()."""
    if not url:
        return ""
    for key, (code, name) in CC_LICENSES.items():
        if key in url:
            return (
                f'<a rel="license" href="{url}"><img alt="Creative Commons License" src="https://i.creativecommons.org/l/{code}/4.0/88x31.png" /></a>'
                f'<p>This work is licensed under a <a rel="license" href="{url}">Creative Commons {name} International License</a>.</p>'
            )
    return ""
