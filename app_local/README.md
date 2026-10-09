# RescueSync — App Local (Django)

Plataforma web local que implementa los formularios y logica de negocio del flujo BPM modelado en Bonita para coordinar la respuesta ante desastres naturales entre municipios, un centro coordinador regional, ONGs y auditores.

Stack: **Django 5.1 + DRF + HTMX 2 + Tailwind (CDN) + PostgreSQL 16 + uv**.

El orquestador BPM (timer events, compuertas, caminos alternativos) vive en Bonita; esta app persiste emergencias, lotes y ofertas localmente, avanza tareas humanas del proceso y expone el endpoint que Bonita consume al vencer el temporizador.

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

# 5) Cargar geografia (load_georef) + dataset demo completo
make seed

# 6) Correr server
make run
```

Login en: <http://localhost:8000/accounts/login/>

### Variables de entorno (`.env`)

| Variable | Uso |
|---|---|
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | Configuracion base de Django |
| `DATABASE_URL` | PostgreSQL (`postgres://rescuesync:rescuesync@localhost:5432/rescuesync`) |
| `BONITA_URL`, `BONITA_USERNAME`, `BONITA_PASSWORD` | Acceso REST a Bonita (usuario tecnico por defecto) |
| `BONITA_PROCESS_ID` | **Nombre** del proceso en Bonita; el cliente lo resuelve al id numerico |
| `BONITA_API_TOKEN` | Token esperado en el header `X-Internal-Token` del callback de Bonita |
| `BONITA_TIMEOUT_SECONDS` | Opcional, timeout HTTP hacia Bonita (default 10) |

### Autenticacion

`AUTHENTICATION_BACKENDS` prueba primero `BonitaAuthBackend` y luego `ModelBackend`:

- **Con Bonita corriendo**: el login se valida contra Bonita con las mismas credenciales. Se mapea el rol de Bonita al rol local (`BONITA_ROLE_MAP`; un rol desconocido pasa a `auditor`), se crea o actualiza el usuario Django y las credenciales Bonita quedan en la sesion para que las tareas del proceso se ejecuten como ese usuario. Requiere desplegar en Bonita los usuarios de `app/organizations/RescueSync.xml`.
- **Sin Bonita (o credenciales no validas en Bonita)**: el backend devuelve `None` y se usa `ModelBackend`, por lo que los usuarios demo entran con `bpm`. En ese caso no hay credenciales Bonita en sesion y las llamadas al proceso se hacen con el usuario tecnico de `.env`.
- Un usuario creado por login Bonita no tiene ONG asignada hasta que se la asigne un administrador en `/admin/`; sin ONG un representante no puede cargar ofertas.

---

## Demo seed y usuarios de prueba

`make seed` corre `python manage.py seed_demo`, que genera en una sola transaccion:

- Grupos RBAC (si no existen) y, si la tabla de localidades esta vacia, la carga de `load_georef` (`make seed` la corre antes de todos modos)
- 3 municipios de Buenos Aires (La Plata, Quilmes, Pergamino)
- 4 ONGs (Cruz Roja, Caritas, Medicos Sin Fronteras, Bomberos Voluntarios La Plata) con 8 certificaciones y 13 items de inventario
- 11 usuarios (1 superusuario, 3 operadores, 1 coordinador, 4 representantes, 2 auditores: sistema.nacional y auditor.directivo); cada representante queda vinculado a exactamente una ONG via `User.ong`
- 5 emergencias (una por cada status del flujo: registrada, lotes publicados, esperando validacion, adjudicada, cerrada), cada una con provincia y localidad de Georef, y 10 lotes entre todas
- 12 ofertas distribuidas en todos los estados (draft, submitted, validated, rejected, adjudicated, withdrawn). La ONG del representante es la duena de la oferta (`Offer.ong`). Las ofertas no etiquetan ONGs participantes: el consorcio es implicito, son las ONGs con ofertas en la misma emergencia (la emergencia de Quilmes, con lotes publicados, tiene ofertas de Cruz Roja, MSF y Caritas)
- 4 `OfferVersion` (2 ofertas con v1 + v2 para demostrar trazabilidad)
- 5 `ProcessInstance` (vía `start_emergency_process`, que es best-effort — ver nota sobre Bonita mas abajo)

