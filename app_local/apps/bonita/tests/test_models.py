"""ProcessInstance model."""

import pytest
from django.db import IntegrityError, transaction

from apps.bonita.models import ProcessInstance

pytestmark = pytest.mark.django_db


def test_defaults_and_str(emergency):
    instance = ProcessInstance.objects.create(emergency=emergency, bonita_case_id="42")
    assert instance.status == "started"
    assert instance.last_error == ""
    assert str(instance) == f"Emergency #{emergency.pk} -> Bonita case 42"


def test_reverse_accessor_is_bonita_instance(emergency):
    instance = ProcessInstance.objects.create(emergency=emergency)
    assert emergency.bonita_instance == instance


def test_one_instance_per_emergency(emergency):
    ProcessInstance.objects.create(emergency=emergency)
    with pytest.raises(IntegrityError), transaction.atomic():
        ProcessInstance.objects.create(emergency=emergency)


def test_deleting_emergency_cascades(emergency):
    ProcessInstance.objects.create(emergency=emergency)
    emergency.delete()
    assert not ProcessInstance.objects.exists()
