"""User and Municipality model behavior."""

import pytest
from django.core.exceptions import ValidationError

from apps.accounts.models import Municipality, User
from apps.accounts.rbac import ROLE_AUDITOR, ROLE_COORDINADOR, ROLE_ONG, ROLE_OPERADOR

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "role,flag",
    [
        (ROLE_OPERADOR, "is_operador"),
        (ROLE_COORDINADOR, "is_coordinador"),
        (ROLE_ONG, "is_representante_ong"),
        (ROLE_AUDITOR, "is_auditor"),
    ],
)
def test_role_flags_are_exclusive(role, flag):
    user = User(username="u", role=role)
    flags = {"is_operador", "is_coordinador", "is_representante_ong", "is_auditor"}
    assert getattr(user, flag) is True
    assert all(getattr(user, other) is False for other in flags - {flag})


def test_user_str_uses_full_name_and_role_label():
    user = User(username="jdoe", first_name="Jane", last_name="Doe", role=ROLE_AUDITOR)
    assert str(user) == "Jane Doe [Auditor / Directivo]"


def test_user_str_falls_back_to_username():
    assert str(User(username="jdoe", role=ROLE_OPERADOR)) == "jdoe [Operador Municipal]"


def test_organization_name_is_municipality_for_operator(muni):
    assert User(username="x", role=ROLE_OPERADOR, municipality=muni).organization_name == muni.name


def test_organization_name_is_ong_for_representative(ong):
    assert User(username="x", role=ROLE_ONG, ong=ong).organization_name == ong.name


@pytest.mark.parametrize("role", [ROLE_OPERADOR, ROLE_COORDINADOR, ROLE_AUDITOR])
def test_organization_name_is_blank_when_not_applicable(role, ong):
    assert User(username="x", role=role, ong=ong).organization_name == ""


def test_municipality_str_with_and_without_province():
    assert str(Municipality(name="La Plata", province="Buenos Aires")) == "La Plata (Buenos Aires)"
    assert str(Municipality(name="La Plata")) == "La Plata"


def test_clean_requires_ong_for_representative():
    with pytest.raises(ValidationError) as exc:
        User(username="x", role=ROLE_ONG).clean()
    assert "ong" in exc.value.message_dict


def test_clean_accepts_representative_with_ong(ong):
    User(username="x", role=ROLE_ONG, ong=ong).clean()


@pytest.mark.parametrize("role", [ROLE_OPERADOR, ROLE_COORDINADOR, ROLE_AUDITOR])
def test_clean_does_not_require_ong_for_other_roles(role):
    User(username="x", role=role).clean()
