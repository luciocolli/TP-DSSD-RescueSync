"""Forms for login + onboarding. Kept minimal; registration is admin-driven for now."""

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


class StyledMixin:
    """Adds the shared CSS classes (defined in base.html) to every widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            checkbox = isinstance(widget, forms.CheckboxInput | forms.CheckboxSelectMultiple)
            css = "form-checkbox" if checkbox else "form-input"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


class LoginForm(StyledMixin, AuthenticationForm):
    pass


class SignupForm(StyledMixin, UserCreationForm):
    class Meta:
        model = User
        fields = ("username", "email", "role", "municipality", "ong", "password1", "password2")
