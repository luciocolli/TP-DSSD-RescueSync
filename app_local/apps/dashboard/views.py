"""Dashboard views for auditor/directivo role.

Read-only aggregations across emergencies, offers, ONGs.
"""

from django.db.models import Count
from django.shortcuts import render

from apps.accounts.decorators import role_required
from apps.emergencies.models import Emergency, EmergencyStatus, Lot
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
    consortium_offers = Offer.objects.filter(consortium__isnull=False).count()
    consortium_pct = round(100 * consortium_offers / total_offers, 1) if total_offers else 0

    context = {
        "emergencies_by_status": emergencies_by_status,
        "offers_by_status": offers_by_status,
        "total_emergencies": total_emergencies,
        "total_ongs": total_ongs,
        "total_offers": total_offers,
        "total_lots": total_lots,
        "consortium_offers": consortium_offers,
        "consortium_pct": consortium_pct,
    }
    return render(request, "dashboard/home.html", context)
