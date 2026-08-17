"""
Forms for the storefront.
"""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

User = get_user_model()


class EmailSignupForm(UserCreationForm):
    """
    Sign up with an email address instead of inventing a username.

    Django's User model needs a unique username, so the email is stored in
    both fields. The customer never sees or types a username, and picks a
    display nickname later on their profile rather than being asked for one
    at the door.
    """

    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={
            "autocomplete": "email",
            "placeholder": "you@example.com",
            "autofocus": True,
        }),
    )

    class Meta:
        model = User
        fields = ("email",)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        # Check both columns: an older account may hold the address as its
        # username, and the backend lets people log in with either.
        if User.objects.filter(email__iexact=email).exists() \
                or User.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError(
                "An account already exists for that email address."
            )
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        email = self.cleaned_data["email"]
        user.email = email
        user.username = email          # keeps Django's unique-username rule happy
        if commit:
            user.save()
        return user
