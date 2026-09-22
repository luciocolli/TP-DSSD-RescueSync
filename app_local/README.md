# RescueSync — App Local (Django)

Plataforma web local que implementa los formularios y logica de negocio del flujo BPM modelado en Bonita para coordinar la respuesta ante desastres naturales entre municipios, un centro coordinador regional, ONGs y auditores.

Stack: **Django 5.1 + DRF + HTMX 2 + Tailwind (CDN) + PostgreSQL 16 + uv**.

El orquestador BPM (timer events, compuertas, caminos alternativos) vive en Bonita; esta app solo persiste ofertas localmente y expone el endpoint que Bonita consume al vencer el temporizador.

---

## Quickstart

```bash
# 1) Levantar PostgreSQL
docker compose up -d db

# 2) Instalar deps (uv)
uv sync

# 3) Copiar env y editar secretos
cp .env.example .env

# 4) Migrar
uv run python manage.py migrate

# 5) Cargar grupos RBAC + datos demo (municipio, etc.)
uv run python manage.py seed_demo

# 6) Crear usuario administrador (NO se crea ninguno automaticamente)
uv run python manage.py createsuperuser

# 7) (Opcional) crear usuarios para los 4 roles via /admin/ y asignarles
#    el grupo correspondiente (Operador Municipal, Coordinador Regional,
#    Representante ONG, Auditor)

# 8) Correr server
uv run python manage.py runserver
```

Login en: <http://localhost:8000/accounts/login/>

> `seed_demo` solo crea los grupos RBAC y un municipio demo. **No crea usuarios**: tenes que correr `createsuperuser` (o crearlos desde `/admin/`) antes de poder iniciar sesion.

Atajos con `make`:

```bash
make up        # docker compose up -d db
make install   # uv sync
make migrate   # makemigrations + migrate
make seed      # datos demo
make run       # runserver
make test      # pytest
make lint      # ruff check + format
make shell     # manage.py shell
```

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
