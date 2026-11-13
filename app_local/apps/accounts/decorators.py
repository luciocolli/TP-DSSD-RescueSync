"""View decorators (RBAC and HTMX-only partials) and DRF permissions for RBAC."""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404

from .rbac import ALL_ROLES, user_has_role


def htmx_only(view_func):
    """HTMX partials are fragments, not pages: direct (non-HTMX) requests get a 404."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if request.headers.get("HX-Request") != "true":
            raise Http404
        return view_func(request, *args, **kwargs)

    return _wrapped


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

            def has_object_permission(inner, request, view, obj) -> bool:
                # Object scoping is done by each view's get_queryset.
                return True

        return _Perm()
