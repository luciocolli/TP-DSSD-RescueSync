"""Shared pytest fixtures for the whole project.

Conventions:
- Authenticate with ``client_as(user)`` (``force_login``). Never use ``client.login``:
  it goes through ``BonitaAuthBackend`` and would attempt a real HTTP call.
- Bonita is blocked by default (see ``block_bonita_http``). Tests that need Bonita patch it
  at the module where it is used, or build a client with ``bonita_transport``.
"""

from __future__ import annotations

import itertools

import httpx
import pytest
from django.test import Client

from apps.accounts.models import Municipality, User
from apps.accounts.rbac import ROLE_AUDITOR, ROLE_COORDINADOR, ROLE_ONG, ROLE_OPERADOR
from apps.bonita.client import BonitaClient
from apps.emergencies.models import Emergency, EmergencyStatus, Lot
from apps.geo.models import Locality, Province
from apps.offers.models import Offer, OfferStatus
from apps.organizations.models import ONG

# Reference to the real class, captured before any test patches it.
_RealHttpxClient = httpx.Client


# --------------------------------------------------------------------------
# Guards (autouse)
# --------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def fast_password_hasher(settings):
    """Cheap hashing: the suite creates many users and PBKDF2 dominates the runtime."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """Never sleep in tests (Bonita retries and polling). Returns the list of requested delays."""
    calls: list[float] = []
    monkeypatch.setattr("time.sleep", lambda seconds=0: calls.append(seconds))
    return calls


@pytest.fixture(autouse=True)
def block_bonita_http(monkeypatch):
    """Make any unmocked Bonita HTTP request fail fast and visibly.

    The blocked request raises ``httpx.ConnectError`` (as if Bonita were down) and is recorded.
    At teardown the test fails if a request leaked, even when production code swallowed
    the error.
    """
    leaked: list[str] = []

    def _blocked(request: httpx.Request) -> httpx.Response:
        leaked.append(f"{request.method} {request.url}")
        raise httpx.ConnectError("Bonita HTTP is blocked in tests", request=request)

    def _factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(_blocked)
        return _RealHttpxClient(*args, **kwargs)

    monkeypatch.setattr("apps.bonita.client.httpx.Client", _factory)
    yield leaked
    assert not leaked, f"Unmocked Bonita HTTP requests leaked: {leaked}"


@pytest.fixture
def bonita_transport():
    """Factory: ``bonita_transport(handler)`` -> BonitaClient backed by ``httpx.MockTransport``."""
    clients: list[BonitaClient] = []

    def _build(handler, **kwargs) -> BonitaClient:
        kwargs.setdefault("base_url", "http://bonita.test/bonita")
        kwargs.setdefault("username", "walter.bates")
        kwargs.setdefault("password", "bpm")
        client = BonitaClient(**kwargs)
        client._client.close()
        client._client = _RealHttpxClient(
            base_url=client.base_url, transport=httpx.MockTransport(handler)
        )
        clients.append(client)
        return client

    yield _build
    for client in clients:
        client.close()


# --------------------------------------------------------------------------
# Domain fixtures
# --------------------------------------------------------------------------


@pytest.fixture
def muni(db):
    return Municipality.objects.create(name="Demo", province="BA")


@pytest.fixture
def other_muni(db):
    return Municipality.objects.create(name="Otra", province="SF")


@pytest.fixture
def province(db):
    return Province.objects.create(georef_id="06", name="Buenos Aires")


@pytest.fixture
def locality(province):
    return Locality.objects.create(georef_id="0644103015", name="La Plata", province=province)


@pytest.fixture
def ong(db):
    return ONG.objects.create(name="ONG Demo")


@pytest.fixture
def other_ong(db):
    return ONG.objects.create(name="ONG Otra")


_user_counter = itertools.count(1)


@pytest.fixture
def make_user(db):
    """Factory: ``make_user(role, **kwargs)``. Username is generated when not given."""

    def _make(role, **kwargs):
        kwargs.setdefault("username", f"{role}-{next(_user_counter)}")
        kwargs.setdefault("password", "x")
        return User.objects.create_user(role=role, **kwargs)

    return _make


@pytest.fixture
def operador(make_user, muni):
    return make_user(ROLE_OPERADOR, username="operador", municipality=muni)


@pytest.fixture
def coordinador(make_user):
    return make_user(ROLE_COORDINADOR, username="coordinador")


@pytest.fixture
def rep_ong(make_user, ong):
    return make_user(ROLE_ONG, username="rep_ong", ong=ong)


@pytest.fixture
def auditor(make_user):
    return make_user(ROLE_AUDITOR, username="auditor")


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser(
        username="root", password="x", email="root@example.com", role=ROLE_AUDITOR
    )


@pytest.fixture
def make_emergency(muni, operador, locality):
    """Factory: ``make_emergency(status=..., **kwargs)``."""

    def _make(status=EmergencyStatus.REGISTERED, **kwargs):
        defaults = {
            "municipality": muni,
            "operator": operador,
            "disaster_type": "inundacion",
            "severity": "high",
            "locality": locality,
        }
        defaults.update(kwargs)
        return Emergency.objects.create(status=status, **defaults)

    return _make


@pytest.fixture
def emergency(make_emergency):
    return make_emergency(EmergencyStatus.REGISTERED)


@pytest.fixture
def lot(make_emergency):
    """A lot whose emergency is accepting offers (LOTS_PUBLISHED)."""
    return Lot.objects.create(
        emergency=make_emergency(EmergencyStatus.LOTS_PUBLISHED),
        resource_type="agua",
        quantity_required=100,
    )


@pytest.fixture
def offer(lot, ong, rep_ong):
    return Offer.objects.create(
        lot=lot,
        ong=ong,
        quantity_committed=10,
        status=OfferStatus.SUBMITTED,
        submitted_by=rep_ong,
    )


# --------------------------------------------------------------------------
# Clients
# --------------------------------------------------------------------------


@pytest.fixture
def client_as():
    """Factory: ``client_as(user)`` -> a fresh Client authenticated with ``force_login``."""

    def _client(user) -> Client:
        c = Client()
        c.force_login(user)
        return c

    return _client
