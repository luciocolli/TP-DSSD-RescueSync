"""Validation, commit and release of national resources."""

from collections import defaultdict

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

from apps.ongs.models import LEVEL_RISKS, LEVELS, ONG, Resource

from .models import Commitment

PRIMARY = "primary"
SUPPORT = "support"
NOT_ENABLED = "not_enabled"


class StructuredError(APIException):
    def __init__(self, detail: dict):
        super().__init__()
        # Keep the structured dict: APIException would stringify nested values.
        self.detail = detail


class Conflict(StructuredError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"

    def __init__(self, shortfalls):
        super().__init__({"shortfalls": shortfalls})


class Released(StructuredError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "released"

    def __init__(self, offer_ids):
        super().__init__({"released_offers": offer_ids})


class NotEnabled(StructuredError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "not_enabled"

    def __init__(self, offer_ids):
        super().__init__({"not_enabled_offers": offer_ids})


def _member_tax_ids(offer: dict) -> list[str]:
    """Owner first, then partners ordered by tax id."""
    partners = sorted(set(offer["partner_tax_ids"]) - {offer["ong_tax_id"]})
    return [offer["ong_tax_id"], *partners]


def _load_ongs(offers: list[dict]) -> dict[str, ONG]:
    tax_ids = {t for o in offers for t in _member_tax_ids(o)}
    return {
        ong.tax_id: ong
        for ong in ONG.objects.filter(tax_id__in=tax_ids).prefetch_related(
            "certifications", "resources"
        )
    }


def _counting_members(offer: dict, ongs: dict[str, ONG]):
    """Members that are enabled and hold a valid certification for the offer's resource type.

    Returns ([(ong, certification)], [reasons for excluded members]).
    """
    counting, reasons = [], []
    for tax_id in _member_tax_ids(offer):
        ong = ongs.get(tax_id)
        if ong is None:
            reasons.append(f"{tax_id}: unknown ONG.")
        elif not ong.is_enabled:
            reasons.append(f"{ong.name}: ONG is not enabled.")
        else:
            certs = [
                c
                for c in ong.certifications.all()
                if c.resource_type == offer["resource_type"] and c.is_valid
            ]
            if not certs:
                reasons.append(f"{ong.name}: no valid certification for {offer['resource_type']}.")
            else:
                best = max(certs, key=lambda c: LEVELS.index(c.level))
                counting.append((ong, best))
    return counting, reasons


def _stock_map(ongs: dict[str, ONG]) -> dict[tuple[int, str], int]:
    return {
        (ong.id, r.resource_type): r.available for ong in ongs.values() for r in ong.resources.all()
    }


def _allocate(offer: dict, members: list[ONG], avail: dict) -> tuple[list[tuple[ONG, int]], int]:
    """Greedy allocation: owner first, then partners by tax id.

    Mutates `avail`. Returns ([(ong, taken)], missing). Shared by validation and commit so
    both agree on what is allocatable.
    """
    remaining = offer["quantity_committed"]
    taken = []
    for ong in members:
        key = (ong.id, offer["resource_type"])
        take = min(remaining, avail.get(key, 0))
        if take:
            avail[key] -= take
            taken.append((ong, take))
            remaining -= take
    return taken, remaining


def profile_offer(offer: dict, severity: str, ongs: dict[str, ONG], avail: dict) -> dict:
    """Profile one offer. `avail` is the shared running stock; allocatable units are consumed."""
    counting, reasons = _counting_members(offer, ongs)
    requested = offer["quantity_committed"]
    base = {
        "offer_id": offer["id"],
        "lot_id": offer["lot_id"],
        "resource_type": offer["resource_type"],
        "quantity_requested": requested,
    }
    not_enabled = {
        **base,
        "assignment": NOT_ENABLED,
        "competence_level": None,
        "allowed_risk_levels": [],
        "enabled_capabilities": [],
        "quantity_enabled": 0,
    }
    owner = ongs.get(offer["ong_tax_id"])
    if owner is None or not owner.is_enabled:
        state = "unknown" if owner is None else "not enabled"
        return {**not_enabled, "reasons": [f"Owner {offer['ong_tax_id']} is {state}.", *reasons]}
    if not counting:
        return {**not_enabled, "reasons": reasons or ["No ONG in the offer."]}
    level = max((c.level for _, c in counting), key=LEVELS.index)
    allowed = LEVEL_RISKS[level]
    if severity in allowed:
        assignment = PRIMARY
        reasons.append(f"Level {level} covers severity {severity}.")
    else:
        assignment = SUPPORT
        reasons.append(f"Level {level} does not cover severity {severity}; support role only.")
    capabilities = sorted(
        {c.resource_type for ong, _ in counting for c in ong.certifications.all() if c.is_valid}
    )
    _, missing = _allocate(offer, [ong for ong, _ in counting], avail)
    if missing:
        reasons.append(f"Only {requested - missing} units available; {requested} requested.")
    return {
        **base,
        "assignment": assignment,
        "competence_level": level,
        "allowed_risk_levels": allowed,
        "enabled_capabilities": capabilities,
        "quantity_enabled": requested - missing,
        "reasons": reasons,
    }


def validate_payload(payload: dict) -> dict:
    ongs = _load_ongs(payload["offers"])
    avail = _stock_map(ongs)
    profiles = [
        profile_offer(o, payload["severity"], ongs, avail)
        for o in sorted(payload["offers"], key=lambda o: o["id"])
    ]
    lots = []
    for lot in payload["lots"]:
        lot_profiles = [
            p
            for p in profiles
            if p["lot_id"] == lot["id"]
            and p["resource_type"] == lot["resource_type"]
            and p["assignment"] != NOT_ENABLED
        ]
        has_primary = any(p["assignment"] == PRIMARY for p in lot_profiles)
        enabled = sum(p["quantity_enabled"] for p in lot_profiles)
        lots.append(
            {
                "lot_id": lot["id"],
                "resource_type": lot["resource_type"],
                "quantity_required": lot["quantity_required"],
                "quantity_enabled": enabled,
                "has_primary": has_primary,
                "covered": has_primary and enabled >= lot["quantity_required"],
            }
        )
    return {
        "emergency_id": payload["emergency_id"],
        "severity": payload["severity"],
        "all_lots_covered": bool(lots) and all(lot["covered"] for lot in lots),
        "lots": lots,
        "offers": profiles,
    }


def _commitment_statuses(emergency_id: int, offer_ids: list[int]) -> dict[int, set[str]]:
    statuses = defaultdict(set)
    rows = Commitment.objects.filter(emergency_id=emergency_id, offer_id__in=offer_ids)
    for offer_id, status_ in rows.values_list("offer_id", "status"):
        statuses[offer_id].add(status_)
    return statuses


@transaction.atomic
def commit(emergency_id: int, payload: dict) -> dict:
    offers = sorted(payload["offers"], key=lambda o: o["id"])
    if not offers:
        raise ValidationError({"offers": "At least one offer is required."})
    offer_ids = [o["id"] for o in offers]

    # Offers committed by an earlier call (retries) are not re-validated: the ONG may have
    # been disabled since.
    pending = [o for o in offers if o["id"] not in _commitment_statuses(emergency_id, offer_ids)]
    ongs = _load_ongs(pending)
    stock = _stock_map(ongs)
    rejected = [
        o["id"]
        for o in pending
        if profile_offer(o, payload["severity"], ongs, stock)["assignment"] == NOT_ENABLED
    ]
    if rejected:
        raise NotEnabled(rejected)

    members = {o["id"]: [ong for ong, _ in _counting_members(o, ongs)[0]] for o in pending}
    # Lock in primary-key order so concurrent commits cannot deadlock.
    locked = {
        (r.ong_id, r.resource_type): r
        for r in Resource.objects.select_for_update(of=("self",))
        .filter(
            ong_id__in={ong.id for ms in members.values() for ong in ms},
            resource_type__in={o["resource_type"] for o in pending},
        )
        .order_by("pk")
    }

    # Idempotency is checked after locking: a concurrent identical call waits, then sees the rows.
    statuses = _commitment_statuses(emergency_id, offer_ids)
    released = [i for i, st in statuses.items() if Commitment.ACTIVE not in st]
    if released:
        raise Released(sorted(released))
    skipped = sorted(statuses)

    avail = {key: r.available for key, r in locked.items()}
    tax_ids = {ong.id: ong.tax_id for ong in ongs.values()}
    shortfalls, new = [], []
    for offer in pending:
        if offer["id"] in statuses:
            continue
        taken, missing = _allocate(offer, members[offer["id"]], avail)
        for ong, take in taken:
            resource = locked[(ong.id, offer["resource_type"])]
            resource.committed_quantity += take
            new.append(
                Commitment(
                    emergency_id=emergency_id,
                    offer_id=offer["id"],
                    resource=resource,
                    quantity=take,
                )
            )
        if missing:
            shortfalls.append(
                {
                    "offer_id": offer["id"],
                    "resource_type": offer["resource_type"],
                    "requested": offer["quantity_committed"],
                    "missing": missing,
                }
            )
    if shortfalls:
        raise Conflict(shortfalls)

    Resource.objects.bulk_update({c.resource for c in new}, ["committed_quantity"])
    Commitment.objects.bulk_create(new)
    return {
        "emergency_id": emergency_id,
        "created": len(new),
        "skipped_active_offer_ids": skipped,
        "commitments": [
            {
                "offer_id": c.offer_id,
                "ong_tax_id": tax_ids[c.resource.ong_id],
                "resource_type": c.resource.resource_type,
                "quantity": c.quantity,
            }
            for c in new
        ],
    }


@transaction.atomic
def release(emergency_id: int, ong_tax_id: str | None = None) -> dict:
    qs = Commitment.objects.select_for_update(of=("self",)).filter(
        emergency_id=emergency_id, status=Commitment.ACTIVE
    )
    if ong_tax_id:
        qs = qs.filter(resource__ong__tax_id=ong_tax_id)
    commitments = list(qs.order_by("resource_id", "pk"))
    per_resource = defaultdict(int)
    for c in commitments:
        per_resource[c.resource_id] += c.quantity
    for resource_id in sorted(per_resource):
        Resource.objects.filter(pk=resource_id).update(
            committed_quantity=F("committed_quantity") - per_resource[resource_id]
        )
    Commitment.objects.filter(pk__in=[c.pk for c in commitments]).update(
        status=Commitment.RELEASED, released_at=timezone.now()
    )
    return {
        "emergency_id": emergency_id,
        "released": len(commitments),
        "quantity_released": sum(per_resource.values()),
    }
