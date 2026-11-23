"""High-level services that talk to Bonita from Django views."""

from __future__ import annotations

import logging
import time

import httpx
from django.db import transaction

from apps.emergencies.models import Emergency, EmergencyStatus
from apps.offers.api import ConsolidatedOfferSerializer
from apps.offers.models import Assignment, Notification, Offer, OfferStatus

from .client import BonitaClient, BonitaError
from .models import ProcessInstance

logger = logging.getLogger(__name__)


def start_emergency_process(
    emergency: Emergency, username: str = None, password: str = None
) -> ProcessInstance:
    from django.conf import settings

    instance, _ = ProcessInstance.objects.get_or_create(emergency=emergency)
    try:
        # Inyectamos el usuario real
        with BonitaClient(username=username, password=password) as client:
            process_numeric_id = client.get_process_id_by_name(settings.BONITA_PROCESS_ID)
            case_id = client.start_process(
                process_numeric_id,
                {
                    "emergencia_id_input": emergency.pk,
                    "duracion_minutos_input": int(emergency.convocatoria_window_minutes),
                },
            )
        instance.bonita_case_id = case_id
        instance.status = "started"
        instance.last_error = ""
        instance.save(update_fields=["bonita_case_id", "status", "last_error", "updated_at"])

        time.sleep(1)

        # Le pasamos las credenciales también al autocompletado de la primera tarea
        advance_registration_task(emergency, username=username, password=password)

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning("Bonita start_process failed for emergency %s: %s", emergency.pk, exc)
        instance.status = "error"
        instance.last_error = str(exc)
        instance.save(update_fields=["status", "last_error", "updated_at"])
    return instance


def advance_registration_task(
    emergency: Emergency, username: str = None, password: str = None
) -> None:
    try:
        instance = emergency.bonita_instance
        if not instance.bonita_case_id:
            return

        # Inyectamos el usuario real
        with BonitaClient(username=username, password=password) as client:
            try:
                task_id = client.get_task_for_case_with_retries(
                    case_id=str(instance.bonita_case_id), task_name="Registrar Emergencia"
                )

                current_user_id = client.get_current_user_id()
                client.assign_task(task_id, current_user_id)
                client.execute_task(task_id=task_id)
                logger.info(
                    "Tarea de registro auto-completada en Bonita para emergency %s", emergency.pk
                )

            except BonitaError:
                logger.warning(
                    "No se encontro la tarea 'Registrar Emergencia' para el caso %s",
                    instance.bonita_case_id,
                )

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning(
            "Error al autocompletar tarea de registro en Bonita para emergency %s: %s",
            emergency.pk,
            exc,
        )


def advance_lot_publication(
    emergency: Emergency, username: str = None, password: str = None
) -> None:
    try:
        instance = emergency.bonita_instance
        if not instance.bonita_case_id:
            return

        # Inyectamos el usuario real
        with BonitaClient(username=username, password=password) as client:
            tasks = client.get_pending_tasks()
            target_task = None
            for task in tasks:
                if (
                    str(task.get("caseId")) == str(instance.bonita_case_id)
                    and task.get("name")
                    == "Revisar informacion y desglosar en Lotes de Necesidades"
                ):
                    target_task = task
                    break

            if target_task:
                task_id = target_task["id"]
                current_user_id = client.get_current_user_id()

                client.assign_task(task_id, current_user_id)
                client.execute_task(task_id=task_id)
                logger.info("Tarea de lotes completada en Bonita para emergency %s", emergency.pk)
            else:
                logger.warning(
                    "No se encontro la tarea 'Revisar informacion...' para el caso %s",
                    instance.bonita_case_id,
                )

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning(
            "Error al avanzar tarea de lotes en Bonita para emergency %s: %s", emergency.pk, exc
        )


# Bonita human task names. They must match app/diagrams/RescueSync_BPM-1.0.proc exactly.
TASK_LOTS = "Revisar informacion y desglosar en Lotes de Necesidades"
TASK_DECIDE = "Decidir Curso de Accion"
TASK_ADJUDICATE = "Seleccionar y Adjudicar Ofertas"
TASK_MONITOR = "Monitorear tareas"
TASK_FINISH = "Recibe notificacion y marca actividades finalizadas"

