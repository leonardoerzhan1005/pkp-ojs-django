# pkp-ojs-django — Open Journal Systems rewritten in Django

**This is [Open Journal Systems (OJS) 3.5](https://pkp.sfu.ca/software/ojs/) by the Public Knowledge Project,
rewritten from PHP to Python/Django.**

OJS is the most widely used open-source platform for scholarly journals: manuscript submission,
peer review, the editorial workflow, issues and publishing on the journal website. This project
follows OJS in logic and appearance but is built on Django. It was made for convenience: a Python
and Django codebase is easier to run, adapt and maintain.

> This project is not affiliated with the Public Knowledge Project and is not an official version of OJS.

## Status: actively developed

Already ported:

- the public journal site (OJS default theme: home page, issues, articles, "About" pages);
- article submission (the OJS 3.5 submission wizard);
- the editorial dashboard: submissions with views and counters, the submission workflow page,
  editorial decisions, reviewers, discussions, publication;
- the author's submission page and the reviewer's workspace;
- issue management;
- importing a journal from an existing OJS installation (database dump + files).

The project will keep evolving. The more stars ⭐ the repository gets, the more time we can invest
in it: stars show that the project is needed and help decide what to improve first.

## Contributing

You are welcome to contribute improvements:

1. Fork the repository and create a branch for your change.
2. Make your changes and check that the tests pass: `.venv/bin/python manage.py test`.
3. Open a Pull Request describing what you changed and why.

Found a bug or have an idea? Open an Issue. Especially welcome: porting the remaining parts of OJS
(journal settings, statistics, plugins, DOI), translations and tests.

## How the port is built

Original OJS sources for reference: https://github.com/pkp/ojs (branch `stable-3_5_0`).

**The public site is unchanged.** The Smarty templates of the default theme were converted to Django
templates with the same markup and CSS classes. The CSS is built from the theme's original LESS files,
and interface strings come from the original OJS `.po` files (en, ru). So the site looks and labels
everything exactly like OJS.

## Running

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo          # demo journal /demo/ with users, issues and articles
.venv/bin/python manage.py runserver
```

Open http://localhost:8000/ (journal: `/demo/`, Django admin: `/admin/`).
Demo users: `admin`, `editor`, `seceditor`, `reviewer1`, `reviewer2`, `author`.
The password is set in `DEMO_PASSWORD` in `core/management/commands/seed_demo.py` (development only).
Emails are printed to the server console (`EMAIL_BACKEND = console`).

Tests (full cycle: registration → submission → review → decisions → publication):

```bash
.venv/bin/python manage.py test workflow
```

## Importing a journal from OJS

The importer reads a regular `mysqldump` of an OJS 3.x database; MySQL itself is not required:

```bash
.venv/bin/python manage.py import_ojs dump.sql.gz \
    --files-dir  /path/to/files_dir \
    --public-dir /path/to/public_files_dir \
    [--journal path] [--replace]
```

What is imported:
- journal settings, theme (colour, home page description), logo and home page image;
- users; OJS passwords (bcrypt) keep working and are rehashed to the Django format on first login;
- user groups and roles, sections, genres;
- issues: order, current issue, covers, issue galleys, DOIs;
- articles: publication versions, keywords, subjects, authors with affiliations and ORCID, galleys;
- files: only those present in `--files-dir` are copied; the rest are recorded as `ojs_missing/<path>`;
- review: rounds, reviewers, reviewer comments, decisions, participants, discussions, announcements.

If a username is already taken by a user with a different email, the suffix `_<journal path>` is added.
Import code: `core/ojs_import/`.

## OJS → Django mapping

| OJS (PHP) | Django |
|---|---|
| `journals`, `journal_settings` (context) | `journals.Journal` (multilingual fields as JSON `{locale: value}`) |
| `sections`, `categories`, `genres`, `announcements` | `journals.Section/Category/Genre/Announcement` |
| `users`, `user_groups`, `user_user_groups`, `Role::ROLE_ID_*` | `accounts.User/UserGroup/UserUserGroup` (same role IDs) |
| `submissions`, `publications`, `authors` | `submissions.Submission/Publication/Author` |
| `submission_files` (`SUBMISSION_FILE_*` stages), `genres` | `submissions.SubmissionFile` (same constants) |
| `publication_galleys` | `submissions.Galley` |
| `issues`, `issue_galleys` | `issues.Issue/IssueGalley` (`getIssueIdentification` ported) |
| `stage_assignments` | `workflow.StageAssignment` |
| `review_rounds`, `review_assignments`, `submission_comments` | `workflow.ReviewRound/ReviewAssignment/ReviewComment` |
| `edit_decisions`, `classes/decision/*` | `workflow.EditorDecision` + `workflow/services.py` |
| `queries`, `notes` (discussions) | `workflow.Query/QueryNote` |
| `event_log`, `notifications` | `workflow.EventLog/Notification` |
| Repo/Service classes | `workflow/services.py`: all business logic, thin views |
| `PKPLocale` + `.po` | `core/i18n.py`: `{% translate "key" param=... %}` tag |
| Smarty `{url}` | `{% jurl "page_op" args %}` tag |
| URL `/index.php/<journal>/<page>/<op>/<args>` | `/<journal>/<page>/<op>/<args>`: same page/op |

## What already works

**Public site** (default theme 1:1): journal list, journal home page (description, announcements,
current issue), issue archive with pagination, issue table of contents by section, article page
(authors, affiliations, ORCID, DOI, keywords, abstract, references, galleys, versions, CC licence with
badge, `citation_*` meta tags for Google Scholar), galley viewing and download, search (text, author,
years), About, Submissions, Editorial Team, Contact, Privacy Statement, announcements, categories,
login/logout, registration, password reset, profile, en/ru language switch.

**Backend (editorial workflow)**:
- submission wizard (section + checklist → details → files → contributors → comments for the editor → review and submit, with copyright agreement);
- automatic assignment of section editors (or editors-in-chief) on submission;
- dashboard: "Assigned to me", "Active", "Archived", "Reviews", "My submissions"; search and stage filter; notifications;
- Submission → Review → Copyediting → Production stages with OJS decisions: send to review, skip review, accept, decline, request revisions, resubmit for review, new round, send to production, back to previous stage, revert decline, recommend-only editor recommendations;
- review rounds, reviewer assignment (deadlines, method: double-blind / blind / open, message), cancel and reinstate, thank reviewer, review rating, choosing files for reviewers;
- reviewer: 4 steps as in OJS (request: accept/decline with competing interests → guidelines → files + review + recommendation + attachments → completion);
- author: submission page with decisions, visible reviews, revision upload and discussions;
- participants (assigning users to groups per submission), discussions with files, event log;
- Publication tab: title and abstract, metadata, contributors (order, primary contact), references, licence, issue, section, pages, URL path, cover image, DOI, galleys (file or remote URL);
- publishing: an article in an unpublished issue becomes Scheduled and is published with the issue; unpublishing; new versions;
- issues: create and edit, article order, issue galleys, cover, publish, unpublish, "current issue".

**Django admin** (`/admin/`) temporarily replaces journal, section, user group and site settings.

## Not yet done (next steps)

- Journal settings UI (currently via `/admin/`), navigation menus, highlights
- OJS email templates (`emails.po`) with variables; currently plain texts
- Subscriptions and payments, DOI registration (Crossref), OAI-PMH, export/import (Native XML)
- Statistics (COUNTER/SUSHI), plugins, ORCID OAuth, full-text PDF search
- REST API (business logic already lives in `workflow/services.py`, so DRF can be added on top)
- The backend uses server-rendered templates styled after OJS 3.5; in OJS 3.5 it is a Vue application, which could replace them later

## License

This project is a port of [Open Journal Systems](https://pkp.sfu.ca/software/ojs/) (Public Knowledge Project) to Django.
Templates, styles and localisation strings are taken from OJS 3.5 and, like OJS, are distributed under the
GNU GPL v3 — see [LICENSE](LICENSE).
