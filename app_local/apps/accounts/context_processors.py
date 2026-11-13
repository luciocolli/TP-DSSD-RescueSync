"""Inject role flags into the template context so base.html can switch UI."""

from .rbac import ROLE_AUDITOR, ROLE_COORDINADOR, ROLE_ONG, ROLE_OPERADOR


def role_flags(request):
    u = getattr(request, "user", None)
    ctx = {
        "is_operador": False,
        "is_coordinador": False,
        "is_representante_ong": False,
        "is_auditor": False,
        "current_role": None,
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
    if u.role == ROLE_ONG and u.ong_id:
        ctx["unread_notifications"] = u.ong.notifications.filter(read_at__isnull=True).count()
    return ctx