El comando es **idempotente**: correrlo dos veces no duplica nada. `make seed-reset` vacia la base de datos completa (`manage.py flush`: borra todos los registros, incluidos los cargados a mano, sesiones y georef; las tablas y migraciones quedan) y vuelve a cargar georef y el seed desde cero. `seed_demo --reset` sigue disponible para borrar solo los registros del seed.

### Credenciales demo

Todos los usuarios demo comparten la password **`bpm`**, la misma que los usuarios de Bonita. Los usuarios replican `app/organizations/RescueSync.xml` (mas `admin`, que existe solo en Django), asi las mismas credenciales sirven con y sin Bonita.

Despues de actualizar desde una version anterior del seed, correr `make seed-reset` una vez (elimina los usuarios del seed anterior). En Bonita hay que redesplegar la organizacion desde Studio y mapear los actores por rol o grupo, para que los usuarios nuevos sean candidatos de las tareas.

| Usuario | Rol | Alcance | Que ve |
|---|---|---|---|
| `admin` | superuser | acceso total | todo, incluyendo `/admin/` |
| `operador.municipal` | Operador Municipal | Municipalidad de La Plata | 2 emergencias registradas por el |
| `operador.quilmes` | Operador Municipal | Municipalidad de Quilmes | 2 emergencias registradas por el |
| `operador.pergamino` | Operador Municipal | Municipalidad de Pergamino | 1 emergencia registrada por el |
| `coordinador.regional` | Centro Coordinador Regional | todo el pais | todas las emergencias, lotes y ofertas; dashboard de supervision |
| `representante.ong` | Representante de ONG | Cruz Roja Argentina | 5 ofertas propias (2 submitted, 1 draft, 1 validated, 1 rejected) |
| `representante.caritas` | Representante de ONG | Caritas Argentina | 2 ofertas propias (1 adjudicated, 1 submitted en Quilmes) |
| `representante.msf` | Representante de ONG | Medicos Sin Fronteras | 3 ofertas propias (withdrawn, submitted, adjudicated) |
| `representante.bomberos` | Representante de ONG | Bomberos Voluntarios La Plata | 2 ofertas propias (1 validated, 1 adjudicated) |
| `sistema.nacional` | Sistema Nacional (rol local auditor) | todo el pais | solo lectura, igual que el auditor |
| `auditor.directivo` | Auditor / Directivo | todo el pais | emergencias, ofertas y casos Bonita en solo lectura; dashboard con totales y desgloses por estado |

### Flujo recomendado para probar la app

1. Login como `operador.municipal` -> crear una emergencia nueva desde `/emergencies/new/` (tipo, severidad, provincia -> localidad, ventana de convocatoria). El listado solo muestra las emergencias de su municipio.
2. Login como `coordinador.regional` -> entrar a esa emergencia y cargar lotes desde "agregar lotes". Al guardar el primer lote la emergencia pasa a "lotes publicados" y se avanza la tarea de Bonita.
3. Login como `representante.ong` -> cargar una oferta para un lote de una emergencia en "lotes publicados". Al elegir el lote, a la derecha se ven en solo lectura las ofertas de las otras ONGs para esa emergencia. Se puede editar (genera una nueva version) mientras la emergencia siga en ese estado.
4. Cuando vence el timer, Bonita consulta `GET /api/emergencies/<id>/offers/` y la emergencia pasa a "esperando validacion" (se puede simular con `curl` y el header `X-Internal-Token`).
5. Login como `auditor.directivo` -> ver el dashboard (totales, emergencias y ofertas por estado, % de emergencias con ofertas de 2 o mas ONGs) y `/bonita/cases/`.

La validacion y adjudicacion de ofertas no tiene pantalla propia: hoy los estados `validated`/`adjudicated` se ven en los datos del seed o se modifican desde `/admin/`.

### Nota sobre Bonita

`make seed` llama a `apps.bonita.services.start_emergency_process()` por cada emergencia, que intenta arrancar el caso BPM en Bonita via HTTP. Si Bonita **no esta corriendo** localmente (caso normal en dev), el comando no falla: las 5 `ProcessInstance` se guardan igual con `status="error"` y `last_error` poblado, que es lo que muestra `/bonita/cases/` en ese escenario.

Para que las `ProcessInstance` queden con `status="started"` hay que:

1. Levantar Bonita y desplegar el proceso de `app/` (ver documentacion del modulo `app/`).
2. Configurar `BONITA_URL`, `BONITA_USERNAME`, `BONITA_PASSWORD` y `BONITA_PROCESS_ID` (nombre del proceso) en `.env`.
3. Correr `make seed-reset` para regenerar el dataset.

