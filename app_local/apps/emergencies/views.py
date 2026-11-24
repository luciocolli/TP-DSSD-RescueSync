"""Views for emergencies + lots. Operator and coordinator flows."""

import json
import logging

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts.decorators import role_required
from apps.bonita.services import (
    PROCESS_WARNING,
    TASK_ADJUDICATE,
    TASK_DECIDE,
    TASK_LOTS,
    TASK_MONITOR,
    advance_lot_publication,
    bonita_credentials,
    complete_task,
    consolidated_payload,
    read_case_variable,
    start_emergency_process,
)
from apps.offers.models import Notification, Offer, OfferStatus
from apps.offers.notifications import notify_new_call

from .forms import EmergencyForm, LotForm
from .models import Emergency, EmergencyStatus

logger = logging.getLogger(__name__)

# HTTP status of the national commitment (Bonita case variable codigo_compromiso) -> UI label.
COMMIT_LABELS = {
    "200": "Recursos reservados en el Sistema Nacional",
    "201": "Recursos reservados en el Sistema Nacional",
    "409": "El Sistema Nacional no tiene stock suficiente",
}


def commit_label(code: str | None) -> str:
    """Plain label for the national commitment result; empty while there is none."""
    if not code:
        return ""
    return COMMIT_LABELS.get(str(code), "Reserva de recursos pendiente")


@never_cache  # Bonita changes the status in the background: never show a cached list.
@role_required("operador_municipal", "centro_coordinador", "auditor")
def emergency_list(request):
    qs = Emergency.objects.select_related("municipality", "operator", "locality__province")
    if request.user.is_operador:
        qs = qs.filter(municipality=request.user.municipality)
    return render(request, "emergencies/list.html", {"emergencies": qs})


@role_required("operador_municipal")
@require_http_methods(["GET", "POST"])
def emergency_create(request):
    if request.method == "POST":
        form = EmergencyForm(request.POST)
        if form.is_valid():
            emergency = form.save(commit=False)
            emergency.operator = request.user
            emergency.municipality = request.user.municipality
            emergency.save()
            # Kick off Bonita process (best-effort; never block UX)
            try:
                # Recuperamos los datos del usuario logueado
                b_user = request.session.get("bonita_username")
                b_pass = request.session.get("bonita_password")

                # 1. Instanciamos el proceso con el usuario real
                start_emergency_process(emergency, username=b_user, password=b_pass)

                # NOTA: Quité el advance_registration_task de acá porque en tu archivo
                # services.py ya lo estás llamando adentro de start_emergency_process.
                # Así evitamos que se ejecute dos veces.

            except Exception as exc:  # noqa: BLE001 - Bonita is external
                logger.warning("Bonita start failed for emergency %s: %s", emergency.pk, exc)
                messages.warning(request, PROCESS_WARNING)
            messages.success(request, "Emergencia registrada.")
            return redirect(emergency.get_absolute_url())
    else:
        form = EmergencyForm()
    return render(request, "emergencies/form.html", {"form": form, "title": "Nueva emergencia"})


@role_required("operador_municipal", "centro_coordinador", "auditor")
def emergency_detail(request, pk: int):
    emergency = get_object_or_404(
        Emergency.objects.select_related("municipality", "locality__province"), pk=pk
    )
    lots = emergency.lots.prefetch_related("offers__ong").all()
    return render(
        request,
        "emergencies/detail.html",
        {"emergency": emergency, "lots": lots},
    )


@role_required("centro_coordinador")
@require_http_methods(["GET", "POST"])
def lot_create(request, emergency_id: int):
    emergency = get_object_or_404(Emergency, pk=emergency_id)

    if request.method == "POST":
        lotes_data = request.POST.get("lotes_data")

        if lotes_data:
            # Decodificamos el string JSON a una lista de Python
            lotes_list = json.loads(lotes_data)
            lotes_guardados = 0

            for lote_dict in lotes_list:
                # Le pasamos el diccionario al form para que valide los tipos de datos
                form = LotForm(lote_dict, emergency=emergency)
                if form.is_valid():
                    form.save()
                    lotes_guardados += 1

            # Si guardamos al menos un lote, cambiamos el estado y avanzamos Bonita
            if lotes_guardados > 0:
                if emergency.status == EmergencyStatus.REGISTERED:
                    emergency.status = EmergencyStatus.LOTS_PUBLISHED
                    emergency.save(update_fields=["status", "updated_at"])
                    notify_new_call(emergency)

                    # Recuperamos los datos del usuario logueado (Coordinador)
                    b_user = request.session.get("bonita_username")
                    b_pass = request.session.get("bonita_password")

                    # Bonita avanza con la identidad del coordinador
                    advance_lot_publication(emergency, username=b_user, password=b_pass)

                messages.success(request, f"Se agregaron {lotes_guardados} lotes correctamente.")
                return redirect(emergency.get_absolute_url())
            else:
                messages.error(request, "No se pudo guardar ningún lote. Verifica los datos.")

    # Flujo GET normal
    form = LotForm(emergency=emergency)
    return render(
        request,
        "emergencies/lot_form.html",
        {"form": form, "emergency": emergency},
    )


