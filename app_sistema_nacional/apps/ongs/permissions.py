from rest_framework.permissions import BasePermission

SYSTEM_GROUP = "system"


def is_system(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    return user.is_superuser or user.groups.filter(name=SYSTEM_GROUP).exists()


class IsSystem(BasePermission):
    """System clients (e.g. Bonita) belong to the `system` group. Superusers pass."""

    def has_permission(self, request, view):
        return is_system(request.user)
