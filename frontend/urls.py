"""URL map mirroring OJS: /<journalPath>/<page>/<op>/<args> (without index.php)."""
from django.urls import include, path

from frontend import views as v

journal_patterns = [
    path("", v.index, name="index"),
    path("index", v.index),
    path("issue/current", v.issue_current, name="issue_current"),
    path("issue/archive", v.issue_archive, name="issue_archive"),
    path("issue/archive/<int:page>", v.issue_archive, name="issue_archive"),
    path("issue/view/<str:issue_id>", v.issue_view, name="issue_view"),
    path("issue/view/<str:issue_id>/<str:galley_id>", v.issue_view, name="issue_view"),
    path("article/view/<str:article_id>", v.article_view, name="article_view"),
    path("article/view/<str:article_id>/version/<int:version>", v.article_view, name="article_version"),
    path("article/view/<str:article_id>/<str:galley_id>", v.article_view, name="article_view"),
    path("article/download/<str:article_id>/<str:galley_id>", v.article_download, name="article_download"),
    path("search", v.search, name="search_index"),
    path("search/search", v.search, name="search_search"),
    path("about", v.about, name="about_index"),
    path("about/submissions", v.about_submissions, name="about_submissions"),
    path("about/contact", v.about_contact, name="about_contact"),
    path("about/editorialMasthead", v.about_masthead, name="about_editorialMasthead"),
    path("about/privacy", v.about_privacy, name="about_privacy"),
    path("about/aboutThisPublishingSystem", v.about_system, name="about_aboutThisPublishingSystem"),
    path("announcement", v.announcement_index, name="announcement_index"),
    path("announcement/view/<int:announcement_id>", v.announcement_view, name="announcement_view"),
    path("catalog/category/<slug:path>", v.catalog_category, name="catalog_category"),
    path("login", v.login_index, name="login_index"),
    path("login/signOut", v.login_signout, name="login_signOut"),
    path("login/lostPassword", v.login_lost_password, name="login_lostPassword"),
    path("login/resetPassword/<str:token>", v.login_reset_password, name="login_resetPassword"),
    path("user/register", v.user_register, name="user_register"),
    path("user/profile", v.user_profile, name="user_profile"),
    path("", include("backend.urls")),
]

urlpatterns = [
    path("", v.index_site, name="index_site"),
    path("login", v.login_index, name="login_index"),
    path("login/signOut", v.login_signout, name="login_signOut"),
    path("login/lostPassword", v.login_lost_password, name="login_lostPassword"),
    path("login/resetPassword/<str:token>", v.login_reset_password, name="login_resetPassword"),
    path("user/register", v.user_register, name="user_register"),
    path("user/profile", v.user_profile, name="user_profile"),
    path("about/aboutThisPublishingSystem", v.about_system, name="about_aboutThisPublishingSystem"),
    path("<slug:journal_path>/", include(journal_patterns)),
]
