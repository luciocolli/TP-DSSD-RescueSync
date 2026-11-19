import threading

import pytest
from django.db import connection

from apps.commitments import services
from apps.commitments.models import Commitment
from apps.commitments.services import Conflict
from apps.ongs.models import ONG, Resource

pytestmark = pytest.mark.django_db


def body(emergency_id=1, offers=None, severity="high"):
    offers = offers or [offer(1, "A", 100)]
    return {
        "emergency_id": emergency_id,
        "severity": severity,
        "lots": [{"id": 1, "resource_type": "agua", "quantity_required": 100}],
        "offers": offers,
    }


def offer(offer_id, tax_id, quantity, partners=(), lot_id=1):
    return {
        "id": offer_id,
        "lot_id": lot_id,
        "resource_type": "agua",
        "ong_tax_id": tax_id,
        "partner_tax_ids": list(partners),
        "quantity_committed": quantity,
    }


def commit_url(emergency_id=1):
    return f"/api/emergencies/{emergency_id}/commitments/"


def release_url(emergency_id=1):
    return f"/api/emergencies/{emergency_id}/release/"


def committed(tax_id):
    return Resource.objects.get(ong__tax_id=tax_id, resource_type="agua").committed_quantity


@pytest.fixture
def ongs(make_ong):
    a = make_ong("A", certs={"agua": "advanced"}, stock={"agua": 100})
    b = make_ong("B", certs={"agua": "advanced"}, stock={"agua": 100})
    return a, b


# ---- commit ----


def test_commit_creates_commitments(system_client, ongs):
    response = system_client.post(commit_url(), body(), format="json")
    assert response.status_code == 201
    assert response.json()["created"] == 1
    assert committed("A") == 100
    assert Commitment.objects.get().quantity == 100


def test_commit_allocates_owner_first_then_partners_by_tax_id(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 30})
    make_ong("C", certs={"agua": "advanced"}, stock={"agua": 100})
    make_ong("B", certs={"agua": "advanced"}, stock={"agua": 100})
    request = body(offers=[offer(1, "A", 100, partners=["C", "B"])])
    assert system_client.post(commit_url(), request, format="json").status_code == 201
    assert (committed("A"), committed("B"), committed("C")) == (30, 70, 0)
    assert Commitment.objects.count() == 2


def test_shortfall_returns_409_and_commits_nothing(system_client, ongs):
    # Offer 1 fits, offer 2 does not: the whole request must roll back.
    offers = [offer(1, "A", 60), offer(2, "A", 60)]
    response = system_client.post(commit_url(), body(offers=offers), format="json")
    assert response.status_code == 409
    shortfalls = response.json()["shortfalls"]
    assert shortfalls == [{"offer_id": 2, "resource_type": "agua", "requested": 60, "missing": 20}]
    assert committed("A") == 0
    assert Commitment.objects.count() == 0


def test_commit_is_idempotent(system_client, ongs):
    system_client.post(commit_url(), body(), format="json")
    response = system_client.post(commit_url(), body(), format="json")
    assert response.status_code == 200
    assert response.json()["created"] == 0
    assert response.json()["skipped_active_offer_ids"] == [1]
    assert committed("A") == 100
    assert Commitment.objects.count() == 1


def test_commit_rejects_not_enabled_offer(system_client, ongs, make_ong):
    make_ong("X", certs={"mantas": "basic"}, stock={"agua": 100})
    offers = [offer(1, "A", 10), offer(2, "X", 10)]
    response = system_client.post(commit_url(), body(offers=offers), format="json")
    assert response.status_code == 400
    assert response.json()["not_enabled_offers"] == [2]
    assert Commitment.objects.count() == 0


def test_commit_rejects_empty_offers(system_client, ongs):
    request = body()
    request["offers"] = []
    assert system_client.post(commit_url(), request, format="json").status_code == 400


def test_commit_rejects_mismatched_emergency(system_client, ongs):
    assert system_client.post(commit_url(2), body(emergency_id=1), format="json").status_code == 400


def test_commit_requires_system_user(api_as, ong_user, ongs):
    assert api_as(ong_user).post(commit_url(), body(), format="json").status_code == 403


