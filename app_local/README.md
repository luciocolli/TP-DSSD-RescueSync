# RescueSync — App Local (Django)

Plataforma web local que implementa los formularios y logica de negocio del flujo BPM modelado en Bonita para coordinar la respuesta ante desastres naturales entre municipios, un centro coordinador regional, ONGs y auditores.

Stack: **Django 5.1 + DRF + HTMX 2 + Tailwind (CDN) + PostgreSQL 16 + uv**.

El orquestador BPM (timer events, compuertas, caminos alternativos) vive en Bonita; esta app solo persiste ofertas localmente y expone el endpoint que Bonita consume al vencer el temporizador.

---

## Quickstart

```bash
# 1) Levantar PostgreSQL
make up

# 2) Instalar deps
make install

# 3) Copiar env y editar secretos
cp .env.example .env

# 4) Migrar
make migrate

# 5) Cargar dataset demo completo (RBAC + municipios + ONGs + usuarios + emergencias + lotes + ofertas + ProcessInstances)
make seed

# 6) Correr server
make run
```

Login en: <http://localhost:8000/accounts/login/>

---

## Demo seed y usuarios de prueba

`make seed` corre `python manage.py seed_demo`, que genera en una sola transaccion:

- 3 municipios de Buenos Aires (La Plata, Quilmes, Pergamino)
- 4 ONGs (Cruz Roja, Caritas, Medicos Sin Fronteras, Bomberos Voluntarios La Plata) con certificaciones e inventario
- 2 consorcios de ONGs con miembros y reparto de porcentajes
- 5 emergencias (una por cada status del flujo: registrada, lotes publicados, esperando validacion, adjudicada, cerrada) con 10 lotes entre todas
- 11 ofertas distribuidas en todos los estados (draft, submitted, validated, rejected, adjudicated, withdrawn), con mezcla de ofertas individuales y de consorcio
- 4 `OfferVersion` (2 ofertas con v1 + v2 para demostrar trazabilidad)
- 5 `ProcessInstance` (vía `start_emergency_process`, que es best-effort — ver nota sobre Bonita mas abajo)

El comando es **idempotente**: correrlo dos veces no duplica nada. `make seed-reset` borra solo los registros del seed (los datos cargados manualmente via `/admin/` no se tocan) y los regenera.

### Credenciales demo

Todos los usuarios demo comparten la password **`rescuesync1234`**.

| Usuario | Rol | Alcance | Que ve |
|---|---|---|---|
| `admin` | superuser | acceso total | todo, incluyendo `/admin/` |
| `op_laplata` | Operador Municipal | Municipalidad de La Plata | 2 emergencias registradas por el |
| `op_quilmes` | Operador Municipal | Municipalidad de Quilmes | 2 emergencias registradas por el |
| `op_pergam` | Operador Municipal | Municipalidad de Pergamino | 1 emergencia registrada por el |
| `coord_nacional` | Centro Coordinador Regional | todo el pais | todas las emergencias, lotes y ofertas; dashboard de supervision |
| `rep_cruz_roja` | Representante de ONG | Cruz Roja Argentina | 4 ofertas propias + 1 via consorcio; inventario y certificaciones de la ONG |
| `rep_caritas` | Representante de ONG | Caritas Argentina | 1 oferta propia adjudicada en E4 |
| `rep_msf` | Representante de ONG | Medicos Sin Fronteras | 3 ofertas propias (submitted, validated, adjudicated) |
| `rep_bomberos` | Representante de ONG | Bomberos Voluntarios La Plata | 2 ofertas via Consorcio Delta (consorcio donde son lead) |
| `auditor` | Auditor / Directivo | todo el pais | dashboard read-only con KPIs y breakdowns |

### Flujo recomendado para probar la app

1. Login como `op_laplata` -> crear una emergencia nueva desde `/emergencies/new/`. Veras que las emergencias existentes filtran por su municipio.
2. Login como `coord_nacional` -> entrar a esa emergencia, desglosar lotes, publicarlos.
3. Login como `rep_cruz_roja` -> cargar una oferta para uno de los lotes dentro de la ventana de convocatoria.
4. Login como `coord_nacional` de nuevo -> validar la oferta y luego adjudicarla.
5. Login como `auditor` -> ver el dashboard con los KPIs actualizados (totales por status, % de ofertas via consorcio, etc.).

