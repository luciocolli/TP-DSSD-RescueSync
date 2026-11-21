"""Dashboard views for auditor/directivo role.

Read-only aggregations across emergencies, offers, ONGs, plus the section 8 metrics
(apps.dashboard.metrics), the Bonita stage times (HTMX partial) and the data export.
"""

import csv

from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.decorators import htmx_only, role_required
from apps.emergencies.models import VISIBLE_OFFER_STATUSES, Emergency, EmergencyStatus, Lot
from apps.offers.models import Offer, OfferStatus
from apps.organizations.models import ONG

from . import metrics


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
    coverage = metrics.coverage()
    consortium = metrics.consortium()
    utilization = metrics.utilization()

    context = {
        "emergencies_by_status": emergencies_by_status,
        "offers_by_status": offers_by_status,
        "total_emergencies": total_emergencies,
        "total_ongs": total_ongs,
        "total_offers": total_offers,
        "total_lots": total_lots,
        "multi_ong_emergencies": multi_ong_emergencies,
        "multi_ong_emergencies_pct": multi_ong_emergencies_pct,
        "coverage": coverage,
        "consortium": consortium,
        "utilization": utilization,
        "charts": {
            "coverage": coverage["by_resource"],
            "shares": consortium["shares"],
            "utilization": utilization["by_resource"],
            "emergencies": emergencies_by_status,
        },
    }
    return render(request, "dashboard/home.html", context)


@htmx_only
@role_required("auditor", "centro_coordinador", "representante_ong")
def stage_times(request):
    """HTMX partial: metrics 8.2 and 8.5 (8.5 swapped out of band into its own card).

    Loaded after the page so the Bonita API never blocks it.
    """
    return render(request, "dashboard/_stage_times.html", metrics.process_metrics())


def _snapshot() -> dict:
    return {
        "generated_at": timezone.now().isoformat(),
        "coverage": metrics.coverage(),
        "consortium": metrics.consortium(),
        "utilization": metrics.utilization(),
        **metrics.process_metrics(),
    }


def _csv_rows(snapshot: dict):
    yield ["metrica", "dimension", "clave", "valor_1", "valor_2", "porcentaje"]
    for dimension in ("by_resource", "by_severity"):
        for r in snapshot["coverage"][dimension]:
            yield ["8.1 cobertura", dimension, r["label"], r["required"], r["enabled"], r["pct"]]
    for r in (snapshot["stage_times"] or {}).get("stages", []):
        yield ["8.2 tiempo por etapa (h)", "stage", r["stage"], r["avg_hours"], r["cases"], ""]
    c = snapshot["consortium"]
    yield [
        "8.3 consorcios",
        "total",
        "emergencias adjudicadas",
        c["adjudicated_emergencies"],
        c["multi_ong_emergencies"],
        c["pct"],
    ]
    for r in c["shares"]:
        yield ["8.3 consorcios", "ong", r["ong"], r["units"], "", r["pct"]]
    for r in snapshot["utilization"]["by_resource"]:
        yield [
            "8.4 uso de recursos",
            "resource",
            r["label"],
            r["committed"],
            r["inventory"],
            r["pct"],
        ]
    mobilized = snapshot["utilization"]["mobilized_this_month"]
    yield ["8.4 uso de recursos", "mes", "unidades adjudicadas en el mes", mobilized, "", ""]
    rework = snapshot["rework"]
    if rework:
        scopes = [("total", {"label": "Todas", **rework})]
        scopes += [("severity", r) for r in rework["by_severity"]]
        for dimension, r in scopes:
            for key, label in REWORK_KINDS:
                yield [
                    "8.5 reprocesos",
                    dimension,
                    f"{r['label']} - {label}",
                    r[key],
                    r["total"],
                    r[f"{key}_pct"],
                ]


REWORK_KINDS = (
    ("direct", "camino directo"),
    ("decision", "con decision del coordinador"),
    ("readjudicated", "readjudicadas"),
)


@role_required("auditor", "centro_coordinador")
def export(request):
    """Structured export of the section 8 metrics: ?format=json (default) or ?format=csv."""
    snapshot = _snapshot()
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    if request.GET.get("format") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="rescuesync-metricas-{stamp}.csv"'
        csv.writer(response).writerows(_csv_rows(snapshot))
        return response
    response = JsonResponse(snapshot, json_dumps_params={"ensure_ascii": False, "indent": 2})
    response["Content-Disposition"] = f'attachment; filename="rescuesync-metricas-{stamp}.json"'
    return response
