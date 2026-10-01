"""Auth views: login, logout, post-login redirect to role-aware dashboard."""

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.views import LoginView, LogoutView
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from .forms import LoginForm, SignupForm
from .models import User
from .rbac import ROLE_AUDITOR, ROLE_COORDINADOR, ROLE_ONG, ROLE_OPERADOR


class RescueSyncLoginView(LoginView):
    template_name = "registration/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class RescueSyncLogoutView(LogoutView):
    next_page = reverse_lazy("accounts:login")


def post_login_redirect(request):
    """Pick the landing page based on the user's role."""
    role = getattr(request.user, "role", None)
    routes = {
        ROLE_COORDINADOR: "emergencies:list",
        ROLE_OPERADOR: "emergencies:list",
        ROLE_ONG: "offers:list",   
        ROLE_AUDITOR: "dashboard:home",
    }
    target_route = routes.get(role, "dashboard:home")
    return redirect(target_route)
    


def switch_user(request, user_id: int):
    """DEBUG-only: impersonate a user without a password. Hard-gated by DEBUG."""

    # ANULADO PARA LA ENTREGA: Bloqueo forzado para usar solo Bonita
    raise Http404("Función deshabilitada. Inicie sesión manualmente.")

    if not settings.DEBUG:
        raise Http404
    if request.method != "POST":
        return redirect("dashboard:home")
    target = get_object_or_404(User, pk=user_id)
    login(request, target, backend="django.contrib.auth.backends.ModelBackend")
    return post_login_redirect(request)


def signup(request):
    """Minimal self-service signup. In production restrict via admin."""
    if request.method == "POST":
        form = SignupForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("accounts:post_login_redirect")
    else:
        form = SignupForm()
    return render(request, "registration/signup.html", {"form": form})