# Shown to the user when a Bonita call fails; the technical detail goes to the log only.
PROCESS_WARNING = (
    "Se guardo el cambio, pero hubo un problema al avanzar el proceso. Avisa al administrador."
)


def bonita_credentials(request) -> dict:
    """Bonita credentials the login stored in the session (empty: settings defaults)."""
    return {
        "username": request.session.get("bonita_username"),
        "password": request.session.get("bonita_password"),
    }


def complete_task(
    emergency: Emergency,
    task_name: str,
    contract: dict | None = None,
    username: str | None = None,
    password: str | None = None,
) -> bool:
    """Claim and execute `task_name` on the emergency's case as the given Bonita user.

    Best-effort like the rest of the integration: a failure is logged and stored on the
    ProcessInstance, and the caller keeps going. Returns True when Bonita accepted the task.
    """
    instance = (
        ProcessInstance.objects.filter(emergency=emergency).exclude(bonita_case_id="").first()
    )
    if instance is None:
        return False
    try:
        with BonitaClient(username=username, password=password) as client:
            task_id = client.get_task_for_case_with_retries(instance.bonita_case_id, task_name)
            client.assign_task(task_id, client.get_current_user_id())
            client.execute_task(task_id, contract)
    except (BonitaError, httpx.HTTPError) as exc:
        logger.warning("Bonita task %r failed for emergency %s: %s", task_name, emergency.pk, exc)
        instance.status = "error"
        instance.last_error = f"{task_name}: {exc}"
        instance.save(update_fields=["status", "last_error", "updated_at"])
        return False
    instance.status = "started"
    instance.last_error = ""
    instance.save(update_fields=["status", "last_error", "updated_at"])
    return True


def read_case_variable(emergency: Emergency, name: str) -> str | None:
    """Best-effort read of a process variable of the emergency's open case (service account)."""
    instance = (
        ProcessInstance.objects.filter(emergency=emergency).exclude(bonita_case_id="").first()
    )
    if instance is None:
        return None
    try:
        with BonitaClient() as client:
            return client.get_case_variable(instance.bonita_case_id, name)
    except (BonitaError, httpx.HTTPError) as exc:
        logger.warning(
            "Bonita variable %r unavailable for emergency %s: %s", name, emergency.pk, exc
        )
        return None


def fetch_archived_flow_nodes() -> list[dict] | None:
    """Archived flow nodes of all cases (service account), or None when Bonita is unavailable."""
    try:
        with BonitaClient() as client:
            return client.get_archived_flow_nodes()
    except (BonitaError, httpx.HTTPError) as exc:
        logger.warning("Bonita archived flow nodes unavailable: %s", exc)
        return None


def consolidated_payload(emergency: Emergency, offer_status: str | None = None) -> dict:
    """Offers of an emergency in the shape the national API validates and commits.

    By default leaves out drafts and withdrawn offers. The national API requires quantities
    >= 1, so empty offers and empty lots are left out too.
    """
    offers = (
        Offer.objects.filter(
            lot__emergency=emergency,
            lot__quantity_required__gte=1,
            quantity_committed__gte=1,
        )
        .select_related("lot", "ong")
        .prefetch_related("partners__ong")
        .order_by("pk")
    )
    if offer_status is not None:
        offers = offers.filter(status=offer_status)
    else:
        offers = offers.exclude(status__in=[OfferStatus.DRAFT, OfferStatus.WITHDRAWN])
    return {
        "emergency_id": emergency.id,
        "status": emergency.status,
        "severity": emergency.severity,
        "total_lots": emergency.lots.count(),
        "lots": list(
            emergency.lots.filter(quantity_required__gte=1).values(
                "id", "resource_type", "quantity_required"
            )
        ),
        "offers": ConsolidatedOfferSerializer(offers, many=True).data,
    }