### Nota sobre Bonita

`make seed` llama a `apps.bonita.services.start_emergency_process()` por cada emergencia, que intenta arrancar el caso BPM en Bonita via HTTP. Si Bonita **no esta corriendo** localmente (caso normal en dev), el comando no falla: las 5 `ProcessInstance` se guardan igual con `status="error"` y `last_error` poblado, que es exactamente lo que muestra la vista `bonita:case_list` en condiciones reales de desarrollo.

Para que las `ProcessInstance` queden con `status="started"` hay que:

1. Levantar Bonita (no incluido en este repo — ver documentacion del modulo `app/`).
2. Configurar `BONITA_URL`, `BONITA_USERNAME`, `BONITA_PASSWORD` y `BONITA_PROCESS_ID` en `.env`.
3. Correr `make seed-reset` para regenerar el dataset.

---

## Roles (RBAC estricto)

| Rol | Acceso |
|---|---|
| **Operador Municipal** | Registrar emergencias, ver lotes propios, seleccionar/adjudicar ofertas validadas |
| **Centro Coordinador Regional** | Revisar emergencias, desglosar en lotes, publicar convocatoria, monitorear ejecucion |
| **Representante de ONG** | Cargar/editar ofertas dentro de la ventana, gestionar inventario, marcar actividades finalizadas |
| **Auditor / Directivo** | Solo lectura: dashboard con KPIs, exportacion de datos |

El campo `User.role` mapea 1:1 con un `Group` de Django. Decorador `@role_required(...)` para vistas y `IsInRole` permission para DRF.

---

## Arquitectura

```
app_local/
├── config/         # settings, urls, wsgi/asgi (Django project)
├── apps/
│   ├── accounts/       # User custom, Municipality, RBAC decorator
│   ├── emergencies/    # Emergency, Lot
│   ├── organizations/  # ONG, Certification, InventoryItem
│   ├── offers/         # Offer, OfferVersion, Consortium, ConsortiumMember
│   ├── bonita/         # Cliente REST Bonita + webhooks + ProcessInstance
│   └── dashboard/      # Vistas auditor (KPIs, sin modelos)
├── templates/      # base.html + templates por app
├── static/         # CSS/JS propios (Tailwind via CDN en base.html)
└── media/          # uploads
```

### Comunicacion con Bonita

- **Salida**: al crear `Emergency`, `apps.bonita.services.start_emergency_process()` llama `POST /bonita/API/bpm/process/{processId}/instantiation` con variables (`emergency_id`, `severity`, `municipality_id`).
- **Entrada**: Bonita llama `GET /api/emergencies/<id>/offers/` (DRF) cuando vence el timer para obtener el consolidado de ofertas y luego invoca la API Nacional cloud para validar y bloquear.
- **Estado**: `bonita.ProcessInstance` guarda el `case_id` local ↔ Bonita.

### Endpoints clave

| Path | Metodo | Rol | Que hace |
|---|---|---|---|
| `/` | GET | cualquier auth | redirige al dashboard del rol |
| `/emergencies/` | GET/POST | Operador Municipal | listar / crear emergencias |
| `/emergencies/<id>/lots/` | POST | Coordinador | desglosar lotes |
| `/offers/` | GET/POST | Representante ONG | listar / crear ofertas (con ventana temporal) |
| `/offers/<id>/edit/` | GET/POST | Representante ONG | editar oferta (ventana abierta) |
| `/api/emergencies/<id>/offers/` | GET | Bonita (token interno) | JSON consolidado para Bonita |
| `/bonita/webhook/<instance_id>/` | POST | Bonita | callback de avance de proceso |
| `/dashboard/` | GET | Auditor | KPIs y exportacion |

---

## Convenciones

- **Apps** viven en `apps/` (no en raiz): prefijo `apps.` en imports.
- **Modelos**: `User` custom; todo FK tiene `related_name` explicito.
- **Tests**: pytest, una carpeta `tests/` por app con archivos `test_models.py`, `test_views.py`, `test_api.py`.
- **Settings**: 100% por env vars (`django-environ`); nunca secretos en repo.
- **No** agregamos dependencias nuevas sin justificar; stdlib + DRF + httpx + Django alcanza para Entrega 2.

Ver `AGENTS.md` (raiz del repo) para reglas completas orientadas a agentes.
