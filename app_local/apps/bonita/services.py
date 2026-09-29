"""High-level services that talk to Bonita from Django views."""

from __future__ import annotations

import logging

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
                },
            )
        instance.bonita_case_id = case_id
        instance.status = "started"
        instance.last_error = ""
        instance.save(update_fields=["bonita_case_id", "status", "last_error", "updated_at"])
    except (BonitaError, httpx.RequestError) as exc:
        logger.warning("Bonita start_process failed for emergency %s: %s", emergency.pk, exc)
        instance.status = "error"
        instance.last_error = str(exc)
        instance.save(update_fields=["status", "last_error", "updated_at"])
    return instance
