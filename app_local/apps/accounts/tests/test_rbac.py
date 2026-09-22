"""RBAC smoke tests."""

import pytest

from apps.accounts.decorators import role_required
from apps.accounts.rbac import (
    ALL_ROLES,
    ROLE_AUDITOR,
    ROLE_COORDINADOR,
    ROLE_ONG,
    ROLE_OPERADOR,
    ensure_rbac_groups,
)


@pytest.mark.django_db
def test_groups_created_on_demand():
    ensure_rbac_groups()
    from django.contrib.auth.models import Group

    names = set(Group.objects.values_list("name", flat=True))
    assert ALL_ROLES.issubset(names)


def test_role_required_rejects_unknown_role():
    import pytest as _pytest

    with _pytest.raises(ValueError):
        role_required("nope")


def test_role_constants_present():
    assert ROLE_OPERADOR and ROLE_COORDINADOR and ROLE_ONG and ROLE_AUDITOR