# ---- release ----


def test_release_whole_project(system_client, ongs):
    request = body(offers=[offer(1, "A", 50), offer(2, "B", 40)])
    system_client.post(commit_url(), request, format="json")
    response = system_client.post(release_url(), {}, format="json")
    assert response.json() == {"emergency_id": 1, "released": 2, "quantity_released": 90}
    assert (committed("A"), committed("B")) == (0, 0)
    assert not Commitment.objects.filter(status=Commitment.ACTIVE).exists()


def test_release_one_ong(system_client, ongs):
    request = body(offers=[offer(1, "A", 50), offer(2, "B", 40)])
    system_client.post(commit_url(), request, format="json")
    response = system_client.post(release_url(), {"ong_tax_id": "A"}, format="json")
    assert response.json()["released"] == 1
    assert (committed("A"), committed("B")) == (0, 40)


def test_release_is_idempotent(system_client, ongs):
    system_client.post(commit_url(), body(), format="json")
    assert system_client.post(release_url(), {}, format="json").json()["released"] == 1
    assert system_client.post(release_url(), {}, format="json").json()["released"] == 0
    assert committed("A") == 0


def test_release_without_body(system_client, ongs):
    assert system_client.post(release_url(), format="json").status_code == 200


def test_release_as_bonita_sends_it(system_client, ongs):
    """The `liberarRecursos` connector posts the literal string "{}" as application/json."""
    system_client.post(
        commit_url(), body(offers=[offer(1, "A", 50), offer(2, "B", 40)]), format="json"
    )
    response = system_client.post(release_url(), "{}", content_type="application/json")
    assert response.json()["released"] == 2
    assert (committed("A"), committed("B")) == (0, 0)


def test_release_only_touches_its_emergency(system_client, ongs):
    system_client.post(commit_url(), body(offers=[offer(1, "A", 50)]), format="json")
    system_client.post(
        commit_url(2), body(emergency_id=2, offers=[offer(2, "A", 30)]), format="json"
    )
    assert system_client.post(release_url(), {}, format="json").json()["released"] == 1
    assert committed("A") == 30


# ---- concurrency ----


@pytest.mark.django_db(transaction=True)
def test_concurrent_commits_never_oversell(make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 10})
    barrier = threading.Barrier(2)
    results = []

    def worker(emergency_id):
        try:
            barrier.wait()
            services.commit(
                emergency_id,
                {
                    "emergency_id": emergency_id,
                    "severity": "high",
                    "lots": [],
                    "offers": [offer(emergency_id, "A", 7)],
                },
            )
            results.append("ok")
        except Conflict:
            results.append("conflict")
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == ["conflict", "ok"]
    assert committed("A") == 7
    assert Commitment.objects.count() == 1


def test_recommit_after_release_is_409(system_client, ongs):
    system_client.post(commit_url(), body(), format="json")
    system_client.post(release_url(), {}, format="json")
    response = system_client.post(commit_url(), body(), format="json")
    assert response.status_code == 409
    assert response.json() == {"released_offers": [1]}
    assert committed("A") == 0


def test_retry_after_ong_disabled_is_idempotent(system_client, ongs):
    system_client.post(commit_url(), body(), format="json")
    ONG.objects.filter(tax_id="A").update(is_enabled=False)
    response = system_client.post(commit_url(), body(), format="json")
    assert response.status_code == 200
    assert response.json()["skipped_active_offer_ids"] == [1]
    assert committed("A") == 100


def test_new_offer_with_disabled_owner_is_still_rejected(system_client, ongs):
    ONG.objects.filter(tax_id="A").update(is_enabled=False)
    assert system_client.post(commit_url(), body(), format="json").status_code == 400


@pytest.mark.django_db(transaction=True)
def test_concurrent_identical_commits_count_once(make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 100})
    barrier = threading.Barrier(2)
    results = []
    request = {"emergency_id": 1, "severity": "high", "lots": [], "offers": [offer(1, "A", 60)]}

    def worker():
        try:
            barrier.wait()
            results.append(services.commit(1, request)["created"])
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == [0, 1]
    assert committed("A") == 60
    assert Commitment.objects.count() == 1