---

## Roles (RBAC estricto)

| Rol | Acceso |
|---|---|
| **Operador Municipal** | Registrar emergencias y ver las de su municipio, consultar ONGs |
| **Centro Coordinador Regional** | Ver todas las emergencias y ofertas, desglosar en lotes, ver casos Bonita y dashboard |
| **Representante de ONG** | Cargar/editar ofertas de su ONG dentro de la ventana, ver de solo lectura las ofertas de otras ONGs en la misma emergencia, ver dashboard y datos de ONGs |
| **Auditor / Directivo** | Solo lectura: emergencias, ofertas, casos Bonita y dashboard |

Pendiente (no implementado en la UI): seleccion/adjudicacion de ofertas por el operador, gestion de inventario por la ONG, marcado de actividades finalizadas y exportacion de datos.

El campo `User.role` mapea 1:1 con un `Group` de Django. Decorador `@role_required(...)` para vistas y `IsInRole` permission para DRF (los viewsets de `/api/` hoy solo exigen usuario autenticado).

---

## Arquitectura

```
app_local/
├── config/         # settings, urls, wsgi/asgi (Django project)
├── apps/
│   ├── accounts/       # User custom, Municipality, RBAC, BonitaAuthBackend, seed_demo
│   ├── geo/            # Province, Locality (datos Georef), load_georef, parcial HTMX
│   ├── emergencies/    # Emergency, Lot
│   ├── organizations/  # ONG, Certification, InventoryItem
│   ├── offers/         # Offer, OfferVersion, parcial HTMX de ofertas de otras ONGs
│   ├── bonita/         # BonitaClient, services, ProcessInstance, callback y casos
│   └── dashboard/      # Vistas de solo lectura (totales y desgloses, sin modelos)
├── templates/      # base.html + templates por app
├── tests/          # checks de todo el proyecto (test_config.py)
├── static/         # CSS/JS propios (Tailwind via CDN en base.html)
└── media/          # uploads
```

### Comunicacion con Bonita

Todo el HTTP vive en `apps.bonita.client.BonitaClient`; las llamadas de proceso son best-effort (un fallo no bloquea la UI).

- **Alta de emergencia**: `start_emergency_process()` resuelve el id del proceso por nombre (`BONITA_PROCESS_ID`), lo instancia con los inputs de contrato `emergencia_id_input` y `duracion_minutos_input`, y ejecuta automaticamente la tarea humana "Registrar Emergencia". Si falla, la `ProcessInstance` queda con `status="error"` y `last_error`.
- **Carga de lotes**: al guardar lotes en una emergencia "registrada", pasa a "lotes publicados" y `advance_lot_publication()` ejecuta la tarea "Revisar informacion y desglosar en Lotes de Necesidades".
- **Entrada**: al vencer el timer Bonita llama `GET /api/emergencies/<id>/offers/` (header `X-Internal-Token` = `BONITA_API_TOKEN`) y recibe el consolidado de ofertas (ademas de `severity` y `lots`, y por oferta `ong_tax_id`; ya no se envia `partner_tax_ids`, que la API nacional toma como `[]`). Bonita reenvia ese payload tal cual a la API nacional (`POST /api/validations/` y `/api/emergencies/<id>/commitments/`). Por defecto excluye ofertas en borrador, retiradas o con cantidad 0, y lotes con cantidad requerida 0; `?status=<estado>` filtra por estado (ej. `adjudicated`; estado desconocido: 400). Efecto lateral: una emergencia en "lotes publicados" pasa a "esperando validacion", lo que cierra la recepcion de ofertas.
- **Estado**: `bonita.ProcessInstance` vincula cada emergencia con su caso Bonita.
- **Identidad**: si la sesion tiene credenciales Bonita (login via Bonita), las tareas se ejecutan con ese usuario; si no, con `BONITA_USERNAME`/`BONITA_PASSWORD`.

### Formularios

