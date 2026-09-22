"""View decorators and DRF permissions for RBAC."""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .rbac import ALL_ROLES, user_has_role


def role_required(*roles: str):
    """Reject users whose `role` is not in `roles`. Login required."""
    if not roles:
        raise ValueError("role_required needs at least one role")
    invalid = [r for r in roles if r not in ALL_ROLES]
    if invalid:
        raise ValueError(f"Unknown RBAC role(s): {invalid}")

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped(request, *args, **kwargs):
            if not any(user_has_role(request.user, r) for r in roles):
                raise PermissionDenied("Tu rol no tiene acceso a esta vista.")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


class IsInRole:
    """DRF permission factory: IsInRole('centro_coordinador', 'auditor')"""

    def __init__(self, *roles: str):
        invalid = [r for r in roles if r not in ALL_ROLES]
        if invalid:
            raise ValueError(f"Unknown RBAC role(s): {invalid}")
        self.roles = set(roles)

    def __call__(self):
        role = self

        class _Perm:
            def has_permission(inner, request, view) -> bool:
                u = request.user
                return bool(u and u.is_authenticated and u.role in role.roles)

        return _Perm()
