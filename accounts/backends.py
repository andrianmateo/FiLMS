from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class CaseInsensitiveModelBackend(ModelBackend):
    """Let people log in with 2024-ccs1-0001 or 2024-CCS1-0001, and 'Admin' or 'admin'."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if username is None or password is None:
            return None
        matches = list(User._default_manager.filter(**{f"{User.USERNAME_FIELD}__iexact": username})[:2])
        if len(matches) > 1:  # two accounts differ only by capital letters: require the exact spelling
            matches = [u for u in matches if getattr(u, User.USERNAME_FIELD) == username]
        if not matches:
            User().set_password(password)  # keep timing similar whether or not the user exists
            return None
        user = matches[0]
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
