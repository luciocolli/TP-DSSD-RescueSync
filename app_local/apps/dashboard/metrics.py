"""Metrics of section 8 of the final report.

8.1, 8.3 and 8.4 come from the local database. 8.2 and 8.5 combine the local cases with the
archived flow nodes that the Bonita API returns (fetched once for both).
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from statistics import mean

from django.db.models import Sum
from django.utils import timezone

from apps.emergencies.models import (
    ENABLED_ASSIGNMENTS,
    Emergency,
    EmergencyStatus,
    Lot,
    Severity,
)
from apps.offers.models import Offer, OfferPartner, OfferStatus, PartnerStatus
from apps.organizations.models import InventoryItem

RESOURCE_LABELS = dict(Lot.RESOURCE_CHOICES)
# Emergencies whose offer window closed and got the national validation.
VALIDATED_STATUSES = (
    EmergencyStatus.AWAITING_DECISION,
    EmergencyStatus.AWAITING_ADJUDICATION,
    EmergencyStatus.ADJUDICATED,
    EmergencyStatus.EXECUTING,
    EmergencyStatus.CLOSED,
)
ADJUDICATED_STATUSES = (
    EmergencyStatus.ADJUDICATED,
    EmergencyStatus.EXECUTING,
    EmergencyStatus.CLOSED,
)
OPEN_STATUSES = (EmergencyStatus.ADJUDICATED, EmergencyStatus.EXECUTING)

# Bonita flow node name -> stage of metric 8.2. Names must match the .proc exactly.
STAGES = {
    "Registrar Emergencia": "Registro",
    "Revisar informacion y desglosar en Lotes de Necesidades": "Desglose en lotes",
    "Publicar oficialmente la convocatoria": "Desglose en lotes",
    "Cargar Ofertas de Ayuda": "Convocatoria",
    "Temporizador Carga de Ofertas": "Convocatoria",
    "Solicitar Listado Consolidado de Ofertas": "Validacion",
    "Validacion Externa": "Validacion",
    "Evaluar Cobertura de Lotes": "Validacion",
    "Decidir Curso de Accion": "Decision del coordinador",
    "Decision que toma el coordinador.": "Decision del coordinador",
    "Seleccionar y Adjudicar Ofertas": "Adjudicacion",
    "Registrar Compromiso Nacional": "Adjudicacion",
    "Monitorear tareas": "Ejecucion",
    "Recibe notificacion y marca actividades finalizadas": "Ejecucion",
    "Liberar Recursos": "Ejecucion",
}
STAGE_ORDER = list(dict.fromkeys(STAGES.values()))


def _pct(part, whole) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def _rows(required: dict, achieved: dict, labels: dict) -> list[dict]:
    return [
        {
            "key": key,
            "label": labels.get(key, key),
            "required": required[key],
            "enabled": achieved.get(key, 0),
            "pct": _pct(achieved.get(key, 0), required[key]),
        }
        for key in sorted(required)
    ]


def coverage() -> dict:
    """8.1: units enabled by the national validation / units required, at the window close."""
    lots = Lot.objects.filter(emergency__status__in=VALIDATED_STATUSES)
    enabled = Offer.objects.filter(
        lot__emergency__status__in=VALIDATED_STATUSES, assignment__in=ENABLED_ASSIGNMENTS
    )

    def by(lot_field: str, offer_field: str) -> tuple[dict, dict]:
        required = {
            r[lot_field]: r["total"]
            for r in lots.values(lot_field).annotate(total=Sum("quantity_required"))
        }
        achieved = {
            r[offer_field]: r["total"] or 0
            for r in enabled.values(offer_field).annotate(total=Sum("quantity_enabled"))
        }
        return required, achieved

    req_res, ach_res = by("resource_type", "lot__resource_type")
    req_sev, ach_sev = by("emergency__severity", "lot__emergency__severity")
    return {
        "overall_pct": _pct(sum(ach_res.values()), sum(req_res.values())),
        "by_resource": _rows(req_res, ach_res, RESOURCE_LABELS),
        "by_severity": _rows(req_sev, ach_sev, dict(Severity.choices)),
    }


def consortium() -> dict:
    """8.3: adjudicated emergencies served by 2+ ONGs, and each ONG's share of the units.

    The ONGs of an emergency are the owners of its adjudicated offers plus the partners that
    accepted to join them (explicit consortium).
    """
    total = Emergency.objects.filter(status__in=ADJUDICATED_STATUSES).count()
    participants: dict[int, set[int]] = defaultdict(set)
    owners = Offer.objects.filter(
        status=OfferStatus.ADJUDICATED, lot__emergency__status__in=ADJUDICATED_STATUSES
    ).values_list("lot__emergency_id", "ong_id")
    partners = OfferPartner.objects.filter(
        status=PartnerStatus.ACCEPTED,
        offer__status=OfferStatus.ADJUDICATED,
        offer__lot__emergency__status__in=ADJUDICATED_STATUSES,
    ).values_list("offer__lot__emergency_id", "ong_id")
    for emergency_id, ong_id in [*owners, *partners]:
        participants[emergency_id].add(ong_id)
    multi = sum(1 for ongs in participants.values() if len(ongs) >= 2)
    # shortcut: units count for the offer owner only; the national API decides the per-ONG
    # split of a consortium offer and does not report it back. Upgrade if it ever does.
    shares = list(
        Offer.objects.filter(status=OfferStatus.ADJUDICATED)
        .values("ong__name")
        .annotate(units=Sum("quantity_committed"))
        .order_by("-units", "ong__name")
    )
    units = sum(s["units"] for s in shares)
    return {
        "adjudicated_emergencies": total,
        "multi_ong_emergencies": multi,
        "pct": _pct(multi, total),
        "shares": [
            {"ong": s["ong__name"], "units": s["units"], "pct": _pct(s["units"], units)}
            for s in shares
        ],
    }


def utilization() -> dict:
    """8.4: units adjudicated in open emergencies / inventory declared by the active ONGs."""
    # shortcut: owner-based; the national API decides the per-ONG split of consortium offers.
    committed = {
        r["lot__resource_type"]: r["units"]
        for r in Offer.objects.filter(
            status=OfferStatus.ADJUDICATED,
            lot__emergency__status__in=OPEN_STATUSES,
            finished_at__isnull=True,
        )
        .values("lot__resource_type")
        .annotate(units=Sum("quantity_committed"))
    }
    inventory = {
        r["resource_type"]: r["units"]
        for r in InventoryItem.objects.filter(ong__is_active=True)
        .values("resource_type")
        .annotate(units=Sum("available_quantity"))
    }
    rows = []
    for key in sorted(set(committed) | set(inventory)):
        used, stock = committed.get(key, 0), inventory.get(key, 0)
        pct = _pct(used, stock) if stock else None
        level = "red" if pct is None or pct > 75 else "amber" if pct >= 50 else "green"
        rows.append(
            {
                "key": key,
                "label": RESOURCE_LABELS.get(key, key),
                "committed": used,
                "inventory": stock,
                "pct": pct,
                "level": level,
            }
        )
    month_start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    mobilized = (
        Offer.objects.filter(status=OfferStatus.ADJUDICATED, updated_at__gte=month_start).aggregate(
            units=Sum("quantity_committed")
        )["units"]
        or 0
    )
    return {"by_resource": rows, "mobilized_this_month": mobilized}


def _parse_bonita_date(value) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value))
    except ValueError:
        return None


def stage_times(nodes: list[dict], case_ids: set[str]) -> dict:
    """8.2: average hours per stage over the given Bonita cases.

    Bonita archives one row per state change of each flow node; the latest archivedDate of a
    node is when it finished. Walking a case's finished nodes in order, each node accounts for
    the time since the previous one finished, added to the node's stage.
    """
    finished: dict[str, dict] = defaultdict(dict)
    for node in nodes:
        case = str(node.get("caseId", ""))
        when = _parse_bonita_date(node.get("archivedDate"))
        if case not in case_ids or when is None:
            continue
        key = node.get("sourceObjectId") or node.get("id")
        name = str(node.get("name", "")).strip()
        if key not in finished[case] or when > finished[case][key][1]:
            finished[case][key] = (name, when)

    hours: dict[str, list[float]] = defaultdict(list)
    to_adjudication: list[float] = []
    for case_nodes in finished.values():
        ordered = sorted(case_nodes.values(), key=lambda item: item[1])
        start = previous = ordered[0][1]
        per_stage: dict[str, float] = defaultdict(float)
        for name, end in ordered:
            stage = STAGES.get(name)
            if stage:
                per_stage[stage] += (end - previous).total_seconds() / 3600
                if name == "Seleccionar y Adjudicar Ofertas":
                    to_adjudication.append((end - start).total_seconds() / 3600)
            previous = end
        for stage, value in per_stage.items():
            hours[stage].append(value)
    return {
        "cases": len(finished),
        "stages": [
            {"stage": s, "avg_hours": round(mean(hours[s]), 2), "cases": len(hours[s])}
            for s in STAGE_ORDER
            if hours[s]
        ],
        "avg_hours_to_adjudication": round(mean(to_adjudication), 2) if to_adjudication else None,
    }


DECISION_NODE = "Decidir Curso de Accion"
ADJUDICATION_NODE = "Seleccionar y Adjudicar Ofertas"


def _rework_summary(rows: list[tuple[str, bool, bool]]) -> dict:
    total = len(rows)
    decision = sum(d for _, d, _ in rows)
    readjudicated = sum(r for _, _, r in rows)
    direct = sum(not d and not r for _, d, r in rows)
    return {
        "total": total,
        "direct": direct,
        "direct_pct": _pct(direct, total),
        "decision": decision,
        "decision_pct": _pct(decision, total),
        "readjudicated": readjudicated,
        "readjudicated_pct": _pct(readjudicated, total),
    }


def rework(nodes: list[dict], case_severities: dict[str, str]) -> dict:
    """8.5: share of adjudicated cases that went straight through or needed rework.

    Only cases that reached "Seleccionar y Adjudicar Ofertas" count. A case needed a decision
    when it has a "Decidir Curso de Accion" instance, and was re-adjudicated when it has two or
    more adjudication instances (the national commitment failed and the gateway looped back).
    One case can be both, so decision + re-adjudicated + direct may exceed 100 %. Instances are
    keyed like stage_times: Bonita archives one row per state change of each instance.
    """
    instances: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for node in nodes:
        case = str(node.get("caseId", ""))
        name = str(node.get("name", "")).strip()
        if case in case_severities and name in (DECISION_NODE, ADJUDICATION_NODE):
            instances[case][name].add(node.get("sourceObjectId") or node.get("id"))
    rows = [
        (case_severities[case], bool(names[DECISION_NODE]), len(names[ADJUDICATION_NODE]) >= 2)
        for case, names in instances.items()
        if names[ADJUDICATION_NODE]
    ]
    return {
        **_rework_summary(rows),
        "by_severity": [
            {"key": key, "label": label, **_rework_summary(subset)}
            for key, label in Severity.choices
            if (subset := [r for r in rows if r[0] == key])
        ],
    }


def local_case_severities() -> dict[str, str]:
    from apps.bonita.models import ProcessInstance

    return dict(
        ProcessInstance.objects.exclude(bonita_case_id="").values_list(
            "bonita_case_id", "emergency__severity"
        )
    )


def process_metrics() -> dict:
    """8.2 and 8.5 from a single fetch of the Bonita archived flow nodes.

    Both are None when there are no local cases or Bonita is unavailable.
    """
    from apps.bonita.services import fetch_archived_flow_nodes

    severities = local_case_severities()
    nodes = fetch_archived_flow_nodes() if severities else None
    if nodes is None:
        return {"stage_times": None, "rework": None}
    return {"stage_times": stage_times(nodes, set(severities)), "rework": rework(nodes, severities)}
