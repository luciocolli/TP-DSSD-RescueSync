"""Offer creation: owner ONG comes from the user; partners are invited, never the owner."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.rbac import ROLE_ONG
from apps.emergencies.models import EmergencyStatus, Lot
from apps.offers.forms import OfferForm
from apps.offers.models import Offer, OfferVersion
from apps.organizations.models import ONG


@pytest.fixture
def ongs(db):
    return {name: ONG.objects.create(name=name) for name in ("Alfa", "Beta", "Gamma")}


@pytest.fixture
def rep_alfa(ongs):
    return User.objects.create_user(
        username="rep_alfa", password="x", role=ROLE_ONG, ong=ongs["Alfa"]
    )


@pytest.fixture
def rep_beta(ongs):
    return User.objects.create_user(
        username="rep_beta", password="x", role=ROLE_ONG, ong=ongs["Beta"]
    )


def _post_data(lot, **extra):
    return {
        "emergency": lot.emergency_id,
        "lot": lot.pk,
        "quantity_committed": 10,
        "notes": "",
        **extra,
    }


def test_form_fields_and_partner_choices_exclude_own_and_inactive(rep_alfa, ongs):
    ongs["Gamma"].is_active = False
    ongs["Gamma"].save()
    fields = OfferForm(user=rep_alfa).fields
    assert "ong" not in fields
    assert set(fields) == {"emergency", "lot", "quantity_committed", "notes", "partners"}
    assert list(fields["partners"].queryset) == [ongs["Beta"]]


@pytest.mark.django_db
def test_form_emergency_and_lot_choices(rep_alfa, lot, make_emergency):
    sibling = Lot.objects.create(
        emergency=lot.emergency, resource_type="mantas", quantity_required=5
    )
    other_published = make_emergency(EmergencyStatus.LOTS_PUBLISHED)
    Lot.objects.create(emergency=other_published, resource_type="agua", quantity_required=1)
    for status in (EmergencyStatus.REGISTERED, EmergencyStatus.AWAITING_VALIDATION):
        make_emergency(status)

    unbound = OfferForm(user=rep_alfa)
    assert set(unbound.fields["emergency"].queryset) == {lot.emergency, other_published}
    assert not unbound.fields["lot"].queryset.exists()

    bound = OfferForm(_post_data(lot), user=rep_alfa)
    assert set(bound.fields["lot"].queryset) == {lot, sibling}


@pytest.mark.django_db
def test_create_takes_ong_from_user(client, rep_alfa, ongs, lot):
    client.force_login(rep_alfa)
    # A forged "ong" in POST must be ignored.
    response = client.post(reverse("offers:create"), _post_data(lot, ong=ongs["Beta"].pk))
    assert response.status_code == 302
    offer = Offer.objects.get()
    assert offer.ong == ongs["Alfa"]
    assert offer.submitted_by == rep_alfa
    version = OfferVersion.objects.get(offer=offer)
    assert "partner_ong_ids" not in version.snapshot


@pytest.mark.django_db
def test_representative_without_ong_is_blocked(client, lot):
    user = User.objects.create_user(username="orphan", password="x", role=ROLE_ONG)
    client.force_login(user)
    assert client.get(reverse("offers:create")).status_code == 302
    response = client.post(reverse("offers:create"), _post_data(lot))
    assert response.status_code == 302
    assert not Offer.objects.exists()


@pytest.mark.django_db
def test_list_shows_only_own_offers(client, rep_alfa, rep_beta, ongs, lot):
    own = Offer.objects.create(
        lot=lot, ong=ongs["Alfa"], quantity_committed=1, submitted_by=rep_alfa
    )
    Offer.objects.create(lot=lot, ong=ongs["Beta"], quantity_committed=3, submitted_by=rep_beta)
    client.force_login(rep_alfa)
    offers = list(client.get(reverse("offers:list")).context["offers"])
    assert offers == [own]


@pytest.mark.django_db
def test_user_clean_requires_ong_for_representative():
    user = User(username="x", role=ROLE_ONG)
    with pytest.raises(ValidationError) as exc:
        user.clean()
    assert "ong" in exc.value.message_dict


# ---- edit / detail / ownership ----


@pytest.fixture
def offer_alfa(rep_alfa, ongs, lot):
    return Offer.objects.create(
        lot=lot,
        ong=ongs["Alfa"],
        quantity_committed=5,
        status="submitted",
        submitted_by=rep_alfa,
    )


@pytest.mark.django_db
def test_edit_by_other_ong_rep_is_404(client, rep_beta, offer_alfa, lot):
    client.force_login(rep_beta)
    response = client.post(reverse("offers:edit", args=[offer_alfa.pk]), _post_data(lot))
    assert response.status_code == 404


@pytest.mark.django_db
def test_edit_ignores_forged_ong_and_keeps_lot(client, rep_alfa, ongs, offer_alfa, lot):
    other_lot = Lot.objects.create(
        emergency=lot.emergency, resource_type="mantas", quantity_required=50
    )
    client.force_login(rep_alfa)
    data = {
        "lot": other_lot.pk,
        "ong": ongs["Beta"].pk,
        "quantity_committed": 99,
        "notes": "x",
    }
    response = client.post(reverse("offers:edit", args=[offer_alfa.pk]), data)
    assert response.status_code == 302
    offer_alfa.refresh_from_db()
    assert offer_alfa.ong == ongs["Alfa"]
    assert offer_alfa.lot == lot
    assert offer_alfa.quantity_committed == 99
    assert offer_alfa.version == 2


@pytest.mark.django_db
def test_owner_can_open_edit_form(client, rep_alfa, offer_alfa):
    client.force_login(rep_alfa)
    response = client.get(reverse("offers:edit", args=[offer_alfa.pk]))
    assert response.status_code == 200
    fields = response.context["form"].fields
    assert fields["lot"].disabled
    assert fields["emergency"].disabled
    assert fields["emergency"].initial == offer_alfa.lot.emergency_id


@pytest.mark.django_db
def test_create_rejected_when_window_closed(client, rep_alfa, lot):
    lot.emergency.status = EmergencyStatus.AWAITING_VALIDATION
    lot.emergency.save()
    client.force_login(rep_alfa)
    response = client.post(reverse("offers:create"), _post_data(lot))
    assert response.status_code == 200
    assert "emergency" in response.context["form"].errors
    assert not Offer.objects.exists()


@pytest.mark.django_db
def test_create_rejects_lot_from_another_emergency(client, rep_alfa, lot, make_emergency):
    foreign_lot = Lot.objects.create(
        emergency=make_emergency(EmergencyStatus.LOTS_PUBLISHED),
        resource_type="mantas",
        quantity_required=5,
    )
    client.force_login(rep_alfa)
    data = {**_post_data(lot), "lot": foreign_lot.pk}
    response = client.post(reverse("offers:create"), data)
    assert response.status_code == 200
    assert "lot" in response.context["form"].errors
    assert not Offer.objects.exists()


@pytest.mark.django_db
def test_detail_404_for_other_ong_rep(client, rep_beta, ongs, lot, offer_alfa):
    # Even with its own offer on the same emergency, another ONG cannot open this offer.
    Offer.objects.create(
        lot=lot, ong=ongs["Beta"], quantity_committed=2, status="submitted", submitted_by=rep_beta
    )
    client.force_login(rep_beta)
    assert client.get(reverse("offers:detail", args=[offer_alfa.pk])).status_code == 404


@pytest.mark.django_db
def test_detail_allowed_for_owner(client, rep_alfa, offer_alfa):
    client.force_login(rep_alfa)
    assert client.get(reverse("offers:detail", args=[offer_alfa.pk])).status_code == 200


@pytest.mark.django_db
def test_only_one_representative_per_ong(ongs, rep_alfa):
    duplicate = User(username="dup", role=ROLE_ONG, ong=ongs["Alfa"])
    with pytest.raises(ValidationError) as exc:
        duplicate.full_clean(exclude=["password"])
    assert "ong" in exc.value.message_dict
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(username="dup2", password="x", role=ROLE_ONG, ong=ongs["Alfa"])


# ---- list visibility and submitted_at ----


@pytest.mark.django_db
@pytest.mark.parametrize("role_fixture", ["coordinador", "auditor"])
def test_list_shows_all_offers_to_coordinador_and_auditor(
    request, client_as, role_fixture, rep_alfa, rep_beta, ongs, lot
):
    first = Offer.objects.create(
        lot=lot, ong=ongs["Alfa"], quantity_committed=1, submitted_by=rep_alfa
    )
    second = Offer.objects.create(
        lot=lot, ong=ongs["Beta"], quantity_committed=2, submitted_by=rep_beta
    )
    user = request.getfixturevalue(role_fixture)
    offers = client_as(user).get(reverse("offers:list")).context["offers"]
    assert set(offers) == {first, second}


@pytest.mark.django_db
def test_list_is_empty_for_representative_without_ong(client_as, make_user, offer):
    orphan = make_user(ROLE_ONG, username="orphan2")
    offers = client_as(orphan).get(reverse("offers:list")).context["offers"]
    assert list(offers) == []


@pytest.mark.django_db
def test_list_forbidden_for_operador(client_as, operador):
    assert client_as(operador).get(reverse("offers:list")).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("role_fixture", ["coordinador", "auditor"])
def test_detail_open_to_coordinador_and_auditor(request, client_as, role_fixture, offer):
    user = request.getfixturevalue(role_fixture)
    assert client_as(user).get(reverse("offers:detail", args=[offer.pk])).status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize("role_fixture", ["coordinador", "auditor"])
def test_create_and_edit_forbidden_for_non_representatives(request, client_as, role_fixture, offer):
    client = client_as(request.getfixturevalue(role_fixture))
    assert client.get(reverse("offers:create")).status_code == 403
    assert client.get(reverse("offers:edit", args=[offer.pk])).status_code == 403


@pytest.mark.django_db
@pytest.mark.xfail(
    strict=True,
    reason="BUG: offer_create sets status=SUBMITTED but never sets submitted_at",
)
def test_create_sets_submitted_at(client, rep_alfa, lot):
    client.force_login(rep_alfa)
    client.post(reverse("offers:create"), _post_data(lot))
    assert Offer.objects.get().submitted_at is not None
