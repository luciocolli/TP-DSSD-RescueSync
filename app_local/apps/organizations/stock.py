"""Units of an ONG tied up in open emergencies, so its inventory shows what is really free."""

from collections import Counter

from django.db.models import Sum

from apps.emergencies.models import Emergency, EmergencyStatus
from apps.offers.models import Offer, OfferStatus

# The national system releases an emergency's resources only when the emergency closes.
OPEN_STATUSES = [EmergencyStatus.ADJUDICATED, EmergencyStatus.EXECUTING]


def committed_units(ong) -> Counter:
    """resource_type -> units of `ong` committed in adjudicated or executing emergencies.

    Uses the per-ONG split the national commit returned, consortium partners included. Until
    Bonita reports it (or with Bonita down) the adjudicated offers count for their owner.
    """
    totals = Counter()
    open_emergencies = Emergency.objects.filter(status__in=OPEN_STATUSES)
    if ong.tax_id:
        splits = open_emergencies.exclude(national_commitments=[]).values_list(
            "national_commitments", flat=True
        )
        for split in splits:
            for c in split:
                if c.get("ong_tax_id") == ong.tax_id:
                    totals[c.get("resource_type")] += c["quantity"]
    owner_based = (
        Offer.objects.filter(
            ong=ong,
            status=OfferStatus.ADJUDICATED,
            lot__emergency__in=open_emergencies.filter(national_commitments=[]),
        )
        .values("lot__resource_type")
        .annotate(units=Sum("quantity_committed"))
    )
    for row in owner_based:
        totals[row["lot__resource_type"]] += row["units"]
    return totals


def inventory_with_stock(ong) -> list:
    """The ONG's inventory rows with `committed` and `free` (declared minus committed)."""
    committed = committed_units(ong)
    items = list(ong.inventory.all())
    for item in items:
        item.committed = committed.get(item.resource_type, 0)
        item.free = item.available_quantity - item.committed
    return items
