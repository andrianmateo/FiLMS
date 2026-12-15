from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    """People who still have a temporary password must choose their own before using FiLMS."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and getattr(user, "must_change_password", False):
            allowed = (reverse("accounts:password_change"), reverse("accounts:logout"))
            if request.path not in allowed and not request.path.startswith("/static/"):
                if request.method == "GET":
                    messages.info(request, "You are using a temporary password. Please choose your own password to continue.")
                return redirect("accounts:password_change")
        return self.get_response(request)
