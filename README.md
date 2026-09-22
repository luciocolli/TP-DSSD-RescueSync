# RescueSync

Plataforma para coordinar la respuesta ante desastres naturales a nivel regional, conectando municipios afectados con organizaciones de rescate, ONGs y entes gubernamentales. Trabajo integrador de **DSSD 2026 - Grupo 17**.

Hoy el repo contiene dos piezas: el **proceso BPM** modelado en Bonita (Entrega 1) y el **esqueleto de la app web local** en Django (Entrega 2). El resto del enunciado queda por desarrollar en entregas futuras.

---

## Directorios

| Carpeta | Que vive aca | Stack / Tecnologia |
|---|---|---|
| **`app/`** | Proyecto Bonita BPM de la Entrega 1. Contiene el proceso `RescueSync_BPM-1.0.proc` con timer events y compuertas alternativas, diagramas, environments y definiciones de organizaciones. **NO TOCAR salvo que la tarea lo pida.** | Bonita Open Solution 7.9+, Maven (`pom.xml`). |
| **`app_local/`** | App web Django con RBAC de 4 roles, modelos de emergencias/lotes/ONGs/ofertas (con versionado), cliente REST para Bonita y endpoint que Bonita consume al disparar su timer. | Django 5.1, DRF, HTMX 2, Tailwind CDN, PostgreSQL 16, uv. |
| **`docs/`** | Enunciado (`Trabajo integrador 2026.md`) y entrega 1 (`DSSD-Grupo17-Entrega1.md`). | Markdown plano. |

Archivos sueltos en la raiz: `pom.xml` (parent Maven del modulo `app/`), `.project` (Eclipse).

---

## Comunicacion Bonita <-> app local

```
+-------------------+   HTTP    +---------------------+   HTTP   +-----------+
|  Bonita BPM       | --------> |  Django (app_local) | <------  |  Browser  |
|  app/             |  timer    |  emergencias + RBAC |  forms   |  HTMX     |
+-------------------+   fires   +---------------------+         +-----------+
                                   |
                          PostgreSQL 16 (docker)
```

- **Salida** (Django -> Bonita): al crear una `Emergency`, `apps.bonita.services.start_emergency_process()` llama `POST /API/bpm/process/<id>/instantiation` con variables del proceso.
- **Entrada** (Bonita -> Django): cuando el timer de Bonita expira, este llama `GET /api/emergencies/<id>/offers/` con header `X-Internal-Token` para recoger el consolidado de ofertas.
- **Estado**: `apps.bonita.ProcessInstance` guarda el `caseId` local para tracking.

---

## Quickstart

### App local (Django)

```bash
cd app_local
make up         # docker compose up -d db
make install    # uv sync
cp .env.example .env
make migrate    # makemigrations + migrate
make seed       # datos demo (RBAC groups + municipio La Plata)
make run        # http://127.0.0.1:8000
```

Atajos: `make test`, `make lint`, `make check`, `make shell`.

### Bonita BPM

Importar `app/` como proyecto Maven en Bonita Studio (7.9+) o en Eclipse con el plugin m2e. El proceso deployable es `app/RescueSync_BPM-1.0.proc`.

---

## RBAC (resumen)

| Rol | Acceso principal |
|---|---|
| Operador Municipal | Registrar emergencias, ver lotes propios, seleccionar ofertas validadas |
| Centro Coordinador Regional | Revisar emergencias, desglosar lotes, publicar convocatoria, monitorear ejecucion |
| Representante de ONG | Cargar/editar ofertas dentro de ventana, gestionar inventario, marcar actividades finalizadas |
| Auditor / Directivo | Solo lectura: dashboard con KPIs |

Implementado en `apps/accounts/` con `User.role` (FK logica) + 4 `auth.Group` sembrados via migracion `0002_rbac_groups`. Decorador `@role_required(...)` para FBV, clase `IsInRole(...)` para DRF.

---

## Tests

```bash
cd app_local && make test   # pytest
cd app_local && make lint   # ruff
```

Hoy hay tests solo en `apps/accounts/tests/test_rbac.py` (RBAC + grupos).

---

## Links utiles

- Enunciado: [`docs/Trabajo integrador 2026.md`](docs/Trabajo%20integrador%202026.md)
- Entrega 1 (BPM + grooming): [`docs/DSSD-Grupo17-Entrega1.md`](docs/DSSD-Grupo17-Entrega1.md)
- README detallado del proyecto Django: [`app_local/README.md`](app_local/README.md)
