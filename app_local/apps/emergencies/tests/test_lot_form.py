"""LotForm no longer exposes the removed is_support flag."""

import pytest

from apps.emergencies.forms import LotForm
from apps.emergencies.models import Lot


def test_lot_form_has_no_is_support_field():
    assert "is_support" not in LotForm().fields


def test_lot_model_has_no_is_support_field():
    assert "is_support" not in {f.name for f in Lot._meta.get_fields()}


@pytest.mark.django_db
def test_lot_form_ignores_is_support_in_payload():
    form = LotForm(
        {"resource_type": "agua", "quantity_required": 10, "notes": "", "is_support": True}
    )
    assert form.is_valid()
    assert "is_support" not in form.cleaned_data
