"""RBAC helpers (groups, user_has_role, role_required, DRF IsInRole) and htmx_only."""

import pytest
from django.contrib.auth.models import AnonymousUser, Group
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.test import RequestFactory
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from apps.accounts.decorators import IsInRole, htmx_only, role_required
from apps.accounts.rbac import (
    ALL_ROLES,
    ROLE_AUDITOR,
    ROLE_COORDINADOR,
    ROLE_ONG,
    ROLE_OPERADOR,
    ensure_rbac_groups,
    user_has_role,
)


@pytest.mark.django_db
def test_groups_created_on_demand():
    ensure_rbac_groups()

    names = set(Group.objects.values_list("name", flat=True))
    assert ALL_ROLES.issubset(names)


@pytest.mark.django_db
def test_ensure_rbac_groups_is_idempotent():
    Group.objects.filter(name__in=ALL_ROLES).delete()
    assert len(ensure_rbac_groups()) == 4
    assert ensure_rbac_groups() == []
    assert Group.objects.filter(name__in=ALL_ROLES).count() == 4


def test_role_required_rejects_unknown_role():
    with pytest.raises(ValueError):
        role_required("nope")


def test_role_required_needs_at_least_one_role():
    with pytest.raises(ValueError):
        role_required()


def test_role_constants_present():
    assert ROLE_OPERADOR and ROLE_COORDINADOR and ROLE_ONG and ROLE_AUDITOR


# ---- user_has_role ----


@pytest.mark.django_db
def test_user_has_role_matches_own_role(coordinador):
    assert user_has_role(coordinador, ROLE_COORDINADOR) is True


@pytest.mark.django_db
def test_user_has_role_rejects_other_role(coordinador):
    assert user_has_role(coordinador, ROLE_AUDITOR) is False


@pytest.mark.django_db
def test_user_has_role_superuser_passes_any_role(superuser):
    assert all(user_has_role(superuser, role) for role in ALL_ROLES)


def test_user_has_role_anonymous_and_none():
    assert user_has_role(AnonymousUser(), ROLE_AUDITOR) is False
    assert user_has_role(None, ROLE_AUDITOR) is False


# ---- role_required ----


@role_required(ROLE_COORDINADOR)
def _coordinator_only(request):
    return HttpResponse("ok")


def _request(user):
    request = RequestFactory().get("/protected/")
    request.user = user
    return request


@pytest.mark.django_db
def test_role_required_allows_matching_role(coordinador):
    assert _coordinator_only(_request(coordinador)).status_code == 200


@pytest.mark.django_db
def test_role_required_allows_superuser(superuser):
    assert _coordinator_only(_request(superuser)).status_code == 200


@pytest.mark.django_db
def test_role_required_denies_wrong_role(auditor):
    with pytest.raises(PermissionDenied):
        _coordinator_only(_request(auditor))


def test_role_required_redirects_anonymous_to_login():
    response = _coordinator_only(_request(AnonymousUser()))
    assert response.status_code == 302
    assert response.url.startswith("/accounts/login/")


@pytest.mark.django_db
def test_role_required_over_http_allowed_is_200(client_as, auditor):
    assert client_as(auditor).get("/bonita/cases/").status_code == 200


@pytest.mark.django_db
def test_role_required_over_http_denied_is_403(client_as, operador):
    assert client_as(operador).get("/bonita/cases/").status_code == 403


# ---- htmx_only ----


@htmx_only
def _partial(request):
    return HttpResponse("fragment")


def test_htmx_only_raises_404_without_header():
    with pytest.raises(Http404):
        _partial(RequestFactory().get("/partial/"))


def test_htmx_only_raises_404_when_header_is_not_true():
    with pytest.raises(Http404):
        _partial(RequestFactory().get("/partial/", HTTP_HX_REQUEST="false"))


def test_htmx_only_passes_through_htmx_requests():
    response = _partial(RequestFactory().get("/partial/", HTTP_HX_REQUEST="true"))
    assert response.status_code == 200
    assert response.content == b"fragment"


# ---- IsInRole (DRF) ----


class _DummyView(APIView):
    authentication_classes = []
    permission_classes = [IsInRole(ROLE_COORDINADOR, ROLE_AUDITOR)]

    def get(self, request):
        return Response({"ok": True})


def _api_get(user=None):
    request = APIRequestFactory().get("/dummy/")
    if user is not None:
        force_authenticate(request, user=user)
    return _DummyView.as_view()(request)


@pytest.mark.django_db
@pytest.mark.parametrize("role_fixture", ["coordinador", "auditor"])
def test_is_in_role_allows_listed_roles(role_fixture, request):
    assert _api_get(request.getfixturevalue(role_fixture)).status_code == 200


@pytest.mark.django_db
def test_is_in_role_denies_other_roles(operador):
    assert _api_get(operador).status_code == 403


def test_is_in_role_denies_anonymous():
    assert _api_get().status_code in (401, 403)


def test_is_in_role_rejects_unknown_role():
    with pytest.raises(ValueError):
        IsInRole("nope")
