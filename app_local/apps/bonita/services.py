"""High-level services that talk to Bonita from Django views."""

from __future__ import annotations

import logging
import time

import httpx

from apps.emergencies.models import Emergency

from .client import BonitaClient, BonitaError
from .models import ProcessInstance

logger = logging.getLogger(__name__)


def start_emergency_process(emergency: Emergency) -> ProcessInstance:
    """Start a Bonita process instance for the given Emergency.

    Best-effort: any Bonita failure (HTTP error, auth failure, connection
    refused, timeout) is logged and recorded in `last_error` but does NOT
    raise. The local app must keep working even if Bonita is down.
    """
    from django.conf import settings

    instance, _ = ProcessInstance.objects.get_or_create(emergency=emergency)
    try:
        with BonitaClient() as client:
            # buscamos el ID numerico usando el nombre de variable de entorno
            process_numeric_id = client.get_process_id_by_name(settings.BONITA_PROCESS_ID)
            case_id = client.start_process(
                process_numeric_id,
                {
                    # Solo enviamos lo que pide el Contrato de Bonita
                    "emergencia_id_input": emergency.pk,
                    "duracion_minutos_input": int(emergency.convocatoria_window_minutes),
                },
            )
        instance.bonita_case_id = case_id
        instance.status = "started"
        instance.last_error = ""
        instance.save(update_fields=["bonita_case_id", "status", "last_error", "updated_at"])

        # Pausa de 1 segundo para que Bonita termine de crear la tarea
        time.sleep(1)

        # Auto-completamos la primera tarea inmediatamente después de crear el caso
        advance_registration_task(emergency)

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning("Bonita start_process failed for emergency %s: %s", emergency.pk, exc)
        instance.status = "error"
        instance.last_error = str(exc)
        instance.save(update_fields=["status", "last_error", "updated_at"])
    return instance


def advance_lot_publication(emergency: Emergency) -> None:
    """Busca la tarea de desglose de lotes en Bonita y la ejecuta para avanzar el proceso."""
    try:
        instance = emergency.bonita_instance
        if not instance.bonita_case_id:
            logger.warning("Emergency %s no tiene bonita_case_id asignado.", emergency.pk)
            return

        with BonitaClient() as client:
            # 1. Obtenemos todas las tareas listas/pendientes
            tasks = client.get_pending_tasks()

            # 2. Filtramos la tarea especifica de este caso y con ese nombre exacto
            target_task = None
            for task in tasks:
                if (
                    str(task.get("caseId")) == str(instance.bonita_case_id)
                    and task.get("name") == "Revisar informacion y desglosar en Lotes de Necesidades"
                ):
                    target_task = task
                    break

            # 3. Si la encontramos, la asignamos y luego la ejecutamos
            if target_task:
                task_id = target_task["id"]
                
                # A. Buscamos nuestro ID de usuario (walter.bates)
                current_user_id = client.get_current_user_id()
                
                # B. Nos asignamos la tarea
                client.assign_task(task_id, current_user_id)
                logger.info(f"Tarea {task_id} asignada al usuario {current_user_id}")
                
                # C. Ahora sí, la ejecutamos sin que Bonita explote
                client.execute_task(task_id=task_id)
                logger.info("Tarea de lotes completada en Bonita para emergency %s", emergency.pk)
            else:
                logger.warning(
                    "No se encontro la tarea 'Revisar informacion...' para el caso %s",
                    instance.bonita_case_id,
                )

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning("Error al avanzar tarea de lotes en Bonita para emergency %s: %s", emergency.pk, exc)


def advance_registration_task(emergency: Emergency) -> None:
    """Busca la primera tarea 'Registrar Emergencia' y la auto-completa inmediatamente."""
    try:
        instance = emergency.bonita_instance
        if not instance.bonita_case_id:
            logger.warning("Emergency %s no tiene bonita_case_id asignado.", emergency.pk)
            return

        with BonitaClient() as client:
            # 1. Obtenemos todas las tareas listas/pendientes
            tasks = client.get_pending_tasks()

            # 2. Filtramos la tarea especifica de este caso
            target_task = None
            for task in tasks:
                if (
                    str(task.get("caseId")) == str(instance.bonita_case_id)
                    and task.get("name") == "Registrar Emergencia"
                ):
                    target_task = task
                    break

            # 3. Si la encontramos, la asignamos y la ejecutamos
            if target_task:
                task_id = target_task["id"]
                current_user_id = client.get_current_user_id()
                
                client.assign_task(task_id, current_user_id)
                client.execute_task(task_id=task_id)
                logger.info("Tarea de registro auto-completada en Bonita para emergency %s", emergency.pk)
            else:
                logger.warning(
                    "No se encontro la tarea 'Registrar Emergencia' para el caso %s",
                    instance.bonita_case_id,
                )

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning("Error al autocompletar tarea de registro en Bonita para emergency %s: %s", emergency.pk, exc)