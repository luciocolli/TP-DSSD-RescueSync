"""RoleContextMiddleware group sync and the role_flags context processor."""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory

from apps.accounts.context_processors import role_flags
from apps.accounts.rbac import (
    ALL_ROLES,
    ROLE_AUDITOR,
    ROLE_COORDINADOR,
    ROLE_ONG,
    ROLE_OPERADOR,
)

pytestmark = pytest.mark.django_db


def _role_groups(user):
    return set(user.groups.filter(name__in=ALL_ROLES).values_list("name", flat=True))


def test_middleware_adds_user_to_exactly_their_role_group(client_as, coordinador):
    client_as(coordinador).get("/emergencies/")
    assert _role_groups(coordinador) == {ROLE_COORDINADOR}


def test_middleware_is_idempotent_across_requests(client_as, coordinador):
    client = client_as(coordinador)
    client.get("/emergencies/")
    client.get("/emergencies/")
    assert _role_groups(coordinador) == {ROLE_COORDINADOR}


def test_middleware_moves_user_after_role_change(client_as, coordinador):
    client = client_as(coordinador)
    client.get("/emergencies/")
    coordinador.role = ROLE_AUDITOR
    coordinador.save()
    client.get("/emergencies/")
    assert _role_groups(coordinador) == {ROLE_AUDITOR}


def test_middleware_removes_stale_role_groups(client_as, auditor):
    from django.contrib.auth.models import Group

    auditor.groups.add(Group.objects.get_or_create(name=ROLE_OPERADOR)[0])
    client_as(auditor).get("/emergencies/")
    assert _role_groups(auditor) == {ROLE_AUDITOR}


def test_middleware_ignores_anonymous(client):
    assert client.get("/accounts/login/").status_code == 200


# ---- role_flags ----


def _ctx(user):
    request = RequestFactory().get("/")
    request.user = user
    return role_flags(request)


def test_role_flags_for_anonymous_are_all_false():
    ctx = _ctx(AnonymousUser())
    assert ctx == {
        "is_operador": False,
        "is_coordinador": False,
        "is_representante_ong": False,
        "is_auditor": False,
        "current_role": None,
    }


@pytest.mark.parametrize(
    "role,flag",
    [
        (ROLE_OPERADOR, "is_operador"),
        (ROLE_COORDINADOR, "is_coordinador"),
        (ROLE_ONG, "is_representante_ong"),
        (ROLE_AUDITOR, "is_auditor"),
    ],
)
def test_role_flags_for_each_role(make_user, ong, role, flag):
    user = make_user(role, ong=ong if role == ROLE_ONG else None)
    ctx = _ctx(user)
    flags = {"is_operador", "is_coordinador", "is_representante_ong", "is_auditor"}
    assert ctx[flag] is True
    assert all(ctx[other] is False for other in flags - {flag})
    assert ctx["current_role"] == role


def test_role_flags_without_request_user():
    request = RequestFactory().get("/")
    assert role_flags(request)["current_role"] is None
