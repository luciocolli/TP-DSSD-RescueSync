"""Sync request.user.role to its Django Group on every request."""

from .rbac import ROLE_CHOICES, ensure_rbac_groups


class RoleContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = getattr(request, "user", None)
        if u and u.is_authenticated and getattr(u, "role", None):
            # Lazily ensure groups exist (safe at request time too)
            ensure_rbac_groups()
            target = u.role
            current = set(u.groups.values_list("name", flat=True))
            # Sync: user should belong to exactly one role group
            for role_code, _ in ROLE_CHOICES:
                group_name = role_code
                if group_name == target and group_name not in current:
                    from django.contrib.auth.models import Group

                    g = Group.objects.get(name=group_name)
                    u.groups.add(g)
                elif group_name != target and group_name in current:
                    from django.contrib.auth.models import Group

                    g = Group.objects.get(name=group_name)
                    u.groups.remove(g)
        return self.get_response(request)
