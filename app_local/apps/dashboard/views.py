"""Dashboard views for auditor/directivo role.

Read-only aggregations across emergencies, offers, ONGs.
"""

from django.db.models import Count, Q
from django.shortcuts import render

from apps.accounts.decorators import role_required
from apps.emergencies.models import VISIBLE_OFFER_STATUSES, Emergency, EmergencyStatus, Lot
from apps.offers.models import Offer, OfferStatus
from apps.organizations.models import ONG


def _bucket_by_status(queryset, choices_enum):
    return [
        {"status": choices_enum(row["status"]).label, "count": row["count"]}
        for row in queryset.values("status").annotate(count=Count("id")).order_by("status")
    ]


@role_required("auditor", "centro_coordinador", "representante_ong")
def dashboard_home(request):
    emergencies_by_status = _bucket_by_status(Emergency.objects, EmergencyStatus)
    offers_by_status = _bucket_by_status(Offer.objects, OfferStatus)
    total_emergencies = Emergency.objects.count()
    total_ongs = ONG.objects.filter(is_active=True).count()
    total_offers = Offer.objects.count()
    total_lots = Lot.objects.count()
    # Consortium resolution: emergencies covered by visible offers from 2+ distinct ONGs,
    # over the emergencies with at least one visible offer.
    ongs_per_emergency = Emergency.objects.annotate(
        ong_count=Count(
            "lots__offers__ong",
            filter=Q(lots__offers__status__in=VISIBLE_OFFER_STATUSES),
            distinct=True,
        )
    )
    emergencies_with_offers = ongs_per_emergency.filter(ong_count__gte=1).count()
    multi_ong_emergencies = ongs_per_emergency.filter(ong_count__gte=2).count()
    multi_ong_emergencies_pct = (
        round(100 * multi_ong_emergencies / emergencies_with_offers, 1)
        if emergencies_with_offers
        else 0
    )

    context = {
        "emergencies_by_status": emergencies_by_status,
        "offers_by_status": offers_by_status,
        "total_emergencies": total_emergencies,
        "total_ongs": total_ongs,
        "total_offers": total_offers,
        "total_lots": total_lots,
        "multi_ong_emergencies": multi_ong_emergencies,
        "multi_ong_emergencies_pct": multi_ong_emergencies_pct,
    }
    return render(request, "dashboard/home.html", context)
