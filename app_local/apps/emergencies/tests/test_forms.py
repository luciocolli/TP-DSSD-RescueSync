"""EmergencyForm and LotForm behavior not covered by the geo tests."""

import pytest

from apps.emergencies.forms import EmergencyForm, LotForm
from apps.emergencies.models import Lot

pytestmark = pytest.mark.django_db


def _payload(province, locality, **extra):
    data = {
        "disaster_type": "inundacion",
        "severity": "high",
        "province": province.pk if province else "",
        "locality": locality.pk,
        "description": "",
        "convocatoria_window_minutes": 60,
    }
    data.update(extra)
    return data


def test_emergency_form_requires_province(province, locality):
    form = EmergencyForm(_payload(None, locality))
    assert not form.is_valid()
    assert "province" in form.errors


def test_emergency_form_valid_payload_saves_without_operator(province, locality):
    form = EmergencyForm(_payload(province, locality))
    assert form.is_valid(), form.errors
    emergency = form.save(commit=False)
    assert emergency.locality == locality
    assert emergency.pk is None


def test_emergency_form_rejects_negative_window(province, locality):
    form = EmergencyForm(_payload(province, locality, convocatoria_window_minutes=-5))
    assert not form.is_valid()
    assert "convocatoria_window_minutes" in form.errors


def test_emergency_form_unbound_has_no_locality_choices():
    assert not EmergencyForm().fields["locality"].queryset.exists()


def test_lot_form_save_assigns_emergency(emergency):
    form = LotForm(
        {"resource_type": "agua", "quantity_required": 10, "notes": ""}, emergency=emergency
    )
    assert form.is_valid(), form.errors
    lot = form.save()
    assert lot.pk is not None
    assert lot.emergency == emergency


def test_lot_form_save_commit_false_does_not_persist(emergency):
    form = LotForm({"resource_type": "agua", "quantity_required": 10}, emergency=emergency)
    assert form.is_valid()
    lot = form.save(commit=False)
    assert lot.emergency == emergency
    assert not Lot.objects.exists()


@pytest.mark.parametrize(
    "data",
    [
        {"resource_type": "bogus", "quantity_required": 10},
        {"resource_type": "agua", "quantity_required": -1},
        {"resource_type": "agua", "quantity_required": "abc"},
        {"resource_type": "agua"},
    ],
)
def test_lot_form_rejects_invalid_data(emergency, data):
    assert not LotForm(data, emergency=emergency).is_valid()