- **Emergencia**: tipo de desastre, severidad, provincia -> localidad, descripcion y ventana de convocatoria (minutos). La localidad se carga por HTMX desde `/geo/localities/`; los datos salen de `apps/geo/data/georef.json` (cargado por `load_georef`).
- **Lotes**: tipo de recurso, cantidad requerida y notas; se pueden cargar varios en una sola pantalla.
- **Oferta**: emergencia -> lote, cantidad comprometida y notas. La ONG duena es la del representante que la carga. El select de emergencia lista solo las que estan en "lotes publicados"; al elegirla, el select de lote de al lado se carga por HTMX (`/offers/lots/?emergency=<id>`) con los lotes de esa emergencia, y un panel de solo lectura (HTMX, `/offers/other/?emergency=<id>`) muestra las ofertas de las otras ONGs en esa emergencia (cargadas, validadas o adjudicadas; ONG, recurso, cantidad, estado y notas). El consorcio es implicito: `Emergency.partner_ongs` son las ONGs con ofertas visibles en la emergencia.

### Endpoints clave

Los parciales HTMX (`/offers/lots/`, `/offers/other/`, `/geo/localities/`) solo responden a pedidos con el header `HX-Request: true`; abiertos directo desde el navegador devuelven 404.

| Path | Metodo | Roles | Que hace |
|---|---|---|---|
| `/` | GET | cualquiera | redirige a `/dashboard/` |
| `/accounts/login/`, `/accounts/logout/`, `/accounts/signup/` | GET/POST | publico | sesion y alta de usuarios |
| `/accounts/redirect/` | GET | autenticado | pagina de inicio segun rol |
| `/dashboard/` | GET | auditor, coordinador, representante ONG | totales y desgloses por estado |
| `/emergencies/` | GET | operador, coordinador, auditor | listado (operador: solo su municipio) |
| `/emergencies/new/` | GET/POST | operador | registrar emergencia e iniciar proceso Bonita |
| `/emergencies/<id>/` | GET | operador, coordinador, auditor | detalle con lotes y ofertas |
| `/emergencies/<id>/lots/new/` | GET/POST | coordinador | cargar lotes y avanzar Bonita |
| `/offers/` | GET | representante ONG, coordinador, auditor | listado (representante: solo las de su ONG) |
| `/offers/new/` | GET/POST | representante ONG | crear oferta (emergencia en "lotes publicados") |
| `/offers/lots/?emergency=<id>` | GET | representante ONG | parcial HTMX: lotes de la emergencia (si esta en "lotes publicados") |
| `/offers/other/?emergency=<id>` | GET | representante ONG | parcial HTMX: ofertas de otras ONGs en la emergencia (solo lectura) |
| `/offers/<id>/` | GET | representante ONG (duena), coordinador, auditor | detalle, versiones y otras ONGs en la emergencia |
| `/offers/<id>/edit/` | GET/POST | representante ONG (duena) | editar oferta, genera nueva version |
| `/organizations/`, `/organizations/<id>/` | GET | los 4 roles | ONGs, certificaciones e inventario |
| `/bonita/cases/` | GET | coordinador, auditor | casos Bonita (`ProcessInstance`) |
| `/geo/localities/?province=<id>` | GET | autenticado | parcial HTMX de localidades |
| `/api/auth/token/` | POST | publico | token DRF |
| `/api/emergencies/`, `/api/offers/` | REST (router DRF) | autenticado | CRUD via DRF |
| `/api/emergencies/<id>/offers/` | GET | Bonita (`X-Internal-Token`) | consolidado de ofertas para la API nacional; `?status=<estado>` opcional (ver arriba) |
| `/api/schema/`, `/api/docs/`, `/api/redoc/` | GET | publico | OpenAPI; solo con `DJANGO_DEBUG=true` |
| `/admin/` | - | staff | Django admin |

---

## Convenciones

- **Apps** viven en `apps/` (no en raiz): prefijo `apps.` en imports.
- **Modelos**: `User` custom; todo FK tiene `related_name` explicito.
- **Tests**: pytest, una carpeta `apps/<app>/tests/` por app (`test_*.py` por tema) mas `tests/test_config.py` para chequeos globales (`makemigrations --check`, admin, token). Fixtures compartidas en `conftest.py`. Requiere PostgreSQL corriendo (`make up`); el HTTP hacia Bonita esta bloqueado en tests (fixture autouse `block_bonita_http`). Un test puntual: `uv run pytest apps/offers/tests/test_versioning.py::test_name -q`.
- **Settings**: 100% por env vars (`django-environ`); nunca secretos en repo.
- **Dependencias** (via `uv add`, solo si se justifican): Django, DRF, django-environ, psycopg, httpx, whitenoise y drf-spectacular; dev: pytest, pytest-django y ruff.
