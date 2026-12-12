"""Authentication forms for SHOPY."""

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User

INPUT_CLASS = "form-input"


class RegisterForm(UserCreationForm):
    """Collect the minimum information needed to create an account."""

    email = forms.EmailField(
        required=True,
        label="Email address",
        help_text="Used to identify your account. It is never shown publicly.",
        widget=forms.EmailInput(
            attrs={
                "class": INPUT_CLASS,
                "autocomplete": "email",
                "placeholder": "you@example.com",
            }
        ),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {
                "class": INPUT_CLASS,
                "autocomplete": "username",
                "placeholder": "Choose a username",
                "autofocus": True,
            }
        )
        self.fields["password1"].widget.attrs.update(
            {
                "class": INPUT_CLASS,
                "autocomplete": "new-password",
                "placeholder": "Create a password",
            }
        )
        self.fields["password2"].widget.attrs.update(
            {
                "class": INPUT_CLASS,
                "autocomplete": "new-password",
                "placeholder": "Repeat your password",
            }
        )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class ShopyAuthenticationForm(AuthenticationForm):
    """Apply SHOPY styling to Django's secure login form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {
                "class": INPUT_CLASS,
                "autocomplete": "username",
                "placeholder": "Your username",
                "autofocus": True,
            }
        )
        self.fields["password"].widget.attrs.update(
            {
                "class": INPUT_CLASS,
                "autocomplete": "current-password",
                "placeholder": "Your password",
            }
        )
