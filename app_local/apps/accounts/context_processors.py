"""Inject role flags into the template context so base.html can switch UI."""

from django.conf import settings

from .rbac import ROLE_AUDITOR, ROLE_CHOICES, ROLE_COORDINADOR, ROLE_ONG, ROLE_OPERADOR


def role_flags(request):
    u = getattr(request, "user", None)
    ctx = {
        "is_operador": False,
        "is_coordinador": False,
        "is_representante_ong": False,
        "is_auditor": False,
        "current_role": None,
        "debug": settings.DEBUG,
        "available_users": _build_available_users() if settings.DEBUG else [],
    }
    if not u or not u.is_authenticated:
        return ctx
    ctx.update(
        {
            "is_operador": u.role == ROLE_OPERADOR,
            "is_coordinador": u.role == ROLE_COORDINADOR,
            "is_representante_ong": u.role == ROLE_ONG,
            "is_auditor": u.role == ROLE_AUDITOR,
            "current_role": u.role,
        }
    )
    return ctx


def _build_available_users():
    """List of (role_label, [User, ...]) for the switcher dropdown. DEBUG only."""
    from .models import User

    grouped = {}
    for row in User.objects.order_by("username"):
        grouped.setdefault(row.get_role_display(), []).append(row)
    return [(label, grouped.get(label, [])) for _, label in ROLE_CHOICES]
