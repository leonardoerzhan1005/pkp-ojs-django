from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from submissions.models import Submission
from workflow import services


def journal_login_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(reverse("login_index", args=[request.journal.path]) + f"?source={request.get_full_path()}")
        return view(request, *args, **kwargs)

    return wrapper


def editor_required(view):
    @wraps(view)
    @journal_login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_editor(request.journal):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def manager_required(view):
    @wraps(view)
    @journal_login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_manager(request.journal):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def get_submission(request, submission_id, check="workflow"):
    sub = get_object_or_404(Submission.objects.select_related("current_publication", "journal"), pk=submission_id, journal=request.journal)
    user = request.user
    if check == "workflow" and not services.can_access_workflow(user, sub):
        raise PermissionDenied
    if check == "editor" and not (services.is_editor_of(user, sub) or services.is_recommend_only(user, sub)):
        raise PermissionDenied
    if check == "author" and not (services.is_author_of(user, sub) or services.can_access_workflow(user, sub)):
        raise PermissionDenied
    return sub


def loc_set(field_value, locale, value):
    data = dict(field_value or {})
    data[locale] = value
    return data
