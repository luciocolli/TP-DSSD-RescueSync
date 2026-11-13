"""Thin REST client for Bonita BPM.

Auth: bonita uses form-login then a cookie. We cache the cookie per process.
Failures are surfaced as BonitaError so callers can degrade gracefully.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)


class BonitaError(Exception):
    pass


@dataclass
class BonitaClient:
    base_url: str = ""
    username: str = ""
    password: str = ""
    timeout: float = 10.0
    _cookie: str = ""
    _client: httpx.Client | None = None

    def __post_init__(self) -> None:
        self.base_url = self.base_url or settings.BONITA_URL
        self.username = self.username or settings.BONITA_USERNAME
        self.password = self.password or settings.BONITA_PASSWORD
        self.timeout = self.timeout or settings.BONITA_TIMEOUT_SECONDS
        self._client = httpx.Client(base_url=self.base_url, timeout=self.timeout)

    def close(self) -> None:
        if self._client:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    # --- auth ----------------------------------------------------------
    def _login(self) -> None:
        url = f"{self.base_url}/loginservice"
        # Bonita usa x-www-form-urlencoded para el login, por eso usamos 'data=' en vez de 'json='
        payload = {"username": self.username, "password": self.password, "redirect": "false"}
        r = self._client.post(url, data=payload)

        if r.status_code >= 400:
            raise BonitaError(f"Bonita login failed: {r.status_code} {r.text}")
        # httpx guarda automáticamente JSESSIONID y X-Bonita-API-Token en self._client.cookies

    def _headers(self) -> dict[str, str]:
        return {
            "X-Bonita-API-Token": self._get_csrf_token(),
            "Content-Type": "application/json",
            # No necesitamos enviar "Cookie" manualmente; httpx lo hace solo.
        }

    def _get_csrf_token(self) -> str:
        token = self._client.cookies.get("X-Bonita-API-Token")
        if not token:
            self._login()
            token = self._client.cookies.get("X-Bonita-API-Token", "")
        return token

    # --- operations ----------------------------------------------------
    def start_process(self, process_id: str, contract_data: dict) -> str:
        """Start a new case of `process_id`. Returns the caseId."""
        url = f"/API/bpm/process/{process_id}/instantiation"

        # Enviamos 'contract_data' directamente como JSON
        r = self._client.post(
            url,
            json=contract_data,
            headers=self._headers(),
        )
        if r.status_code not in (200, 201):
            raise BonitaError(f"start_process {process_id} failed: {r.status_code} {r.text}")
        case = r.json()
        case_id = str(case.get("caseId") or case.get("id") or "")
        if not case_id:
            raise BonitaError(f"start_process: no caseId in response: {r.text}")
        return case_id

    def get_case_status(self, case_id: str) -> dict:
        url = f"/API/bpm/case/{case_id}"
        r = self._client.get(url, headers=self._headers())  # type: ignore[union-attr]
        r.raise_for_status()
        return r.json()

    def get_process_id_by_name(self, process_name: str) -> str:
        """Busca el proceso por nombre y devuelve su ID numérico interno."""
        # Buscamos el proceso por nombre y nos aseguramos de que esté habilitado
        r = self._client.get(
            "/API/bpm/process",
            params={"s": process_name, "f": "activationState=ENABLED"},
            headers=self._headers(),
        )

        if r.status_code != 200:
            raise BonitaError(f"Error buscando proceso {process_name}: {r.status_code}")

        procesos = r.json()
        if not procesos:
            raise BonitaError(f"No se encontró un proceso habilitado con el nombre: {process_name}")

        # Devolvemos el ID del primer resultado
        return str(procesos[0]["id"])

    def get_pending_tasks(self, user_id: str = None) -> list[dict]:
        """
        Obtiene la lista de tareas humanas pendientes (estado 'ready').
        Si se pasa un user_id (el ID numérico del usuario en Bonita),
        filtra solo las tareas asignadas a ese usuario.
        """
        url = "/API/bpm/humanTask?f=state=ready"

        # Si quieres filtrar por un usuario específico de Bonita
        if user_id:
            url += f"&f=assigned_id={user_id}"

        r = self._client.get(url, headers=self._headers())

        if r.status_code != 200:
            raise BonitaError(f"Error al obtener tareas pendientes: {r.status_code} {r.text}")

        return r.json()

    def execute_task(self, task_id: str, contract_data: dict = None) -> None:
        """
        Completa una tarea humana en Bonita para que el proceso avance.
        `task_id`: El ID numérico de la tarea (se obtiene de get_pending_tasks).
        `contract_data`: El diccionario con los datos del contrato de esa tarea específica.
        """
        url = f"/API/bpm/userTask/{task_id}/execution"

        # Si la tarea no tiene contrato en Bonita, se envía un JSON vacío
        payload = contract_data or {}

        r = self._client.post(url, json=payload, headers=self._headers())

        # Bonita suele devolver 204 (No Content) o 200 cuando la tarea se ejecuta con éxito
        if r.status_code not in (200, 204):
            raise BonitaError(f"Error al completar la tarea {task_id}: {r.status_code} {r.text}")

    def get_current_user_id(self) -> str:
        """Obtiene el ID interno del usuario actual (ej. walter.bates) desde la sesión."""
        url = "/API/system/session/unusedid"
        r = self._client.get(url, headers=self._headers())
        if r.status_code != 200:
            raise BonitaError(f"No se pudo obtener la sesión: {r.status_code}")
        return str(r.json().get("user_id", ""))

    def assign_task(self, task_id: str, user_id: str) -> None:
        """Asigna (reclama) una tarea humana a un usuario específico."""
        url = f"/API/bpm/humanTask/{task_id}"
        payload = {"assigned_id": user_id}

        # Bonita usa PUT para actualizar la tarea
        r = self._client.put(url, json=payload, headers=self._headers())
        if r.status_code != 200:
            raise BonitaError(f"Error al asignar la tarea {task_id}: {r.status_code} {r.text}")

    def get_user_memberships(self, user_id: str) -> list[dict]:
        """Consulta los roles y grupos de un usuario en Bonita."""
        # Se usa 'd=role_id' para que Bonita expanda los detalles del rol en la respuesta
        url = f"/API/identity/membership?f=user_id={user_id}&d=role_id"
        r = self._client.get(url, headers=self._headers())
        if r.status_code == 200:
            return r.json()
        return []

    def get_task_for_case_with_retries(
        self, case_id: str, task_name: str, retries: int = 4, delay: float = 1.0
    ) -> str:
        """
        Busca una tarea pendiente específica para un caso.
        Como Bonita tarda unos milisegundos en generarla, reintenta varias veces.
        """
        import time

        url = f"/API/bpm/humanTask?f=caseId={case_id}&f=name={task_name}&f=state=ready"

        for _attempt in range(retries):
            r = self._client.get(url, headers=self._headers())
            if r.status_code == 200:
                tasks = r.json()
                if tasks:
                    return str(tasks[0]["id"])

            # Si no la encuentra, espera 'delay' segundos y vuelve a intentar
            time.sleep(delay)

        raise BonitaError(f"No se encontro la tarea '{task_name}' para el caso {case_id}")

    def get_case_variable(self, case_id: str, name: str) -> str | None:
        """Value of a process variable of an open case; None when the case or variable is gone."""
        r = self._client.get(f"/API/bpm/caseVariable/{case_id}/{name}", headers=self._headers())
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise BonitaError(f"caseVariable {case_id}/{name} failed: {r.status_code} {r.text}")
        return r.json().get("value")

    def get_archived_flow_nodes(self, count: int = 1000) -> list[dict]:
        """Archived flow nodes of every case (one row per state change), for stage timings.

        shortcut: a single page of `count` rows, enough for a demo; paginate if cases pile up.
        """
        r = self._client.get(
            "/API/bpm/archivedFlowNode", params={"p": 0, "c": count}, headers=self._headers()
        )
        if r.status_code != 200:
            raise BonitaError(f"archivedFlowNode failed: {r.status_code} {r.text}")
        return r.json()