# Values of the Bonita contract input `inputDecision` of "Decidir Curso de Accion".
# Only "coberturaParcial" leaves the default flow; the others go back to the lot breakdown.
DECISIONS = {
    "reabrir": "Reabrir la convocatoria con los mismos lotes",
    "reformular": "Reformular los lotes y volver a publicar",
    "coberturaParcial": "Continuar con cobertura parcial",
}


def _bonita_warning(request, ok: bool) -> None:
    if not ok:
        messages.warning(request, PROCESS_WARNING)


@role_required("centro_coordinador")
@require_http_methods(["GET", "POST"])
def emergency_decide(request, pk: int):
    """CU07: the lots are not covered, the coordinator picks a course of action."""
    emergency = get_object_or_404(Emergency, pk=pk)
    if emergency.status != EmergencyStatus.AWAITING_DECISION:
        messages.error(request, "La emergencia no espera una decision del coordinador.")
        return redirect(emergency.get_absolute_url())

    if request.method == "POST":
        decision = request.POST.get("decision", "")
        if decision not in DECISIONS:
            messages.error(request, "Elegi un curso de accion.")
        else:
            creds = bonita_credentials(request)
            ok = complete_task(emergency, TASK_DECIDE, {"inputDecision": decision}, **creds)
            if decision == "coberturaParcial":
                emergency.status = EmergencyStatus.AWAITING_ADJUDICATION
            elif decision == "reabrir":
                # A new offer window: the offers are editable again and get validated anew.
                Offer.objects.filter(
                    lot__emergency=emergency,
                    status__in=[OfferStatus.VALIDATED, OfferStatus.REJECTED],
                ).update(
                    status=OfferStatus.SUBMITTED,
                    assignment="",
                    quantity_enabled=None,
                    validation_reasons=[],
                )
                emergency.status = EmergencyStatus.LOTS_PUBLISHED
                notify_new_call(emergency)
            else:
                # Reformulating starts from zero: the lots and their offers (cascade) are deleted.
                emergency.lots.all().delete()
                emergency.status = EmergencyStatus.REGISTERED
            emergency.save(update_fields=["status", "updated_at"])
            if decision == "reabrir" and ok:
                # Bonita is back at the lot breakdown task: publish the same lots again.
                ok = complete_task(emergency, TASK_LOTS, **creds)
            _bonita_warning(request, ok)
            messages.success(request, f"Decision registrada: {DECISIONS[decision]}.")
            if decision == "reformular":
                return redirect("emergencies:lot_create", emergency_id=emergency.pk)
            return redirect(emergency.get_absolute_url())

    lots = emergency.lots.prefetch_related("offers__ong")
    return render(
        request,
        "emergencies/decide.html",
        # "reabrir" is hidden from the form but still accepted on POST.
        {
            "emergency": emergency,
            "lots": lots,
            "decisions": {k: v for k, v in DECISIONS.items() if k != "reabrir"},
        },
    )


