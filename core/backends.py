from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class UsernameOrEmailBackend(ModelBackend):
    """Sign in with either the username or the email address (any letter case).

    A username match always wins. An email only counts when exactly one
    account uses it, so two accounts can never be confused."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if not username or password is None:
            return None
        ident = username.strip()

        candidates = list(User.objects.filter(username__iexact=ident)[:2])
        if not candidates:
            by_email = list(User.objects.filter(email__iexact=ident)[:2])
            if len(by_email) == 1:
                candidates = by_email

        for user in candidates:
            if user.check_password(password) and self.user_can_authenticate(user):
                return user
        if not candidates:
            User().set_password(password)   # same timing whether or not the account exists
        return None