@transaction.atomic
def apply_validation_result(emergency: Emergency, result: dict) -> int:
    """Store the national validation on the offers and route the emergency like Bonita does.

    Enabled offers (primary or support) become validated, not enabled ones rejected. The
    emergency waits for the operator when every lot is covered, else for the coordinator.
    Idempotent: Bonita may retry. Returns the number of offers updated.
    """
    profiles = {p["offer_id"]: p for p in result["offers"]}
    offers = list(
        Offer.objects.select_for_update().filter(
            lot__emergency=emergency,
            pk__in=profiles,
            status__in=[OfferStatus.SUBMITTED, OfferStatus.VALIDATED, OfferStatus.REJECTED],
        )
    )
    for offer in offers:
        profile = profiles[offer.pk]
        offer.assignment = profile["assignment"]
        offer.quantity_enabled = profile["quantity_enabled"]
        offer.validation_reasons = profile["reasons"]
        offer.status = (
            OfferStatus.REJECTED
            if profile["assignment"] == Assignment.NOT_ENABLED
            else OfferStatus.VALIDATED
        )
    Offer.objects.bulk_update(
        offers, ["assignment", "quantity_enabled", "validation_reasons", "status"]
    )
    emergency.status = (
        EmergencyStatus.AWAITING_ADJUDICATION
        if result["all_lots_covered"]
        else EmergencyStatus.AWAITING_DECISION
    )
    emergency.save(update_fields=["status", "updated_at"])
    return len(offers)


# National commitment answers that mean the resources were reserved.
COMMITTED_CODES = (200, 201)
# Stored when the national answer carries no shortfall detail (5xx, timeout, reused ids).
UNKNOWN_SHORTFALL = {"offer_id": None}


@transaction.atomic
def apply_commitment_result(emergency: Emergency, status_code: int | None, body) -> None:
    """Route the emergency like the Bonita gateway after "Registrar Compromiso Nacional".

    Reserved: the stored shortage is cleared. Anything else sends the emergency back to the
    operator's adjudication: the offers the national validation enabled are selectable again,
    the shortage is stored for the adjudication screen and the adjudicated ONGs are notified.
    The caller checks that the emergency is adjudicated.
    """
    if status_code in COMMITTED_CODES:
        emergency.commitment_shortfalls = []
        fields = ["commitment_shortfalls", "updated_at"]
        commitments = body.get("commitments") if isinstance(body, dict) else None
        split = [
            c
            for c in commitments or []
            if isinstance(c, dict) and isinstance(c.get("quantity"), int)
        ]
        # A retried commit answers with no new rows: keep the split the first one stored.
        if split:
            emergency.national_commitments = split
            fields.append("national_commitments")
        emergency.save(update_fields=fields)
        return

    shortfalls = body.get("shortfalls") if isinstance(body, dict) else None
    shortfalls = [s for s in shortfalls or [] if isinstance(s, dict)] or [UNKNOWN_SHORTFALL]
    offers = Offer.objects.select_for_update().filter(
        lot__emergency=emergency,
        status__in=[OfferStatus.ADJUDICATED, OfferStatus.REJECTED],
        assignment__in=[Assignment.PRIMARY, Assignment.SUPPORT],
    )
    adjudicated = {}
    for offer in offers.filter(status=OfferStatus.ADJUDICATED).select_related("ong", "lot"):
        adjudicated.setdefault(offer.ong, []).append(offer)
    reason = (
        "el Sistema Nacional no tenia stock suficiente"
        if shortfalls != [UNKNOWN_SHORTFALL]
        else "el Sistema Nacional no pudo reservar los recursos"
    )
    for ong, ong_offers in adjudicated.items():
        listed = ", ".join(
            f"#{o.pk} ({o.lot.get_resource_type_display()} x{o.quantity_committed})"
            for o in ong_offers
        )
        noun = "tu oferta" if len(ong_offers) == 1 else "tus ofertas"
        Notification.objects.create(
            ong=ong,
            emergency=emergency,
            selected=None,
            message=(
                f"La adjudicacion de {noun} {listed} para {emergency.zone} quedo sin efecto: "
                f"{reason}. La municipalidad va a volver a adjudicar."
            )[:255],
        )
    offers.update(status=OfferStatus.VALIDATED)
    emergency.status = EmergencyStatus.AWAITING_ADJUDICATION
    emergency.commitment_shortfalls = shortfalls
    emergency.save(update_fields=["status", "commitment_shortfalls", "updated_at"])