@role_required("operador_municipal")
@require_http_methods(["GET", "POST"])
def emergency_adjudicate(request, pk: int):
    """CU08: the operator picks among the validated offers; the ONGs get notified."""
    emergency = get_object_or_404(Emergency, pk=pk)
    if request.user.is_operador and emergency.municipality_id != request.user.municipality_id:
        raise Http404
    if emergency.status != EmergencyStatus.AWAITING_ADJUDICATION:
        messages.error(request, "La emergencia no esta esperando la adjudicacion.")
        return redirect(emergency.get_absolute_url())

    offers = list(
        Offer.objects.filter(lot__emergency=emergency, status=OfferStatus.VALIDATED)
        .select_related("lot", "ong")
        .prefetch_related("partners__ong")
        .order_by("lot__resource_type", "assignment", "pk")
    )
    short_ids, short_lines = _shortage(emergency, offers)
    if request.method == "POST":
        chosen_ids = {int(v) for v in request.POST.getlist("offers") if v.isdigit()}
        chosen_lots = {o.lot_id for o in offers if o.pk in chosen_ids}
        # A lot whose every offer lacked national stock may stay out, or it would loop forever.
        lot_offers = {}
        for o in offers:
            lot_offers.setdefault(o.lot_id, set()).add(o.pk)
        short_lots = {lot for lot, ids in lot_offers.items() if ids <= short_ids}
        # Every other lot with validated offers needs one: adjudication cannot be undone.
        missing = sorted(
            {
                f"{o.lot.get_resource_type_display()} x{o.lot.quantity_required}"
                for o in offers
                if o.lot_id not in chosen_lots and o.lot_id not in short_lots
            }
        )
        if not chosen_lots:
            messages.error(request, "Selecciona al menos una oferta validada.")
        elif missing:
            messages.error(
                request, "Elegi al menos una oferta por lote. Sin elegir: " + ", ".join(missing)
            )
        else:
            with transaction.atomic():
                for offer in offers:
                    selected = offer.pk in chosen_ids
                    offer.status = OfferStatus.ADJUDICATED if selected else OfferStatus.REJECTED
                    offer.save(update_fields=["status", "updated_at"])
                    verb = "fue seleccionada" if selected else "no fue seleccionada"
                    Notification.objects.create(
                        ong=offer.ong,
                        emergency=emergency,
                        selected=selected,
                        message=(
                            f"Tu oferta #{offer.pk} ({offer.lot.get_resource_type_display()} "
                            f"x{offer.quantity_committed}) para {emergency.zone} {verb}."
                        ),
                    )
                    for partner in offer.accepted_partners:
                        Notification.objects.create(
                            ong=partner,
                            emergency=emergency,
                            offer=offer,
                            selected=selected,
                            message=(
                                f"La oferta #{offer.pk} de {offer.ong.name}, en la que "
                                f"participas, {verb}."
                            ),
                        )
                emergency.status = EmergencyStatus.ADJUDICATED
                # Cleared before Bonita runs: its commitment callback may store a new shortage.
                emergency.commitment_shortfalls = []
                emergency.national_commitments = []
                emergency.save(
                    update_fields=[
                        "status",
                        "commitment_shortfalls",
                        "national_commitments",
                        "updated_at",
                    ]
                )
            # Bonita commits exactly these offers in the national system.
            payload = consolidated_payload(emergency, OfferStatus.ADJUDICATED)
            ok = complete_task(
                emergency,
                TASK_ADJUDICATE,
                {"ofertasAdjudicadasInput": json.dumps(payload)},
                **bonita_credentials(request),
            )
            _bonita_warning(request, ok)
            messages.success(request, "Ofertas adjudicadas. Se notifico a las ONGs.")
            return redirect(emergency.get_absolute_url())

    return render(
        request,
        "emergencies/adjudicate.html",
        {
            "emergency": emergency,
            "offers": offers,
            "short_ids": short_ids,
            "short_lines": short_lines,
        },
    )


def _shortage(emergency, offers) -> tuple[set[int], list[str]]:
    """Offers the national commitment could not reserve, and one plain line per shortfall."""
    by_id = {o.pk: o for o in offers}
    short_ids, lines = set(), []
    for shortfall in emergency.commitment_shortfalls:
        offer = by_id.get(shortfall.get("offer_id"))
        if offer is None:
            continue
        short_ids.add(offer.pk)
        lines.append(
            f"{offer.ong.name}, {offer.lot.get_resource_type_display()}: faltan "
            f"{shortfall.get('missing')} de {shortfall.get('requested')}"
        )
    return short_ids, lines


@role_required("centro_coordinador")
@require_POST
def emergency_start_execution(request, pk: int):
    """CU10: the coordinator confirms the deployment ("Monitorear tareas")."""
    emergency = get_object_or_404(Emergency, pk=pk)
    if emergency.status != EmergencyStatus.ADJUDICATED:
        messages.error(request, "Solo se puede iniciar la ejecucion de una emergencia adjudicada.")
        return redirect(emergency.get_absolute_url())
    ok = complete_task(emergency, TASK_MONITOR, **bonita_credentials(request))
    emergency.status = EmergencyStatus.EXECUTING
    emergency.save(update_fields=["status", "updated_at"])
    _bonita_warning(request, ok)
    messages.success(request, "Ejecucion iniciada. Las ONGs ya pueden marcar sus actividades.")
    return redirect("emergencies:monitor")


@role_required("centro_coordinador", "auditor")
def emergency_monitor(request):
    """CU10: deployment progress of the adjudicated and executing emergencies."""
    emergencies = Emergency.objects.filter(
        status__in=[EmergencyStatus.ADJUDICATED, EmergencyStatus.EXECUTING]
    ).select_related("municipality", "locality__province")
    rows = []
    for emergency in emergencies:
        offers = (
            Offer.objects.filter(lot__emergency=emergency, status=OfferStatus.ADJUDICATED)
            .select_related("lot", "ong")
            .order_by("ong__name", "pk")
        )
        ongs: dict[int, dict] = {}
        for offer in offers:
            row = ongs.setdefault(offer.ong_id, {"ong": offer.ong, "offers": [], "finished": True})
            row["offers"].append(offer)
            row["finished"] = row["finished"] and offer.finished_at is not None
        # Process variable set by the "Registrar Compromiso Nacional" connector.
        code = str(read_case_variable(emergency, "codigo_compromiso") or "")
        rows.append(
            {
                "emergency": emergency,
                "ongs": list(ongs.values()),
                "finished_count": sum(r["finished"] for r in ongs.values()),
                "commit_label": commit_label(code),
                "no_stock": code == "409",
            }
        )
    return render(request, "emergencies/monitor.html", {"rows": rows})
