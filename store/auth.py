"""
Authentication helpers.

Customers sign up with an email address rather than inventing a username,
which is what people expect from a shop. Django's User model still requires a
unique username, so registration stores the email in both fields.

That leaves a gap: accounts created before this change, and the seeded demo
accounts, have a username that is not an email. EmailOrUsernameBackend closes
it by accepting either, so nothing that already worked stops working.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

User = get_user_model()


class EmailOrUsernameBackend(ModelBackend):
    """Authenticate against either the email address or the username."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if username is None or password is None:
            return None

        typed = username.strip()

        # Email first, since that is what the login form asks for. iexact
        # because email addresses are not case sensitive in practice.
        user = User.objects.filter(email__iexact=typed).first()
        if user is None:
            user = User.objects.filter(username__iexact=typed).first()

        if user is None:
            # Run the hasher anyway. Returning early on an unknown address
            # makes the response measurably faster, which tells an attacker
            # the address does not exist.
            User().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
