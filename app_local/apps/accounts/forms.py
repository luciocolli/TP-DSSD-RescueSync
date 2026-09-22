"""Forms for login + onboarding. Kept minimal; registration is admin-driven for now."""

from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


class StyledMixin:
    def _style_widgets(self):
        for _name, field in self.fields.items():
            css = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = (css + " w-full rounded border px-3 py-2").strip()


class LoginForm(StyledMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()


class SignupForm(StyledMixin, UserCreationForm):
    class Meta:
        model = User
        fields = ("username", "email", "role", "municipality", "ong", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_widgets()
