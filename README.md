# RescueSync

Plataforma para coordinar la respuesta ante desastres naturales a nivel regional, conectando municipios afectados con organizaciones de rescate, ONGs y entes gubernamentales. Trabajo integrador de **DSSD 2026 - Grupo 17**.

Hoy el repo contiene dos piezas: el **proceso BPM** modelado en Bonita (Entrega 1) y el **esqueleto de la app web local** en Django (Entrega 2). El resto del enunciado queda por desarrollar en entregas futuras.

## Quickstart

La app Django vive en `app_local/`. Para levantar el entorno, instalar dependencias, migrar y correr el seed demo, segui las instrucciones de:

[`app_local/README.md` → Quickstart](app_local/README.md#quickstart)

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

## RBAC (resumen)

| Rol | Acceso principal |
|---|---|
| Operador Municipal | Registrar emergencias, ver lotes propios, seleccionar ofertas validadas |
| Centro Coordinador Regional | Revisar emergencias, desglosar lotes, publicar convocatoria, monitorear ejecucion |
| Representante de ONG | Cargar/editar ofertas dentro de ventana, gestionar inventario, marcar actividades finalizadas |
| Auditor / Directivo | Solo lectura: dashboard con KPIs |

---

## Links utiles

- Enunciado: [`docs/Trabajo integrador 2026.md`](docs/Trabajo%20integrador%202026.md)
- Entrega 1 (BPM + grooming): [`docs/DSSD-Grupo17-Entrega1.md`](docs/DSSD-Grupo17-Entrega1.md)
- README detallado del proyecto Django: [`app_local/README.md`](app_local/README.md)
