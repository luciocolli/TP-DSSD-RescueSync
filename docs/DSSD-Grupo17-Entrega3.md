# DSSD 2026 - Grupo 17 - Entrega 3

**RescueSync: API del Sistema Nacional de Gestión de Recursos y Riesgos**

Semana del 22/10/2026

## Integrantes

- Colli Lucio
- Dias Lourenco Manuel
- García Aragon Alejo
- Panelo Tomas
- Santa Cruz Joaquín

## 1. Servicios entregados

Todas las URLs de este documento parten de una única URL base:

> `BASE_URL = <BASE_URL>`

| Recurso | URL |
|---|---|
| API REST | `<BASE_URL>/api/` |
| Swagger UI (documentación interactiva) | `<BASE_URL>/api/docs/` |
| Esquema OpenAPI 3 (YAML) | `<BASE_URL>/api/schema/` |
| Panel de administración nacional | `<BASE_URL>/admin/` |
| Repositorio | <https://github.com/luciocolli/TP-DSSD-RescueSync> (carpeta `app_sistema_nacional/`) |
| Dockerfile | `app_sistema_nacional/Dockerfile` |
| Docker Compose (PostgreSQL + API) | `app_sistema_nacional/docker-compose.yml` |

Notas:

- El Swagger UI está habilitado también en producción (`DEBUG=false`) porque es parte del entregable.
- En el plan gratuito de Render el servicio se suspende tras un rato sin uso. La primera
  request puede tardar alrededor de un minuto mientras arranca. Las siguientes responden normal.
- El contenedor ejecuta `migrate` al iniciar y sirve la aplicación con gunicorn sobre `$PORT`.

### Ejecución local (alternativa al deploy)

Desde `app_sistema_nacional/`, con Docker y `uv` instalados:

```bash
cp .env.example .env
make up          # PostgreSQL 16 en el puerto 5433
make install     # uv sync
make migrate
make seed        # datos de prueba (sección 4)
make run         # API en http://localhost:8001 (BASE_URL=http://localhost:8001)

# Alternativa todo en contenedores (DJANGO_SECRET_KEY obligatorio en .env):
make up-all      # docker compose up -d --build: db + api en http://localhost:8001
```

## 2. Arquitectura resumida

El Sistema Nacional es una API REST independiente, con base de datos propia. Bonita es su cliente de
sistema y las ONGs pueden auto-registrarse. No conoce la aplicación local: recibe por payload los ids de
emergencia, lote y oferta, y solo persiste lo que le corresponde a nivel nacional. Es decir, el registro de
ONGs, sus certificaciones, su stock y los compromisos de las ofertas adjudicadas. Tal como pide la
directiva 1 del enunciado, no almacena borradores ni ofertas preliminares.

**Stack:** Python 3.12, Django 5.1, Django REST Framework, djangorestframework-simplejwt (JWT),
drf-spectacular (OpenAPI/Swagger), PostgreSQL 16, gunicorn y whitenoise. Se dockeriza con
`python:3.12-slim` y `uv`.

### Modelo de datos

| Entidad | Campos principales | Restricciones |
|---|---|---|
| `ONG` | `tax_id` (CUIT), `name`, `contact_email`, `is_enabled`, `user` | CUIT único. Las ONGs registradas nacen deshabilitadas. |
| `Certification` | `ong`, `resource_type`, `level` (basic / intermediate / advanced), `valid_until` | Vigente si `valid_until` es nulo o no está vencida. |
| `Resource` | `ong`, `resource_type`, `total_quantity`, `committed_quantity` | Único por (ong, resource_type). CHECK `committed_quantity <= total_quantity`. |
| `Commitment` | `emergency_id`, `offer_id`, `resource`, `quantity`, `status` (active / released) | Único por (emergency_id, offer_id, resource). |

### Niveles de competencia

La validación no hace un rechazo punitivo ni binario. Cada certificación tiene un nivel, y cada nivel
habilita a la ONG como responsable principal para ciertas severidades:

| Nivel | Severidades que cubre como principal |
|---|---|
| `basic` | low, medium |
| `intermediate` | low, medium, high |
| `advanced` | low, medium, high, critical |

Reglas de asignación de cada oferta:

- **`primary`**: el mejor nivel vigente entre los miembros de la oferta cubre la severidad de la emergencia.
- **`support`**: hay certificación vigente, pero el nivel no cubre la severidad. La oferta queda como apoyo secundario.
- **`not_enabled`**: el dueño de la oferta es desconocido o está deshabilitado, o ningún miembro tiene
  certificación vigente para ese tipo de recurso. Igual se devuelve con sus `reasons`.
- **Consorcio**: si la oferta trae `partner_tax_ids`, cuenta el mejor nivel de cualquier miembro
  habilitado y certificado.
- **Stock**: se toma primero del dueño y después de los socios, en orden de CUIT. Si no alcanza,
  `quantity_enabled` es menor a lo pedido y se agrega una reason.
- **Cobertura de un lote** (`covered`): el lote necesita al menos una oferta `primary`, y la suma de
  `quantity_enabled` de sus ofertas habilitadas tiene que alcanzar `quantity_required`.
  `all_lots_covered` es el dato que usa la compuerta de Bonita.

### Control de concurrencia y bloqueo

El compromiso (`POST /api/emergencies/{id}/commitments/`) se resuelve así:

1. Todo corre dentro de una única transacción (`transaction.atomic`).
2. Se bloquean con `SELECT ... FOR UPDATE` las filas `Resource` que intervienen, siempre en orden de
   clave primaria, para que dos compromisos concurrentes no puedan producir un deadlock.
3. Con las filas ya bloqueadas, se vuelve a chequear la idempotencia. Así, una request idéntica
   concurrente espera y después ve los compromisos ya creados, en lugar de duplicarlos.
4. Se asigna stock oferta por oferta. Si a cualquier oferta le falta stock, la request responde `409`
   con el detalle (`shortfalls`) y no compromete nada: es todo o nada.
5. El CHECK `committed_quantity <= total_quantity` de PostgreSQL es la última barrera contra una
   sobre-asignación.

La liberación (`POST /api/emergencies/{id}/release/`) también bloquea los compromisos activos de la
emergencia y descuenta lo comprometido con una actualización atómica (`F()`). Es idempotente.

## 3. Autenticación y permisos

Hay dos flujos JWT:

| Flujo | Endpoint | Para quién | Formato del body |
|---|---|---|---|
| OAuth2 client credentials | `POST /api/auth/token/` | Clientes de sistema (Bonita) | `application/x-www-form-urlencoded` |
| Login usuario/contraseña | `POST /api/auth/login/` (+ `refresh/`) | Personas y ONGs | JSON |

En los endpoints protegidos, el token va en el header `Authorization: Bearer <access_token>`.
El access token dura 60 minutos (`expires_in: 3600`) y el refresh token, 1 día.

| Nivel de acceso | Endpoints |
|---|---|
| Público | `auth/token/`, `auth/login/`, `auth/refresh/`, `ongs/register/` |
| JWT de cualquier usuario | `ongs/`, `ongs/{tax_id}/`, `certifications/`, `resources/availability/` |
| JWT de un cliente de sistema (grupo `system`) | `validations/`, `emergencies/{id}/commitments/`, `emergencies/{id}/release/` |

- Un usuario que no es de sistema solo ve ONGs habilitadas en el catálogo.
- El cliente de sistema ve también las ONGs pendientes de habilitación.
- Límites de requests: 30/min por IP en `auth/token/` y `auth/login/`, y 20/hora por IP en
  `ongs/register/`. Al superarlos, la API responde `429`.

### Cómo autenticarse en Swagger

1. Abrir `<BASE_URL>/api/docs/`.
2. En `POST /api/auth/token/` pulsar **Try it out** y completar `grant_type=client_credentials`,
   `client_id=bonita` y `client_secret=bpm`. Luego pulsar **Execute**.
3. Copiar el valor de `access_token`.
4. Pulsar **Authorize** (arriba a la derecha), pegar el token en `jwtAuth` sin el prefijo "Bearer" y confirmar.
5. Todos los endpoints protegidos quedan autenticados. La sección 6 detalla, caso por caso, qué
   operación usar, qué parámetros completar y qué body pegar.

## 4. Datos de prueba precargados

`python manage.py seed_nacional` carga los datos de prueba. Es idempotente: solo crea filas faltantes,
nunca pisa lo que haya decidido un administrador (habilitación, stock, vigencias) y siempre resetea la
clave de `bonita` a `bpm`.

### Credenciales

| Usuario | Clave | Rol | Uso |
|---|---|---|---|
| `bonita` | `bpm` | grupo `system` | Cliente de sistema: client credentials o login |
| `<ADMIN_USER>` | `<ADMIN_PASS>` | superusuario | Panel `/admin/` (habilitar ONGs, ver compromisos) |

### ONGs habilitadas, certificaciones y stock

| CUIT | ONG | Certificaciones (nivel) | Stock total |
|---|---|---|---|
| 30-12345678-9 | Cruz Roja Argentina | medicos (intermediate), alimentos, agua, mantas (basic) | medicos 12, alimentos 800, agua 4000, mantas 250 |
| 30-23456789-0 | Caritas Argentina | alimentos, agua (advanced), mantas (basic) | alimentos 1500, agua 6000, mantas 400 |
| 30-34567890-1 | Medicos Sin Fronteras Argentina | medicos, medicamentos (advanced), enfermeros (intermediate) | medicos 20, enfermeros 30, medicamentos 600 |
| 30-45678901-2 | Bomberos Voluntarios La Plata | vehiculos (advanced), combustible (intermediate). Sin certificación de enfermeros. | vehiculos 8, combustible 1200, enfermeros 10 |

Ninguna certificación del seed tiene vencimiento. Los datos se eligieron para que los casos de prueba
muestren las tres asignaciones (`primary`, `support` y `not_enabled`). Bomberos tiene enfermeros en
stock, pero no tiene la certificación correspondiente.

### Disponibilidad global inicial

Sin compromisos activos, `GET /api/resources/availability/` devuelve:

| resource_type | total | comprometido | disponible |
|---|---|---|---|
| agua | 10000 | 0 | 10000 |
| alimentos | 2300 | 0 | 2300 |
| combustible | 1200 | 0 | 1200 |
| enfermeros | 40 | 0 | 40 |
| mantas | 650 | 0 | 650 |
| medicamentos | 600 | 0 | 600 |
| medicos | 32 | 0 | 32 |
| vehiculos | 8 | 0 | 8 |

## 5. Referencia de endpoints

Todas las rutas cuelgan de `<BASE_URL>/api/`. Los errores siguen el formato estándar de DRF
(`{"detail": "..."}` o `{"campo": ["mensaje"]}`), salvo los errores estructurados de compromiso,
que se documentan en su endpoint.

Valores válidos de `resource_type`: `medicos`, `enfermeros`, `alimentos`, `agua`, `medicamentos`,
`mantas`, `vehiculos`, `combustible`, `otros`.

Valores válidos de `severity`: `low`, `medium`, `high`, `critical`.

### 5.1 `POST /api/auth/token/`: token de sistema (OAuth2 client credentials)

Es público. El body es `application/x-www-form-urlencoded`. Con JSON responde `415`.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `grant_type` | body | string | sí | Debe ser `client_credentials`. |
| `client_id` | body | string | sí | Usuario del grupo `system` (`bonita`). |
| `client_secret` | body | string | sí | Clave de ese usuario (`bpm`). |

| Código | Respuesta |
|---|---|
| 200 | `{"access_token": "...", "token_type": "Bearer", "expires_in": 3600}` |
| 400 | `{"error": "unsupported_grant_type"}` |
| 401 | `{"error": "invalid_client"}`: credenciales inválidas o usuario fuera del grupo `system`. |
| 415 | Body con un Content-Type distinto a form-urlencoded. |
| 429 | Límite de requests superado. |

### 5.2 `POST /api/auth/login/`: login JWT

Es público. El body es JSON.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `username` | body | string | sí | Usuario (`bonita` o el usuario de una ONG registrada). |
| `password` | body | string | sí | Clave. |

| Código | Respuesta |
|---|---|
| 200 | `{"refresh": "...", "access": "..."}` |
| 400 | Faltan campos. |
| 401 | `{"detail": "No active account found with the given credentials"}` |

### 5.3 `POST /api/auth/refresh/`: renovar el access token

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `refresh` | body | string | sí | Refresh token devuelto por `auth/login/`. |

Responde `200 {"access": "..."}`. Con un token inválido o vencido responde
`401 {"detail": "Token is invalid", "code": "token_not_valid"}`.

### 5.4 `POST /api/ongs/register/`: onboarding de una ONG

Es público y tiene límite de requests. Crea un usuario y una ONG **deshabilitada**, con las
certificaciones y el stock que la ONG declara. Un administrador nacional la habilita después desde
`/admin/`.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `username` | body | string (máx. 150) | sí | Único. |
| `password` | body | string | sí | Validadores de Django: al menos 8 caracteres, no común, no solo numérica, no parecida al usuario. |
| `tax_id` | body | string (máx. 20) | sí | CUIT, único. |
| `name` | body | string (máx. 200) | sí | Razón social. |
| `contact_email` | body | email | no | |
| `certifications` | body | lista (máx. 50) de `{resource_type, level, valid_until?}` | no | `level`: basic, intermediate o advanced. `valid_until`: `YYYY-MM-DD`. |
| `resources` | body | lista (máx. 50) de `{resource_type, total_quantity}` | no | Sin `resource_type` repetidos. |

| Código | Respuesta |
|---|---|
| 201 | `{"tax_id", "name", "contact_email", "is_enabled": false}` |
| 400 | Usuario o CUIT duplicado, clave débil, recurso repetido o datos inválidos. Si falla, no se crea nada. |
| 429 | Límite de requests superado. |

### 5.5 `GET /api/ongs/`: listado de ONGs

Requiere JWT.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `enabled` | query | bool (`true`/`1`/`yes`) | no | Solo ONGs habilitadas. Para un usuario que no es de sistema, siempre está activo. |

Responde `200` con una lista de `{tax_id, name, contact_email, is_enabled}` ordenada por nombre.

### 5.6 `GET /api/ongs/{tax_id}/`: detalle de una ONG

Requiere JWT.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `tax_id` | path | string | sí | CUIT con guiones, por ejemplo `30-34567890-1`. |

Responde `200` con los datos de la ONG, sus `certifications` (`id`, `ong_tax_id`, `resource_type`,
`level`, `valid_until`, `is_valid`) y sus `resources` (`resource_type`, `total_quantity`,
`committed_quantity`, `available`). Si la ONG no existe, o si no está habilitada y quien consulta no es
de sistema, responde `404`.

### 5.7 `GET /api/certifications/`: catálogo de certificaciones

Requiere JWT.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `ong` | query | string | no | CUIT de la ONG. |
| `resource_type` | query | string | no | Tipo de recurso. |
| `valid` | query | bool | no | Solo certificaciones vigentes hoy. |

Responde `200` con una lista de `{id, ong_tax_id, resource_type, level, valid_until, is_valid}`,
ordenada por ONG y recurso.

### 5.8 `GET /api/resources/availability/`: disponibilidad global

Requiere JWT. Solo suma recursos de ONGs habilitadas.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `resource_type` | query | string | no | Filtra un tipo de recurso. |

Responde `200` con una lista de `{resource_type, total_quantity, committed_quantity, available}`.

### 5.9 Payload consolidado (body de `validations/` y `commitments/`)

Es el mismo JSON que la aplicación local entrega a Bonita al cerrar la convocatoria. La API ignora los
campos extra (`status`, `ong_name`, `version`, etc.).

| Campo | Tipo | Requerido | Descripción |
|---|---|---|---|
| `emergency_id` | entero (1 a 2^31-1) | sí | Id de la emergencia en la aplicación local. |
| `severity` | `low` / `medium` / `high` / `critical` | sí | Severidad de la emergencia. |
| `lots` | lista (puede ser vacía) | sí | Lotes de necesidades. Los `id` no se pueden repetir. |
| `lots[].id` | entero | sí | Id del lote. |
| `lots[].resource_type` | string | sí | Tipo de recurso del lote. |
| `lots[].quantity_required` | entero >= 1 | sí | Cantidad requerida. |
| `offers` | lista | sí | Ofertas. Los `id` no se pueden repetir. |
| `offers[].id` | entero | sí | Id de la oferta. |
| `offers[].lot_id` | entero | sí | Lote al que apunta. |
| `offers[].resource_type` | string | sí | Tipo de recurso ofrecido. |
| `offers[].ong_tax_id` | string | sí | CUIT de la ONG dueña. Si llega vacío, la oferta queda `not_enabled` (no da 400). |
| `offers[].partner_tax_ids` | lista de string | no (por defecto `[]`) | CUITs de ONGs asociadas (consorcio). |
| `offers[].quantity_committed` | entero >= 1 | sí | Cantidad ofrecida. |

### 5.10 `POST /api/validations/`: validación por niveles de competencia

Requiere un JWT de sistema. No guarda estado: no modifica nada en la base. El body es el payload
consolidado (5.9).

Respuesta `200`:

| Campo | Descripción |
|---|---|
| `all_lots_covered` | `true` si todos los lotes quedan cubiertos (lo usa la compuerta de Bonita). |
| `lots[]` | `lot_id`, `resource_type`, `quantity_required`, `quantity_enabled`, `has_primary`, `covered`. |
| `offers[].assignment` | `primary`, `support` o `not_enabled`. |
| `offers[].competence_level` | Mejor nivel vigente entre los miembros (`null` si es `not_enabled`). |
| `offers[].allowed_risk_levels` | Severidades que ese nivel cubre como principal. |
| `offers[].enabled_capabilities` | Recursos para los que los miembros tienen certificación vigente. |
| `offers[].quantity_requested` / `quantity_enabled` | Cantidad pedida y cantidad que el stock respalda. |
| `offers[].reasons` | Explicación legible de la asignación. |

Errores: `400` con payload inválido, `401` sin token y `403` con un token que no es de sistema.

### 5.11 `POST /api/emergencies/{emergency_id}/commitments/`: compromiso con bloqueo

Requiere un JWT de sistema. Compromete el stock de las ofertas **adjudicadas**. Es atómico (todo o
nada), usa row locking en PostgreSQL y es idempotente por oferta.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `emergency_id` | path | entero | sí | Tiene que coincidir con `emergency_id` del body. |
| (body) | body | payload consolidado (5.9) | sí | Debe traer al menos una oferta. `lots` se acepta, pero no se usa. |

| Código | Respuesta |
|---|---|
| 201 | Se crearon compromisos: `{emergency_id, created, skipped_active_offer_ids, commitments: [{offer_id, ong_tax_id, resource_type, quantity}]}` |
| 200 | Reintento sin compromisos nuevos: `created: 0` y la lista de ofertas ya comprometidas en `skipped_active_offer_ids`. |
| 400 | Payload inválido, `{"emergency_id": "Does not match the URL."}`, `offers` vacía, o `{"not_enabled_offers": [ids]}` si alguna oferta no está habilitada. |
| 409 | `{"shortfalls": [{offer_id, resource_type, requested, missing}]}`: falta stock y no se comprometió nada. |
| 409 | `{"released_offers": [ids]}`: esas ofertas ya se comprometieron y liberaron, y no se pueden volver a comprometer. |

### 5.12 `POST /api/emergencies/{emergency_id}/release/`: liberación y cierre

Requiere un JWT de sistema. Libera los recursos comprometidos para la emergencia. Es idempotente.

| Parámetro | Ubicación | Tipo | Requerido | Descripción |
|---|---|---|---|---|
| `emergency_id` | path | entero | sí | Emergencia (proyecto) a liberar. |
| `ong_tax_id` | body | string | no | Si viene, libera solo las actividades de esa ONG. Con el body vacío o sin body, cierra el proyecto entero. |

Responde `200 {"emergency_id", "released", "quantity_released"}`. `released` es la cantidad de
compromisos liberados y `quantity_released` es la suma de las unidades liberadas.

## 6. Casos de prueba desde Swagger

Esta sección ejecuta los 29 casos de prueba desde el navegador, sin instalar nada. La sección 7 tiene
los mismos casos con curl. Los dos métodos mandan exactamente las mismas requests, así que las
respuestas esperadas son idénticas.

### 6.1 Preparación

**Precondición (vale también para la sección 7):**

- La base está recién sembrada (sección 4): sin compromisos activos y sin otras ONGs habilitadas
  además de las 4 del seed.
- Los casos se ejecutan **en orden**, porque los de la 6.7 dependen del estado que dejan los
  anteriores.
- Al terminar la 6.7, la disponibilidad vuelve a la inicial.
- En las respuestas, los tokens van truncados y los `id` de las certificaciones pueden variar según la base.

**Cómo está organizada la página.** Swagger UI está en `<BASE_URL>/api/docs/`. Las operaciones se
agrupan en cinco bloques (tags), en este orden:

| Tag | Operaciones |
|---|---|
| `auth` | `POST /api/auth/login/`, `POST /api/auth/refresh/`, `POST /api/auth/token/` |
| `onboarding` | `POST /api/ongs/register/` |
| `catalog` | `GET /api/certifications/`, `GET /api/ongs/`, `GET /api/ongs/{tax_id}/`, `GET /api/resources/availability/` |
| `validation` | `POST /api/validations/` |
| `commitments` | `POST /api/emergencies/{emergency_id}/commitments/`, `POST /api/emergencies/{emergency_id}/release/` |

Cada caso también trae un **enlace directo**: al abrir la página con ese enlace, Swagger despliega
la operación. Abrir un enlace en una pestaña nueva carga la página de cero, así que en esa pestaña
hay que volver a autorizar.

**Cómo ejecutar una operación.**

1. Hacer clic sobre la operación para desplegarla.
2. Pulsar **Try it out**.
3. Completar lo que indique el caso:
   - En **Parameters**, los path params (`tax_id`, `emergency_id`) y los query params. Los
     booleanos (`enabled`, `valid`) se eligen en un select con `--`, `true` y `false`. `--` es "sin
     filtro".
   - En **Request body**, el JSON del caso. Swagger precarga un "Example Value" de ejemplo:
     **siempre hay que borrarlo entero** y pegar el body indicado.
4. Pulsar **Execute**.
5. Leer el resultado en **Server response**. **Code** es el status HTTP y **Response body** es el JSON
   devuelto. El bloque "Responses" que aparece más abajo es documentación, no el resultado.

Swagger conserva el body escrito en cada operación hasta que se recarga la página. Para repetir una
request, alcanza con volver a pulsar **Execute**.

**Cómo autorizar.**

- **Autorizar con un token**: pulsar **Authorize** (arriba a la derecha). En `jwtAuth (http, Bearer)`,
  pegar el token **sin** el prefijo "Bearer", pulsar **Authorize** y después **Close**. Los
  candados de las operaciones protegidas quedan cerrados.
- **Quitar el token**: pulsar **Authorize**, después **Logout** y después **Close**.
- Swagger guarda un solo token por vez. Al recargar la página, el token se pierde.
- Los tokens duran 60 minutos. Si aparece un `401` inesperado, hay que repetir el CP-01 (o el login
  del CP-10 para la ONG) y volver a autorizar.
- Conviene copiar en un bloc de notas el token de `bonita` (CP-01) y el de la ONG (CP-10), porque se
  alternan en varios casos.

Cada caso indica la autorización que necesita:

| Autorización | Qué significa |
|---|---|
| Ninguna | Operación pública (sin candado). No importa qué token esté cargado. |
| Sin token | Hay que hacer Logout antes de ejecutar. |
| `bonita` | El `access_token` del CP-01 (cliente de sistema). Es la autorización por defecto. |
| ONG | El `access` del login de la ONG registrada (CP-10). |

### 6.2 Resumen de casos

Vale para los dos métodos: Swagger (sección 6) y curl (sección 7).

| Caso | Endpoint | Qué verifica | Resultado esperado |
|---|---|---|---|
| CP-01 | `auth/token/` | Token de sistema | 200 + `access_token` |
| CP-02 | `auth/token/` | Secreto incorrecto | 401 `invalid_client` |
| CP-03 | `auth/token/` | Grant no soportado | 400 `unsupported_grant_type` |
| CP-04 | `auth/login/` | Login JWT | 200 `refresh` + `access` |
| CP-05 | `auth/refresh/` | Renovación del token | 200 `access` |
| CP-06 | `ongs/` | Request sin token o con token inválido | 401 |
| CP-07 | `ongs/register/` | Onboarding | 201, `is_enabled: false` |
| CP-08 | `ongs/register/` | Usuario y CUIT duplicados | 400 |
| CP-09 | `ongs/register/` | Clave débil | 400 |
| CP-10 | varios | Permisos de un usuario ONG | Catálogo filtrado, 404 y 403 |
| CP-11 | `ongs/` | Listado de habilitadas y vista del sistema | 4 ONGs / 5 ONGs |
| CP-12 | `ongs/{tax_id}/` | Detalle con certificaciones y stock | 200 |
| CP-13 | `certifications/` | Filtros del catálogo | 200 |
| CP-14 | `resources/availability/` | Disponibilidad global | Tabla de la sección 4 |
| CP-15 | `validations/` | primary, support, consorcio y not_enabled | 200, `all_lots_covered: false` |
| CP-16 | `validations/` | Severidad critical, stock parcial y ONG desconocida | 200, ningún lote cubierto |
| CP-17 | `validations/` | Payloads inválidos | 400 |
| CP-18 | `commitments/` | Oferta no habilitada | 400 `not_enabled_offers` |
| CP-19 | `commitments/` | Compromiso exitoso | 201, 4 compromisos |
| CP-20 | `commitments/` | Idempotencia | 200, `created: 0` |
| CP-21 | `commitments/` | Id de la URL distinto al del body | 400 |
| CP-22 | `commitments/` | Dos compromisos concurrentes sobre el mismo stock | Uno 201 y otro 409 |
| CP-23 | `commitments/` | Atomicidad (todo o nada) | 409, nada comprometido |
| CP-24 | `release/` | Liberación de una ONG | 200, `released: 2` |
| CP-25 | `release/` | Cierre del proyecto e idempotencia | 200, `released: 2` y luego 0 |
| CP-26 | `commitments/` | Re-compromiso después de liberar | 409 `released_offers` |
| CP-27 | `release/` | Liberación del resto: el stock vuelve al inicial | 200 |
| CP-28 | `commitments/`, `release/` | Permisos | 403 / 401 |
| CP-29 | `/admin/` | (Opcional) Habilitación de la ONG del CP-07 | Aparece en el catálogo |

### 6.3 Autenticación

**CP-01. Token de sistema (client credentials).**

- **Operación:** `auth` > `POST /api/auth/token/`. Enlace directo:
  `<BASE_URL>/api/docs/#/auth/auth_token_create`.
- **Autorización:** ninguna.
- **Parámetros:** ninguno.
- **Request body** (`application/x-www-form-urlencoded`). Swagger muestra un campo por cada parámetro:

| Campo | Valor |
|---|---|
| `grant_type` | `client_credentials` |
| `client_id` | `bonita` |
| `client_secret` | `bpm` |

- **Respuesta esperada:** Code `200`.

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "Bearer",
  "expires_in": 3600
}
```

- **Después:** copiar el valor de `access_token` (sin las comillas) y autorizarlo con **Authorize**.
  Desde acá en adelante, la autorización por defecto es `bonita`.

**CP-02. Secreto incorrecto.**

- **Operación:** `auth` > `POST /api/auth/token/`. Enlace directo:
  `<BASE_URL>/api/docs/#/auth/auth_token_create`.
- **Autorización:** ninguna.
- **Request body:** los mismos campos del CP-01, pero con `client_secret` = `wrong`.
- **Respuesta esperada:** Code `401`.

```json
{"error": "invalid_client"}
```

**CP-03. Grant no soportado.**

- **Operación:** `auth` > `POST /api/auth/token/`.
- **Autorización:** ninguna.
- **Request body:** `grant_type` = `password`, `client_id` = `bonita` y `client_secret` = `bpm`.
- **Respuesta esperada:** Code `400`.

```json
{"error": "unsupported_grant_type"}
```

**CP-04. Login JWT.**

- **Operación:** `auth` > `POST /api/auth/login/`. Enlace directo:
  `<BASE_URL>/api/docs/#/auth/auth_login_create`.
- **Autorización:** ninguna.
- **Parámetros:** ninguno.
- **Request body** (`application/json`):

```json
{"username": "bonita", "password": "bpm"}
```

- **Respuesta esperada:** Code `200`. Guardar el valor de `refresh` para el CP-05.

```json
{
  "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

- **Variante:** con `"password": "x"` responde Code `401`:

```json
{"detail": "No active account found with the given credentials"}
```

**CP-05. Refresh.**

- **Operación:** `auth` > `POST /api/auth/refresh/`. Enlace directo:
  `<BASE_URL>/api/docs/#/auth/auth_refresh_create`.
- **Autorización:** ninguna.
- **Request body** (`application/json`), con el `refresh` del CP-04:

```json
{"refresh": "<refresh del CP-04>"}
```

- **Respuesta esperada:** Code `200`.

```json
{"access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."}
```

- **Variante:** con `"refresh": "abc"` responde Code `401`:

```json
{"detail": "Token is invalid", "code": "token_not_valid"}
```

**CP-06. Sin token o con un token inválido.**

- **Operación:** `catalog` > `GET /api/ongs/`. Enlace directo:
  `<BASE_URL>/api/docs/#/catalog/ongs_list`.
- **Parámetros:** `enabled` = `--`.
- **Paso a) Sin token:** hacer Logout y pulsar **Execute**. Respuesta esperada: Code `401`.

```json
{"detail": "Authentication credentials were not provided."}
```

- **Paso b) Token inválido:** autorizar con el valor `abc.def.ghi` y pulsar **Execute**. Respuesta
  esperada: Code `401`.

```json
{
  "detail": "Given token not valid for any token type",
  "code": "token_not_valid",
  "messages": [
    {"token_class": "AccessToken", "token_type": "access", "message": "Token is invalid"}
  ]
}
```

- **Después:** hacer Logout y volver a autorizar con el token de `bonita`.

### 6.4 Onboarding y permisos

**CP-07. Registro de una ONG.**

- **Operación:** `onboarding` > `POST /api/ongs/register/`. Enlace directo:
  `<BASE_URL>/api/docs/#/onboarding/ongs_register_create`.
- **Autorización:** ninguna.
- **Parámetros:** ninguno.
- **Request body** (`application/json`). Si la base ya se usó, cambiar `username` y `tax_id` por
  valores que no existan:

```json
{
  "username": "ong-prueba-01",
  "password": "Rescate-Seguro-2026",
  "tax_id": "30-70000001-5",
  "name": "ONG de Prueba 01",
  "contact_email": "contacto@ongprueba01.org",
  "certifications": [{"resource_type": "agua", "level": "basic"}],
  "resources": [{"resource_type": "agua", "total_quantity": 500}]
}
```

- **Respuesta esperada:** Code `201`. La ONG queda pendiente de habilitación.

```json
{
  "tax_id": "30-70000001-5",
  "name": "ONG de Prueba 01",
  "contact_email": "contacto@ongprueba01.org",
  "is_enabled": false
}
```

**CP-08. Registro duplicado.**

- **Operación:** `onboarding` > `POST /api/ongs/register/`.
- **Autorización:** ninguna.
- **Request body:** el mismo del CP-07, sin cambios. Alcanza con volver a pulsar **Execute**.
- **Respuesta esperada:** Code `400`. No se crea nada.

```json
{
  "username": ["This username is already taken."],
  "tax_id": ["An ONG with this tax id already exists."]
}
```

**CP-09. Clave débil.**

- **Operación:** `onboarding` > `POST /api/ongs/register/`.
- **Autorización:** ninguna.
- **Request body** (`application/json`):

```json
{
  "username": "ong-prueba-02",
  "password": "12345",
  "tax_id": "30-70000002-3",
  "name": "ONG de Prueba 02"
}
```

- **Respuesta esperada:** Code `400`.

```json
{
  "non_field_errors": [
    "This password is too short. It must contain at least 8 characters.",
    "This password is too common.",
    "This password is entirely numeric."
  ]
}
```

**CP-10. Permisos de un usuario ONG.**

- **Paso 1. Login de la ONG.** En `auth` > `POST /api/auth/login/`, con este body (`application/json`):

```json
{"username": "ong-prueba-01", "password": "Rescate-Seguro-2026"}
```

  La respuesta es Code `200`, con `refresh` y `access`. Guardar el `access`: es el **token de la ONG**,
  que se usa también en el CP-28 y el CP-29.
- **Paso 2.** Hacer Logout y autorizar con el token de la ONG.
- **Paso 3 a)** `catalog` > `GET /api/ongs/`, con `enabled` = `--`. Respuesta esperada: Code `200`
  con las 4 ONGs del seed. La ONG recién registrada no aparece porque no está habilitada.

```json
[
  {"tax_id": "30-45678901-2", "name": "Bomberos Voluntarios La Plata",
   "contact_email": "bv@laplata.org.ar", "is_enabled": true},
  {"tax_id": "30-23456789-0", "name": "Caritas Argentina",
   "contact_email": "info@caritas.org.ar", "is_enabled": true},
  {"tax_id": "30-12345678-9", "name": "Cruz Roja Argentina",
   "contact_email": "contacto@cruzroja.org.ar", "is_enabled": true},
  {"tax_id": "30-34567890-1", "name": "Medicos Sin Fronteras Argentina",
   "contact_email": "msf-arg@msf.org", "is_enabled": true}
]
```

- **Paso 3 b)** `catalog` > `GET /api/ongs/{tax_id}/`, con `tax_id` = `30-70000001-5`. Respuesta
  esperada: Code `404`.

```json
{"detail": "No ONG matches the given query."}
```

- **Paso 3 c)** `validation` > `POST /api/validations/`, con este body (`application/json`):

```json
{"emergency_id": 1, "severity": "low", "lots": [], "offers": []}
```

  Respuesta esperada: Code `403`. Solo un cliente de sistema puede validar.

```json
{"detail": "You do not have permission to perform this action."}
```

- **Después:** hacer Logout y volver a autorizar con el token de `bonita`.

### 6.5 Catálogo y consulta

**CP-11. Listado de ONGs.**

- **Operación:** `catalog` > `GET /api/ongs/`. Enlace directo:
  `<BASE_URL>/api/docs/#/catalog/ongs_list`.
- **Autorización:** `bonita`.
- **Paso a)** con `enabled` = `true`. Respuesta esperada: Code `200` con las 4 ONGs habilitadas,
  ordenadas por nombre:

```json
[
  {"tax_id": "30-45678901-2", "name": "Bomberos Voluntarios La Plata",
   "contact_email": "bv@laplata.org.ar", "is_enabled": true},
  {"tax_id": "30-23456789-0", "name": "Caritas Argentina",
   "contact_email": "info@caritas.org.ar", "is_enabled": true},
  {"tax_id": "30-12345678-9", "name": "Cruz Roja Argentina",
   "contact_email": "contacto@cruzroja.org.ar", "is_enabled": true},
  {"tax_id": "30-34567890-1", "name": "Medicos Sin Fronteras Argentina",
   "contact_email": "msf-arg@msf.org", "is_enabled": true}
]
```

- **Paso b)** con `enabled` = `--` (sin filtro). Respuesta esperada: Code `200` con 5 ONGs. El
  cliente de sistema ve también la ONG pendiente del CP-07:

```json
[
  {"tax_id": "30-45678901-2", "name": "Bomberos Voluntarios La Plata",
   "contact_email": "bv@laplata.org.ar", "is_enabled": true},
  {"tax_id": "30-23456789-0", "name": "Caritas Argentina",
   "contact_email": "info@caritas.org.ar", "is_enabled": true},
  {"tax_id": "30-12345678-9", "name": "Cruz Roja Argentina",
   "contact_email": "contacto@cruzroja.org.ar", "is_enabled": true},
  {"tax_id": "30-34567890-1", "name": "Medicos Sin Fronteras Argentina",
   "contact_email": "msf-arg@msf.org", "is_enabled": true},
  {"tax_id": "30-70000001-5", "name": "ONG de Prueba 01",
   "contact_email": "contacto@ongprueba01.org", "is_enabled": false}
]
```

**CP-12. Detalle de una ONG.**

- **Operación:** `catalog` > `GET /api/ongs/{tax_id}/`. Enlace directo:
  `<BASE_URL>/api/docs/#/catalog/ongs_retrieve`.
- **Autorización:** `bonita`.
- **Parámetros:** `tax_id` = `30-34567890-1`.
- **Respuesta esperada:** Code `200`.

```json
{
  "tax_id": "30-34567890-1",
  "name": "Medicos Sin Fronteras Argentina",
  "contact_email": "msf-arg@msf.org",
  "is_enabled": true,
  "certifications": [
    {"id": 10, "ong_tax_id": "30-34567890-1", "resource_type": "enfermeros",
     "level": "intermediate", "valid_until": null, "is_valid": true},
    {"id": 9, "ong_tax_id": "30-34567890-1", "resource_type": "medicamentos",
     "level": "advanced", "valid_until": null, "is_valid": true},
    {"id": 8, "ong_tax_id": "30-34567890-1", "resource_type": "medicos",
     "level": "advanced", "valid_until": null, "is_valid": true}
  ],
  "resources": [
    {"resource_type": "enfermeros", "total_quantity": 30, "committed_quantity": 0,
     "available": 30},
    {"resource_type": "medicamentos", "total_quantity": 600, "committed_quantity": 0,
     "available": 600},
    {"resource_type": "medicos", "total_quantity": 20, "committed_quantity": 0,
     "available": 20}
  ]
}
```

**CP-13. Certificaciones con filtros.**

- **Operación:** `catalog` > `GET /api/certifications/`. Enlace directo:
  `<BASE_URL>/api/docs/#/catalog/certifications_list`.
- **Autorización:** `bonita`.
- **Paso a)** con `resource_type` = `agua`, `valid` = `true` y `ong` vacío. Respuesta esperada: Code
  `200` con las certificaciones de agua vigentes: Caritas (`advanced`), Cruz Roja (`basic`) y la ONG
  del CP-07. Esta última aparece porque el token es de sistema. Con el token de la ONG no aparece.

```json
[
  {"id": 6, "ong_tax_id": "30-23456789-0", "resource_type": "agua", "level": "advanced",
   "valid_until": null, "is_valid": true},
  {"id": 3, "ong_tax_id": "30-12345678-9", "resource_type": "agua", "level": "basic",
   "valid_until": null, "is_valid": true},
  {"id": 13, "ong_tax_id": "30-70000001-5", "resource_type": "agua", "level": "basic",
   "valid_until": null, "is_valid": true}
]
```

- **Paso b)** con `ong` = `30-45678901-2`, `resource_type` vacío y `valid` = `--`. Respuesta
  esperada: Code `200` con las certificaciones de Bomberos.

```json
[
  {"id": 12, "ong_tax_id": "30-45678901-2", "resource_type": "combustible",
   "level": "intermediate", "valid_until": null, "is_valid": true},
  {"id": 11, "ong_tax_id": "30-45678901-2", "resource_type": "vehiculos",
   "level": "advanced", "valid_until": null, "is_valid": true}
]
```

**CP-14. Disponibilidad global.**

- **Operación:** `catalog` > `GET /api/resources/availability/`. Enlace directo:
  `<BASE_URL>/api/docs/#/catalog/resources_availability_retrieve`.
- **Autorización:** `bonita`.
- **Paso a)** con `resource_type` vacío. Respuesta esperada: Code `200` con la tabla de la sección 4.
  No suma los 500 litros de la ONG del CP-07 porque está deshabilitada.

```json
[
  {"resource_type": "agua", "total_quantity": 10000, "committed_quantity": 0,
   "available": 10000},
  {"resource_type": "alimentos", "total_quantity": 2300, "committed_quantity": 0,
   "available": 2300},
  {"resource_type": "combustible", "total_quantity": 1200, "committed_quantity": 0,
   "available": 1200},
  {"resource_type": "enfermeros", "total_quantity": 40, "committed_quantity": 0,
   "available": 40},
  {"resource_type": "mantas", "total_quantity": 650, "committed_quantity": 0,
   "available": 650},
  {"resource_type": "medicamentos", "total_quantity": 600, "committed_quantity": 0,
   "available": 600},
  {"resource_type": "medicos", "total_quantity": 32, "committed_quantity": 0,
   "available": 32},
  {"resource_type": "vehiculos", "total_quantity": 8, "committed_quantity": 0,
   "available": 8}
]
```

- **Paso b)** con `resource_type` = `medicos`. Respuesta esperada: Code `200`.

```json
[{"resource_type": "medicos", "total_quantity": 32, "committed_quantity": 0, "available": 32}]
```

### 6.6 Validación por niveles de competencia

Estos casos no modifican la base, así que se pueden repetir tantas veces como se quiera. Todos usan la
operación `validation` > `POST /api/validations/` (enlace directo:
`<BASE_URL>/api/docs/#/validation/validations_create`), con autorización `bonita` y sin parámetros.

**CP-15. Emergencia 7, severidad high.** El payload tiene cuatro ofertas:

- Caritas ofrece agua con nivel advanced.
- Cruz Roja ofrece agua con nivel basic.
- Cruz Roja y MSF ofrecen médicos en consorcio.
- Bomberos ofrece enfermeros sin certificación.

**Request body** (`application/json`). Se vuelve a usar en el CP-18:

```json
{
  "emergency_id": 7,
  "severity": "high",
  "lots": [
    {"id": 3, "resource_type": "agua", "quantity_required": 5000},
    {"id": 4, "resource_type": "medicos", "quantity_required": 15},
    {"id": 5, "resource_type": "enfermeros", "quantity_required": 5}
  ],
  "offers": [
    {"id": 11, "lot_id": 3, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
     "partner_tax_ids": [], "quantity_committed": 4000},
    {"id": 12, "lot_id": 3, "resource_type": "agua", "ong_tax_id": "30-12345678-9",
     "partner_tax_ids": [], "quantity_committed": 2000},
    {"id": 13, "lot_id": 4, "resource_type": "medicos", "ong_tax_id": "30-12345678-9",
     "partner_tax_ids": ["30-34567890-1"], "quantity_committed": 15},
    {"id": 14, "lot_id": 5, "resource_type": "enfermeros", "ong_tax_id": "30-45678901-2",
     "partner_tax_ids": [], "quantity_committed": 5}
  ]
}
```

**Respuesta esperada:** Code `200`.

```json
{
  "emergency_id": 7, "severity": "high", "all_lots_covered": false,
  "lots": [
    {"lot_id": 3, "resource_type": "agua", "quantity_required": 5000,
     "quantity_enabled": 6000, "has_primary": true, "covered": true},
    {"lot_id": 4, "resource_type": "medicos", "quantity_required": 15,
     "quantity_enabled": 15, "has_primary": true, "covered": true},
    {"lot_id": 5, "resource_type": "enfermeros", "quantity_required": 5,
     "quantity_enabled": 0, "has_primary": false, "covered": false}
  ],
  "offers": [
    {"offer_id": 11, "lot_id": 3, "resource_type": "agua", "quantity_requested": 4000,
     "assignment": "primary", "competence_level": "advanced",
     "allowed_risk_levels": ["low", "medium", "high", "critical"],
     "enabled_capabilities": ["agua", "alimentos", "mantas"],
     "quantity_enabled": 4000, "reasons": ["Level advanced covers severity high."]},
    {"offer_id": 12, "lot_id": 3, "resource_type": "agua", "quantity_requested": 2000,
     "assignment": "support", "competence_level": "basic",
     "allowed_risk_levels": ["low", "medium"],
     "enabled_capabilities": ["agua", "alimentos", "mantas", "medicos"],
     "quantity_enabled": 2000,
     "reasons": ["Level basic does not cover severity high; support role only."]},
    {"offer_id": 13, "lot_id": 4, "resource_type": "medicos", "quantity_requested": 15,
     "assignment": "primary", "competence_level": "advanced",
     "allowed_risk_levels": ["low", "medium", "high", "critical"],
     "enabled_capabilities": ["agua", "alimentos", "enfermeros", "mantas", "medicamentos",
                              "medicos"],
     "quantity_enabled": 15, "reasons": ["Level advanced covers severity high."]},
    {"offer_id": 14, "lot_id": 5, "resource_type": "enfermeros", "quantity_requested": 5,
     "assignment": "not_enabled", "competence_level": null, "allowed_risk_levels": [],
     "enabled_capabilities": [], "quantity_enabled": 0,
     "reasons": ["Bomberos Voluntarios La Plata: no valid certification for enfermeros."]}
  ]
}
```

Cómo se lee el resultado:

- **Oferta 12 (`support`)**: Cruz Roja es basic en agua y la severidad es high. No se la rechaza:
  queda como apoyo y sus 2000 litros suman a la cantidad del lote.
- **Oferta 13 (consorcio)**: Cruz Roja es intermediate en médicos, pero el consorcio toma el nivel
  advanced de MSF. El stock se arma con los 12 médicos de Cruz Roja y 3 de MSF.
- **Lote 5**: la única oferta es `not_enabled`, así que el lote queda sin cubrir. Por eso
  `all_lots_covered` es `false` y Bonita deriva al Centro Coordinador.

**CP-16. Emergencia 8, severidad critical.** El payload tiene un nivel insuficiente, un stock
parcial y una ONG desconocida.

**Request body** (`application/json`):

```json
{
  "emergency_id": 8,
  "severity": "critical",
  "lots": [
    {"id": 21, "resource_type": "medicos", "quantity_required": 10},
    {"id": 22, "resource_type": "agua", "quantity_required": 8000}
  ],
  "offers": [
    {"id": 31, "lot_id": 21, "resource_type": "medicos", "ong_tax_id": "30-12345678-9",
     "quantity_committed": 10},
    {"id": 32, "lot_id": 22, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
     "quantity_committed": 7000},
    {"id": 33, "lot_id": 22, "resource_type": "agua", "ong_tax_id": "30-00000000-0",
     "quantity_committed": 2000}
  ]
}
```

**Respuesta esperada:** Code `200`.

```json
{
  "emergency_id": 8, "severity": "critical", "all_lots_covered": false,
  "lots": [
    {"lot_id": 21, "resource_type": "medicos", "quantity_required": 10,
     "quantity_enabled": 10, "has_primary": false, "covered": false},
    {"lot_id": 22, "resource_type": "agua", "quantity_required": 8000,
     "quantity_enabled": 6000, "has_primary": true, "covered": false}
  ],
  "offers": [
    {"offer_id": 31, "lot_id": 21, "resource_type": "medicos", "quantity_requested": 10,
     "assignment": "support", "competence_level": "intermediate",
     "allowed_risk_levels": ["low", "medium", "high"],
     "enabled_capabilities": ["agua", "alimentos", "mantas", "medicos"],
     "quantity_enabled": 10,
     "reasons": ["Level intermediate does not cover severity critical; support role only."]},
    {"offer_id": 32, "lot_id": 22, "resource_type": "agua", "quantity_requested": 7000,
     "assignment": "primary", "competence_level": "advanced",
     "allowed_risk_levels": ["low", "medium", "high", "critical"],
     "enabled_capabilities": ["agua", "alimentos", "mantas"],
     "quantity_enabled": 6000,
     "reasons": ["Level advanced covers severity critical.",
                 "Only 6000 units available; 7000 requested."]},
    {"offer_id": 33, "lot_id": 22, "resource_type": "agua", "quantity_requested": 2000,
     "assignment": "not_enabled", "competence_level": null, "allowed_risk_levels": [],
     "enabled_capabilities": [], "quantity_enabled": 0,
     "reasons": ["Owner 30-00000000-0 is unknown.", "30-00000000-0: unknown ONG."]}
  ]
}
```

- El lote 21 no se cubre porque no tiene una oferta `primary`, aunque la cantidad alcance.
- El lote 22 no se cubre porque Caritas solo tiene 6000 litros disponibles y la ONG desconocida no suma.

**CP-17. Payloads inválidos.** Se ejecutan tres requests en la misma operación, cambiando el body
entre una y otra.

- **a) Severidad fuera del enum.** Body:

```json
{"emergency_id": 7, "severity": "extreme", "lots": [], "offers": []}
```

  Respuesta esperada: Code `400`.

```json
{"severity": ["\"extreme\" is not a valid choice."]}
```

- **b) Faltan campos obligatorios.** Body:

```json
{"severity": "high"}
```

  Respuesta esperada: Code `400`.

```json
{
  "emergency_id": ["This field is required."],
  "lots": ["This field is required."],
  "offers": ["This field is required."]
}
```

- **c) Ofertas con ids repetidos.** Body:

```json
{
  "emergency_id": 7,
  "severity": "low",
  "lots": [{"id": 1, "resource_type": "agua", "quantity_required": 10}],
  "offers": [
    {"id": 1, "lot_id": 1, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
     "quantity_committed": 10},
    {"id": 1, "lot_id": 1, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
     "quantity_committed": 10}
  ]
}
```

  Respuesta esperada: Code `400`.

```json
{"offers": ["Duplicate ids."]}
```

### 6.7 Compromiso, bloqueo concurrente y liberación

Estos casos sí modifican la base y tienen que ejecutarse en orden. Salvo que se indique lo contrario,
la autorización es `bonita`. Se usan dos operaciones del tag `commitments`:

| Operación | Enlace directo |
|---|---|
| `POST /api/emergencies/{emergency_id}/commitments/` | `<BASE_URL>/api/docs/#/commitments/emergencies_commitments_create` |
| `POST /api/emergencies/{emergency_id}/release/` | `<BASE_URL>/api/docs/#/commitments/emergencies_release_create` |

En las dos, `emergency_id` es un path param. En `commitments/` tiene que coincidir con el
`emergency_id` del body.

**CP-18. Compromiso con una oferta no habilitada.**

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/commitments/`.
- **Parámetros:** `emergency_id` = `7`.
- **Request body:** el mismo JSON del CP-15. Incluye la oferta 14, que es `not_enabled`.
- **Respuesta esperada:** Code `400`. No se compromete nada: la disponibilidad sigue igual que en el
  CP-14.

```json
{"not_enabled_offers": [14]}
```

**CP-19. Compromiso exitoso de las ofertas adjudicadas 11, 12 y 13.**

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/commitments/`.
- **Parámetros:** `emergency_id` = `7`.
- **Request body** (`application/json`). Se vuelve a usar en el CP-20, el CP-21 y el CP-26:

```json
{
  "emergency_id": 7,
  "severity": "high",
  "lots": [
    {"id": 3, "resource_type": "agua", "quantity_required": 5000},
    {"id": 4, "resource_type": "medicos", "quantity_required": 15}
  ],
  "offers": [
    {"id": 11, "lot_id": 3, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
     "partner_tax_ids": [], "quantity_committed": 4000},
    {"id": 12, "lot_id": 3, "resource_type": "agua", "ong_tax_id": "30-12345678-9",
     "partner_tax_ids": [], "quantity_committed": 2000},
    {"id": 13, "lot_id": 4, "resource_type": "medicos", "ong_tax_id": "30-12345678-9",
     "partner_tax_ids": ["30-34567890-1"], "quantity_committed": 15}
  ]
}
```

- **Respuesta esperada:** Code `201`. La oferta 13 genera dos compromisos, uno por cada miembro del
  consorcio.

```json
{
  "emergency_id": 7,
  "created": 4,
  "skipped_active_offer_ids": [],
  "commitments": [
    {"offer_id": 11, "ong_tax_id": "30-23456789-0", "resource_type": "agua",
     "quantity": 4000},
    {"offer_id": 12, "ong_tax_id": "30-12345678-9", "resource_type": "agua",
     "quantity": 2000},
    {"offer_id": 13, "ong_tax_id": "30-12345678-9", "resource_type": "medicos",
     "quantity": 12},
    {"offer_id": 13, "ong_tax_id": "30-34567890-1", "resource_type": "medicos",
     "quantity": 3}
  ]
}
```

- **Comprobación:** en `catalog` > `GET /api/resources/availability/`, con `resource_type` = `agua`
  y después con `resource_type` = `medicos`. Respuestas esperadas:

```json
[{"resource_type": "agua", "total_quantity": 10000, "committed_quantity": 6000,
  "available": 4000}]
```

```json
[{"resource_type": "medicos", "total_quantity": 32, "committed_quantity": 15, "available": 17}]
```

**CP-20. Idempotencia.**

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/commitments/`.
- **Parámetros:** `emergency_id` = `7`.
- **Request body:** el del CP-19, sin cambios. Alcanza con volver a pulsar **Execute**.
- **Respuesta esperada:** Code `200`. El stock no cambia.

```json
{"emergency_id": 7, "created": 0, "skipped_active_offer_ids": [11, 12, 13], "commitments": []}
```

**CP-21. El id de la URL no coincide con el del body.**

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/commitments/`.
- **Parámetros:** `emergency_id` = `8`.
- **Request body:** el del CP-19, que tiene `"emergency_id": 7`.
- **Respuesta esperada:** Code `400`.

```json
{"emergency_id": "Does not match the URL."}
```

**CP-22. Bloqueo concurrente.** Bomberos tiene 8 vehículos, y dos emergencias (9 y 10) piden 6
vehículos cada una.

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/commitments/`.
- **Request 1:** `emergency_id` = `9`, con este body:

```json
{
  "emergency_id": 9,
  "severity": "medium",
  "lots": [{"id": 90, "resource_type": "vehiculos", "quantity_required": 6}],
  "offers": [
    {"id": 91, "lot_id": 90, "resource_type": "vehiculos", "ong_tax_id": "30-45678901-2",
     "quantity_committed": 6}
  ]
}
```

- **Request 2:** `emergency_id` = `10`, con este body:

```json
{
  "emergency_id": 10,
  "severity": "medium",
  "lots": [{"id": 100, "resource_type": "vehiculos", "quantity_required": 6}],
  "offers": [
    {"id": 101, "lot_id": 100, "resource_type": "vehiculos", "ong_tax_id": "30-45678901-2",
     "quantity_committed": 6}
  ]
}
```

- **Cómo ejecutarlas:**
  - En una sola pestaña, una después de la otra.
  - Para intentar que coincidan en el tiempo: abrir `<BASE_URL>/api/docs/` en dos pestañas,
    autorizar `bonita` en las dos y preparar la request 1 en una y la request 2 en la otra. Después
    pulsar **Execute** en las dos lo más seguido posible.
- **Respuesta esperada:** **exactamente una** de las dos responde Code `201` y la otra Code `409`.
  Ejecutadas en orden, la que gana es la primera.

```json
{
  "emergency_id": 9,
  "created": 1,
  "skipped_active_offer_ids": [],
  "commitments": [
    {"offer_id": 91, "ong_tax_id": "30-45678901-2", "resource_type": "vehiculos",
     "quantity": 6}
  ]
}
```

```json
{"shortfalls": [{"offer_id": 101, "resource_type": "vehiculos", "requested": 6, "missing": 4}]}
```

- **Comprobación:** en `catalog` > `GET /api/resources/availability/`, con `resource_type` =
  `vehiculos`:

```json
[{"resource_type": "vehiculos", "total_quantity": 8, "committed_quantity": 6, "available": 2}]
```

Nunca se comprometen 12 vehículos sobre 8. Si las requests coinciden en el tiempo, la segunda
transacción espera el `SELECT ... FOR UPDATE` de la primera y, cuando lo obtiene, ve el stock ya
actualizado. El resultado es el mismo en paralelo y en secuencia. La concurrencia real con hilos
la prueba la suite automática (sección 8).

**CP-23. Atomicidad (todo o nada).** La emergencia 11 pide 500 de combustible (hay stock suficiente) y
6 vehículos (solo quedan 2).

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/commitments/`.
- **Parámetros:** `emergency_id` = `11`.
- **Request body** (`application/json`):

```json
{
  "emergency_id": 11,
  "severity": "medium",
  "lots": [
    {"id": 110, "resource_type": "combustible", "quantity_required": 500},
    {"id": 111, "resource_type": "vehiculos", "quantity_required": 6}
  ],
  "offers": [
    {"id": 112, "lot_id": 110, "resource_type": "combustible", "ong_tax_id": "30-45678901-2",
     "quantity_committed": 500},
    {"id": 113, "lot_id": 111, "resource_type": "vehiculos", "ong_tax_id": "30-45678901-2",
     "quantity_committed": 6}
  ]
}
```

- **Respuesta esperada:** Code `409`.

```json
{"shortfalls": [{"offer_id": 113, "resource_type": "vehiculos", "requested": 6, "missing": 4}]}
```

- **Comprobación:** en `catalog` > `GET /api/resources/availability/`, con `resource_type` =
  `combustible`. El combustible no se comprometió, aunque había stock para esa oferta:

```json
[{"resource_type": "combustible", "total_quantity": 1200, "committed_quantity": 0,
  "available": 1200}]
```

**CP-24. Liberación de una ONG.** Cruz Roja termina sus actividades en la emergencia 7.

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/release/`.
- **Parámetros:** `emergency_id` = `7`.
- **Request body** (`application/json`). Reemplazar el `"string"` de ejemplo:

```json
{"ong_tax_id": "30-12345678-9"}
```

- **Respuesta esperada:** Code `200`. Se liberan los dos compromisos de Cruz Roja: 2000 litros de agua
  y 12 médicos.

```json
{"emergency_id": 7, "released": 2, "quantity_released": 2012}
```

- **Comprobación:** en `catalog` > `GET /api/resources/availability/`, con `resource_type` = `agua`
  y después `medicos`. Siguen activos los compromisos de Caritas (4000 litros) y de MSF (3 médicos):

```json
[{"resource_type": "agua", "total_quantity": 10000, "committed_quantity": 4000,
  "available": 6000}]
```

```json
[{"resource_type": "medicos", "total_quantity": 32, "committed_quantity": 3, "available": 29}]
```

**CP-25. Cierre del proyecto e idempotencia.**

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/release/`.
- **Parámetros:** `emergency_id` = `7`.
- **Request body** (`application/json`). Un objeto vacío cierra el proyecto entero:

```json
{}
```

- **Respuesta esperada:** Code `200`. Se liberan los 4000 litros de Caritas y los 3 médicos de MSF:

```json
{"emergency_id": 7, "released": 2, "quantity_released": 4003}
```

- **Repetir Execute** con el mismo body. Respuesta esperada: Code `200`, sin nada más para liberar:

```json
{"emergency_id": 7, "released": 0, "quantity_released": 0}
```

**CP-26. Re-compromiso después de la liberación.**

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/commitments/`.
- **Parámetros:** `emergency_id` = `7`.
- **Request body:** el del CP-19.
- **Respuesta esperada:** Code `409`. Una oferta liberada no se puede volver a comprometer.

```json
{"released_offers": [11, 12, 13]}
```

**CP-27. Liberación de las emergencias del CP-22.**

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/release/`.
- **Request body:** `{}` en las dos requests.
- **Paso a)** con `emergency_id` = `9`. Si la emergencia 9 fue la que ganó en el CP-22, responde
  Code `200`:

```json
{"emergency_id": 9, "released": 1, "quantity_released": 6}
```

- **Paso b)** con `emergency_id` = `10`. Responde Code `200`, sin nada para liberar (si ganó la 10,
  los resultados de a y b se invierten):

```json
{"emergency_id": 10, "released": 0, "quantity_released": 0}
```

- **Comprobación:** en `catalog` > `GET /api/resources/availability/`, con `resource_type` vacío. La
  disponibilidad vuelve a la inicial, igual que en el CP-14:

```json
[
  {"resource_type": "agua", "total_quantity": 10000, "committed_quantity": 0,
   "available": 10000},
  {"resource_type": "alimentos", "total_quantity": 2300, "committed_quantity": 0,
   "available": 2300},
  {"resource_type": "combustible", "total_quantity": 1200, "committed_quantity": 0,
   "available": 1200},
  {"resource_type": "enfermeros", "total_quantity": 40, "committed_quantity": 0,
   "available": 40},
  {"resource_type": "mantas", "total_quantity": 650, "committed_quantity": 0,
   "available": 650},
  {"resource_type": "medicamentos", "total_quantity": 600, "committed_quantity": 0,
   "available": 600},
  {"resource_type": "medicos", "total_quantity": 32, "committed_quantity": 0,
   "available": 32},
  {"resource_type": "vehiculos", "total_quantity": 8, "committed_quantity": 0,
   "available": 8}
]
```

**CP-28. Permisos sobre compromiso y liberación.**

- **Operación:** `commitments` > `POST /api/emergencies/{emergency_id}/release/`.
- **Parámetros:** `emergency_id` = `7`.
- **Request body:** `{}`.
- **Paso a) Con el token de la ONG:** hacer Logout, autorizar con el token de la ONG (CP-10) y pulsar
  **Execute**. Respuesta esperada: Code `403`.

```json
{"detail": "You do not have permission to perform this action."}
```

- **Paso b) Sin token:** hacer Logout y pulsar **Execute**. Respuesta esperada: Code `401`.

```json
{"detail": "Authentication credentials were not provided."}
```

- `POST /api/emergencies/{emergency_id}/commitments/` responde lo mismo en los dos pasos.
- **Después:** volver a autorizar con el token de `bonita`.

**CP-29 (opcional). Habilitación de la ONG por el administrador nacional.**

Este caso queda al final porque cambia la disponibilidad que usan los casos anteriores. La
habilitación se hace en el panel de administración. Swagger solo se usa para verificarla.

1. Ingresar a `<BASE_URL>/admin/` con `<ADMIN_USER>` / `<ADMIN_PASS>`.
2. Ir a **Ongs**, tildar "ONG de Prueba 01", elegir la acción **Habilitar** y pulsar **Go**.
   Aparece el mensaje "1 ONG(s) enabled."
3. Volver a Swagger, autorizar con el token de la ONG y ejecutar `catalog` > `GET /api/ongs/{tax_id}/`
   con `tax_id` = `30-70000001-5`. En el CP-10 respondía 404. Ahora responde Code `200`:

```json
{
  "tax_id": "30-70000001-5",
  "name": "ONG de Prueba 01",
  "contact_email": "contacto@ongprueba01.org",
  "is_enabled": true,
  "certifications": [
    {"id": 13, "ong_tax_id": "30-70000001-5", "resource_type": "agua", "level": "basic",
     "valid_until": null, "is_valid": true}
  ],
  "resources": [
    {"resource_type": "agua", "total_quantity": 500, "committed_quantity": 0,
     "available": 500}
  ]
}
```

4. Volver a autorizar con el token de `bonita` y ejecutar `catalog` >
   `GET /api/resources/availability/` con `resource_type` = `agua`. El agua ahora suma los 500 litros
   de la ONG:

```json
[{"resource_type": "agua", "total_quantity": 10500, "committed_quantity": 0,
  "available": 10500}]
```

Iniciar sesión en `/admin/` no afecta a Swagger: la API autentica solo por JWT y no usa la cookie de
sesión del admin.

### 6.8 Cómo repetir las pruebas

Vale para Swagger y para curl.

- Los casos de autenticación, catálogo y validación (CP-01 a CP-06 y CP-11 a CP-17) no dependen del
  estado de la base. En el onboarding (CP-07 a CP-10) solo hay que usar un `username` y un `tax_id`
  nuevos.
- Los compromisos (CP-18 a CP-28) quedan registrados aunque se liberen: por eso el CP-26 responde
  `409`. Para repetir la secuencia sobre la misma base, hay que cambiar el `emergency_id` por uno sin
  usar, tanto en el path param como en el body. Por ejemplo: 7 por 107, 9 y 10 por 109 y 110, y 11
  por 111 (con curl, también en `cp19.json`). Los resultados son los mismos, porque cada secuencia
  termina liberando todo lo que comprometió.
- Si la ONG del CP-29 quedó habilitada, la disponibilidad de agua suma 500 litros. Los resultados de
  validación y compromiso de las ONGs del seed no cambian.

## 7. Casos de prueba con curl

### 7.1 Preparación

La precondición es la misma de la 6.1 y el resumen de casos es el de la 6.2. Para repetir las
pruebas, ver la 6.8.

Los comandos son para bash (Linux, macOS, WSL o Git Bash). En los casos con body, el JSON que
queda entre `<<'EOF'` y `EOF` es el mismo que se pega en Swagger. Los bodies del CP-15 y del
CP-19 se guardan en archivos (`cp15.json` y `cp19.json`) porque los reutilizan casos
posteriores. Conviene ejecutar los comandos desde una carpeta temporal.

```bash
export BASE_URL="<BASE_URL>"
TOKEN=$(curl -s -d grant_type=client_credentials -d client_id=bonita -d client_secret=bpm \
  "$BASE_URL/api/auth/token/" \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')
AUTH="Authorization: Bearer $TOKEN"
JSON="Content-Type: application/json"
```

Si no hay `python3`, se puede copiar el `access_token` de la respuesta del CP-01 a mano:
`TOKEN=eyJ...`.

### 7.2 Autenticación

**CP-01. Token de sistema (client credentials).**

```bash
curl -s -X POST "$BASE_URL/api/auth/token/" \
  -d grant_type=client_credentials -d client_id=bonita -d client_secret=bpm
```

Esperado: `200`.

```json
{"access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...", "token_type": "Bearer",
 "expires_in": 3600}
```

**CP-02. Secreto incorrecto.** El mismo comando con `client_secret=wrong`.
Esperado: `401 {"error": "invalid_client"}`.

**CP-03. Grant no soportado.** El mismo comando con `grant_type=password`.
Esperado: `400 {"error": "unsupported_grant_type"}`.

**CP-04. Login JWT.**

```bash
curl -s -X POST "$BASE_URL/api/auth/login/" -H "$JSON" \
  -d '{"username": "bonita", "password": "bpm"}'
```

Esperado: `200 {"refresh": "eyJ...", "access": "eyJ..."}`. Con una clave incorrecta responde
`401 {"detail": "No active account found with the given credentials"}`.

**CP-05. Refresh.** Se usa el `refresh` del CP-04.

```bash
curl -s -X POST "$BASE_URL/api/auth/refresh/" -H "$JSON" \
  -d '{"refresh": "<refresh del CP-04>"}'
```

Esperado: `200 {"access": "eyJ..."}`.

**CP-06. Sin token o con un token inválido.**

```bash
curl -s "$BASE_URL/api/ongs/"
curl -s "$BASE_URL/api/ongs/" -H "Authorization: Bearer abc.def.ghi"
```

Esperado: `401 {"detail": "Authentication credentials were not provided."}` en el primer caso y
`401 {"detail": "Given token not valid for any token type", "code": "token_not_valid", ...}` en el
segundo.

### 7.3 Onboarding y permisos

**CP-07. Registro de una ONG.** Si la base ya se usó, cambiar `username` y `tax_id` por valores que no existan.

```bash
curl -s -X POST "$BASE_URL/api/ongs/register/" -H "$JSON" -d @- <<'EOF'
{
  "username": "ong-prueba-01",
  "password": "Rescate-Seguro-2026",
  "tax_id": "30-70000001-5",
  "name": "ONG de Prueba 01",
  "contact_email": "contacto@ongprueba01.org",
  "certifications": [{"resource_type": "agua", "level": "basic"}],
  "resources": [{"resource_type": "agua", "total_quantity": 500}]
}
EOF
```

Esperado: `201`. La ONG queda pendiente de habilitación.

```json
{"tax_id": "30-70000001-5", "name": "ONG de Prueba 01",
 "contact_email": "contacto@ongprueba01.org", "is_enabled": false}
```

**CP-08. Registro duplicado.** Repetir el CP-07 sin cambios. Esperado: `400`, sin crear nada.

```json
{"username": ["This username is already taken."],
 "tax_id": ["An ONG with this tax id already exists."]}
```

**CP-09. Clave débil.**

```bash
curl -s -X POST "$BASE_URL/api/ongs/register/" -H "$JSON" -d @- <<'EOF'
{"username": "ong-prueba-02", "password": "12345", "tax_id": "30-70000002-3",
 "name": "ONG de Prueba 02"}
EOF
```

Esperado: `400`.

```json
{"non_field_errors": ["This password is too short. It must contain at least 8 characters.",
                      "This password is too common.", "This password is entirely numeric."]}
```

**CP-10. Permisos de un usuario ONG.** Se inicia sesión con el usuario del CP-07 y se guarda su token.

```bash
ONG_TOKEN=$(curl -s -X POST "$BASE_URL/api/auth/login/" -H "$JSON" \
  -d '{"username": "ong-prueba-01", "password": "Rescate-Seguro-2026"}' \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["access"])')
ONG_AUTH="Authorization: Bearer $ONG_TOKEN"

curl -s "$BASE_URL/api/ongs/" -H "$ONG_AUTH"                  # a)
curl -s "$BASE_URL/api/ongs/30-70000001-5/" -H "$ONG_AUTH"    # b)
curl -s -X POST "$BASE_URL/api/validations/" -H "$ONG_AUTH" -H "$JSON" \
  -d '{"emergency_id": 1, "severity": "low", "lots": [], "offers": []}'   # c)
```

Esperado:

- a) `200` con las 4 ONGs del seed. La ONG recién registrada no aparece porque todavía no está habilitada.
- b) `404 {"detail": "No ONG matches the given query."}`.
- c) `403 {"detail": "You do not have permission to perform this action."}`. Solo un cliente de
  sistema puede validar.

### 7.4 Catálogo y consulta

**CP-11. Listado de ONGs.**

```bash
curl -s "$BASE_URL/api/ongs/?enabled=true" -H "$AUTH"
curl -s "$BASE_URL/api/ongs/" -H "$AUTH"
```

Esperado: `200`. La primera llamada devuelve las 4 ONGs habilitadas, ordenadas por nombre:

```json
[{"tax_id": "30-45678901-2", "name": "Bomberos Voluntarios La Plata",
  "contact_email": "bv@laplata.org.ar", "is_enabled": true},
 {"tax_id": "30-23456789-0", "name": "Caritas Argentina",
  "contact_email": "info@caritas.org.ar", "is_enabled": true},
 {"tax_id": "30-12345678-9", "name": "Cruz Roja Argentina",
  "contact_email": "contacto@cruzroja.org.ar", "is_enabled": true},
 {"tax_id": "30-34567890-1", "name": "Medicos Sin Fronteras Argentina",
  "contact_email": "msf-arg@msf.org", "is_enabled": true}]
```

La segunda llamada se hace sin filtro y con el token de sistema. Devuelve además la ONG del CP-07 con
`"is_enabled": false`, porque el sistema ve las ONGs pendientes.

**CP-12. Detalle de una ONG.**

```bash
curl -s "$BASE_URL/api/ongs/30-34567890-1/" -H "$AUTH"
```

Esperado: `200`.

```json
{"tax_id": "30-34567890-1", "name": "Medicos Sin Fronteras Argentina",
 "contact_email": "msf-arg@msf.org", "is_enabled": true,
 "certifications": [
   {"id": 10, "ong_tax_id": "30-34567890-1", "resource_type": "enfermeros",
    "level": "intermediate", "valid_until": null, "is_valid": true},
   {"id": 9, "ong_tax_id": "30-34567890-1", "resource_type": "medicamentos",
    "level": "advanced", "valid_until": null, "is_valid": true},
   {"id": 8, "ong_tax_id": "30-34567890-1", "resource_type": "medicos",
    "level": "advanced", "valid_until": null, "is_valid": true}],
 "resources": [
   {"resource_type": "enfermeros", "total_quantity": 30, "committed_quantity": 0,
    "available": 30},
   {"resource_type": "medicamentos", "total_quantity": 600, "committed_quantity": 0,
    "available": 600},
   {"resource_type": "medicos", "total_quantity": 20, "committed_quantity": 0,
    "available": 20}]}
```

**CP-13. Certificaciones con filtros.**

```bash
curl -s "$BASE_URL/api/certifications/?resource_type=agua&valid=true" -H "$AUTH"
curl -s "$BASE_URL/api/certifications/?ong=30-45678901-2" -H "$AUTH"
```

Esperado: `200`.

- La primera llamada devuelve las certificaciones de agua vigentes: Caritas (`advanced`) y Cruz Roja
  (`basic`). Con el token de sistema también aparece la de la ONG del CP-07. Con `$ONG_AUTH` esa no
  aparece, porque la ONG no está habilitada.
- La segunda llamada devuelve las de Bomberos: `combustible` (`intermediate`) y `vehiculos` (`advanced`).

```json
[{"id": 6, "ong_tax_id": "30-23456789-0", "resource_type": "agua", "level": "advanced",
  "valid_until": null, "is_valid": true},
 {"id": 3, "ong_tax_id": "30-12345678-9", "resource_type": "agua", "level": "basic",
  "valid_until": null, "is_valid": true}]
```

**CP-14. Disponibilidad global.**

```bash
curl -s "$BASE_URL/api/resources/availability/" -H "$AUTH"
curl -s "$BASE_URL/api/resources/availability/?resource_type=medicos" -H "$AUTH"
```

Esperado: `200`. La primera llamada devuelve la tabla de la sección 4, con 8 tipos de recurso y
`committed_quantity` en 0. No suma los 500 litros de la ONG del CP-07 porque está deshabilitada. La
segunda devuelve:

```json
[{"resource_type": "medicos", "total_quantity": 32, "committed_quantity": 0, "available": 32}]
```

### 7.5 Validación por niveles de competencia

Estos casos no modifican la base. Se pueden repetir tantas veces como se quiera.

**CP-15. Emergencia 7, severidad high.** El payload tiene cuatro ofertas:

- Caritas ofrece agua con nivel advanced.
- Cruz Roja ofrece agua con nivel basic.
- Cruz Roja y MSF ofrecen médicos en consorcio.
- Bomberos ofrece enfermeros sin certificación.

```bash
cat > cp15.json <<'EOF'
{
  "emergency_id": 7,
  "severity": "high",
  "lots": [
    {"id": 3, "resource_type": "agua", "quantity_required": 5000},
    {"id": 4, "resource_type": "medicos", "quantity_required": 15},
    {"id": 5, "resource_type": "enfermeros", "quantity_required": 5}
  ],
  "offers": [
    {"id": 11, "lot_id": 3, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
     "partner_tax_ids": [], "quantity_committed": 4000},
    {"id": 12, "lot_id": 3, "resource_type": "agua", "ong_tax_id": "30-12345678-9",
     "partner_tax_ids": [], "quantity_committed": 2000},
    {"id": 13, "lot_id": 4, "resource_type": "medicos", "ong_tax_id": "30-12345678-9",
     "partner_tax_ids": ["30-34567890-1"], "quantity_committed": 15},
    {"id": 14, "lot_id": 5, "resource_type": "enfermeros", "ong_tax_id": "30-45678901-2",
     "partner_tax_ids": [], "quantity_committed": 5}
  ]
}
EOF
curl -s -X POST "$BASE_URL/api/validations/" -H "$AUTH" -H "$JSON" -d @cp15.json
```

Esperado: `200`.

```json
{
  "emergency_id": 7, "severity": "high", "all_lots_covered": false,
  "lots": [
    {"lot_id": 3, "resource_type": "agua", "quantity_required": 5000,
     "quantity_enabled": 6000, "has_primary": true, "covered": true},
    {"lot_id": 4, "resource_type": "medicos", "quantity_required": 15,
     "quantity_enabled": 15, "has_primary": true, "covered": true},
    {"lot_id": 5, "resource_type": "enfermeros", "quantity_required": 5,
     "quantity_enabled": 0, "has_primary": false, "covered": false}
  ],
  "offers": [
    {"offer_id": 11, "lot_id": 3, "resource_type": "agua", "quantity_requested": 4000,
     "assignment": "primary", "competence_level": "advanced",
     "allowed_risk_levels": ["low", "medium", "high", "critical"],
     "enabled_capabilities": ["agua", "alimentos", "mantas"],
     "quantity_enabled": 4000, "reasons": ["Level advanced covers severity high."]},
    {"offer_id": 12, "lot_id": 3, "resource_type": "agua", "quantity_requested": 2000,
     "assignment": "support", "competence_level": "basic",
     "allowed_risk_levels": ["low", "medium"],
     "enabled_capabilities": ["agua", "alimentos", "mantas", "medicos"],
     "quantity_enabled": 2000,
     "reasons": ["Level basic does not cover severity high; support role only."]},
    {"offer_id": 13, "lot_id": 4, "resource_type": "medicos", "quantity_requested": 15,
     "assignment": "primary", "competence_level": "advanced",
     "allowed_risk_levels": ["low", "medium", "high", "critical"],
     "enabled_capabilities": ["agua", "alimentos", "enfermeros", "mantas", "medicamentos",
                              "medicos"],
     "quantity_enabled": 15, "reasons": ["Level advanced covers severity high."]},
    {"offer_id": 14, "lot_id": 5, "resource_type": "enfermeros", "quantity_requested": 5,
     "assignment": "not_enabled", "competence_level": null, "allowed_risk_levels": [],
     "enabled_capabilities": [], "quantity_enabled": 0,
     "reasons": ["Bomberos Voluntarios La Plata: no valid certification for enfermeros."]}
  ]
}
```

Cómo se lee el resultado:

- **Oferta 12 (`support`)**: Cruz Roja es basic en agua y la severidad es high. No se la rechaza:
  queda como apoyo y sus 2000 litros suman a la cantidad del lote.
- **Oferta 13 (consorcio)**: Cruz Roja es intermediate en médicos, pero el consorcio toma el nivel
  advanced de MSF. El stock se arma con los 12 médicos de Cruz Roja y 3 de MSF.
- **Lote 5**: la única oferta es `not_enabled`, así que el lote queda sin cubrir. Por eso
  `all_lots_covered` es `false` y Bonita deriva al Centro Coordinador.

**CP-16. Emergencia 8, severidad critical.** El payload tiene un nivel insuficiente, un stock parcial y una ONG desconocida.

```bash
curl -s -X POST "$BASE_URL/api/validations/" -H "$AUTH" -H "$JSON" -d @- <<'EOF'
{
  "emergency_id": 8,
  "severity": "critical",
  "lots": [
    {"id": 21, "resource_type": "medicos", "quantity_required": 10},
    {"id": 22, "resource_type": "agua", "quantity_required": 8000}
  ],
  "offers": [
    {"id": 31, "lot_id": 21, "resource_type": "medicos", "ong_tax_id": "30-12345678-9",
     "quantity_committed": 10},
    {"id": 32, "lot_id": 22, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
     "quantity_committed": 7000},
    {"id": 33, "lot_id": 22, "resource_type": "agua", "ong_tax_id": "30-00000000-0",
     "quantity_committed": 2000}
  ]
}
EOF
```

Esperado: `200`. Las líneas con `(...)` se omiten.

```text
{
  "emergency_id": 8, "severity": "critical", "all_lots_covered": false,
  "lots": [
    {"lot_id": 21, "resource_type": "medicos", "quantity_required": 10,
     "quantity_enabled": 10, "has_primary": false, "covered": false},
    {"lot_id": 22, "resource_type": "agua", "quantity_required": 8000,
     "quantity_enabled": 6000, "has_primary": true, "covered": false}
  ],
  "offers": [
    {"offer_id": 31, "assignment": "support", "competence_level": "intermediate",
     "allowed_risk_levels": ["low", "medium", "high"], "quantity_enabled": 10,
     "reasons": ["Level intermediate does not cover severity critical; support role only."],
     (...)},
    {"offer_id": 32, "assignment": "primary", "competence_level": "advanced",
     "quantity_requested": 7000, "quantity_enabled": 6000,
     "reasons": ["Level advanced covers severity critical.",
                 "Only 6000 units available; 7000 requested."], (...)},
    {"offer_id": 33, "assignment": "not_enabled", "competence_level": null,
     "quantity_enabled": 0,
     "reasons": ["Owner 30-00000000-0 is unknown.", "30-00000000-0: unknown ONG."], (...)}
  ]
}
```

- El lote 21 no se cubre porque no tiene una oferta `primary`, aunque la cantidad alcance.
- El lote 22 no se cubre porque Caritas solo tiene 6000 litros disponibles y la ONG desconocida no suma.

**CP-17. Payloads inválidos.**

```bash
curl -s -X POST "$BASE_URL/api/validations/" -H "$AUTH" -H "$JSON" \
  -d '{"emergency_id": 7, "severity": "extreme", "lots": [], "offers": []}'
curl -s -X POST "$BASE_URL/api/validations/" -H "$AUTH" -H "$JSON" -d '{"severity": "high"}'
curl -s -X POST "$BASE_URL/api/validations/" -H "$AUTH" -H "$JSON" -d @- <<'EOF'
{"emergency_id": 7, "severity": "low",
 "lots": [{"id": 1, "resource_type": "agua", "quantity_required": 10}],
 "offers": [
   {"id": 1, "lot_id": 1, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
    "quantity_committed": 10},
   {"id": 1, "lot_id": 1, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
    "quantity_committed": 10}]}
EOF
```

Esperado: `400` en los tres casos.

- Severidad inválida: `{"severity": ["\"extreme\" is not a valid choice."]}`.
- Faltan campos: `{"emergency_id": ["This field is required."], "lots": [...], "offers": [...]}`.
- Ofertas con ids repetidos: `{"offers": ["Duplicate ids."]}`.

### 7.6 Compromiso, bloqueo concurrente y liberación

Estos casos sí modifican la base y tienen que ejecutarse en orden.

**CP-18. Compromiso con una oferta no habilitada.** Se envía el mismo body del CP-15, que incluye la
oferta 14 (`not_enabled`), a la ruta de compromisos:

```bash
curl -s -X POST "$BASE_URL/api/emergencies/7/commitments/" -H "$AUTH" -H "$JSON" -d @cp15.json
```

Esperado: `400 {"not_enabled_offers": [14]}`. No se compromete nada: la disponibilidad sigue igual que
en el CP-14.

**CP-19. Compromiso exitoso de las ofertas adjudicadas 11, 12 y 13.**

```bash
cat > cp19.json <<'EOF'
{
  "emergency_id": 7,
  "severity": "high",
  "lots": [
    {"id": 3, "resource_type": "agua", "quantity_required": 5000},
    {"id": 4, "resource_type": "medicos", "quantity_required": 15}
  ],
  "offers": [
    {"id": 11, "lot_id": 3, "resource_type": "agua", "ong_tax_id": "30-23456789-0",
     "partner_tax_ids": [], "quantity_committed": 4000},
    {"id": 12, "lot_id": 3, "resource_type": "agua", "ong_tax_id": "30-12345678-9",
     "partner_tax_ids": [], "quantity_committed": 2000},
    {"id": 13, "lot_id": 4, "resource_type": "medicos", "ong_tax_id": "30-12345678-9",
     "partner_tax_ids": ["30-34567890-1"], "quantity_committed": 15}
  ]
}
EOF
curl -s -X POST "$BASE_URL/api/emergencies/7/commitments/" -H "$AUTH" -H "$JSON" -d @cp19.json
```

Esperado: `201`. La oferta 13 genera dos compromisos, uno por cada miembro del consorcio.

```json
{"emergency_id": 7, "created": 4, "skipped_active_offer_ids": [],
 "commitments": [
   {"offer_id": 11, "ong_tax_id": "30-23456789-0", "resource_type": "agua", "quantity": 4000},
   {"offer_id": 12, "ong_tax_id": "30-12345678-9", "resource_type": "agua", "quantity": 2000},
   {"offer_id": 13, "ong_tax_id": "30-12345678-9", "resource_type": "medicos", "quantity": 12},
   {"offer_id": 13, "ong_tax_id": "30-34567890-1", "resource_type": "medicos", "quantity": 3}]}
```

Para comprobarlo, se repite el CP-14. Esperado: agua con `committed_quantity` 6000 y `available`
4000, y medicos con `committed_quantity` 15 y `available` 17.

**CP-20. Idempotencia.** Se repite el CP-19 sin cambios. Esperado: `200` y el stock no cambia.

```json
{"emergency_id": 7, "created": 0, "skipped_active_offer_ids": [11, 12, 13], "commitments": []}
```

**CP-21. El id de la URL no coincide con el del body.** Se envía `cp19.json` a
`/api/emergencies/8/commitments/`. Esperado: `400 {"emergency_id": "Does not match the URL."}`.

**CP-22. Bloqueo concurrente.** Bomberos tiene 8 vehículos. Se lanzan **en paralelo** dos compromisos
para las emergencias 9 y 10, y cada uno pide 6 vehículos:

```bash
commit_vehiculos() {  # $1 = emergency_id
  curl -s -w ' -> HTTP %{http_code}\n' -X POST "$BASE_URL/api/emergencies/$1/commitments/" \
    -H "$AUTH" -H "$JSON" -d "{\"emergency_id\": $1, \"severity\": \"medium\",
    \"lots\": [{\"id\": ${1}0, \"resource_type\": \"vehiculos\", \"quantity_required\": 6}],
    \"offers\": [{\"id\": ${1}1, \"lot_id\": ${1}0, \"resource_type\": \"vehiculos\",
    \"ong_tax_id\": \"30-45678901-2\", \"quantity_committed\": 6}]}"
}
commit_vehiculos 9 & commit_vehiculos 10 & wait
curl -s "$BASE_URL/api/resources/availability/?resource_type=vehiculos" -H "$AUTH"
```

Esperado: **exactamente uno** de los dos responde `201` y el otro `409`. Cuál de los dos gana depende
del orden en que llegan:

```text
{"emergency_id":9,"created":1,"skipped_active_offer_ids":[],"commitments":[{"offer_id":91,
 "ong_tax_id":"30-45678901-2","resource_type":"vehiculos","quantity":6}]} -> HTTP 201
{"shortfalls":[{"offer_id":101,"resource_type":"vehiculos","requested":6,"missing":4}]}
 -> HTTP 409
```

La disponibilidad final es `committed_quantity: 6` y `available: 2`. Nunca llega a 12 sobre 8. La
segunda transacción espera el `SELECT ... FOR UPDATE` de la primera y, cuando lo obtiene, ve el stock
ya actualizado. Si se ejecutan uno después del otro (por ejemplo, desde Swagger), el resultado es el
mismo: el segundo responde `409`. La suite automática también prueba la concurrencia real con hilos
(sección 8).

**CP-23. Atomicidad (todo o nada).** La emergencia 11 pide 500 de combustible (hay stock suficiente) y
6 vehículos (solo quedan 2):

```bash
curl -s -X POST "$BASE_URL/api/emergencies/11/commitments/" -H "$AUTH" -H "$JSON" -d @- <<'EOF'
{
  "emergency_id": 11,
  "severity": "medium",
  "lots": [
    {"id": 110, "resource_type": "combustible", "quantity_required": 500},
    {"id": 111, "resource_type": "vehiculos", "quantity_required": 6}
  ],
  "offers": [
    {"id": 112, "lot_id": 110, "resource_type": "combustible", "ong_tax_id": "30-45678901-2",
     "quantity_committed": 500},
    {"id": 113, "lot_id": 111, "resource_type": "vehiculos", "ong_tax_id": "30-45678901-2",
     "quantity_committed": 6}
  ]
}
EOF
curl -s "$BASE_URL/api/resources/availability/?resource_type=combustible" -H "$AUTH"
```

Esperado: `409 {"shortfalls": [{"offer_id": 113, "resource_type": "vehiculos", "requested": 6,
"missing": 4}]}`. El combustible sigue en `committed_quantity: 0` y `available: 1200`: la oferta que sí
entraba tampoco se comprometió.

**CP-24. Liberación de una ONG.** Cruz Roja termina sus actividades en la emergencia 7.

```bash
curl -s -X POST "$BASE_URL/api/emergencies/7/release/" -H "$AUTH" -H "$JSON" \
  -d '{"ong_tax_id": "30-12345678-9"}'
```

Esperado: `200 {"emergency_id": 7, "released": 2, "quantity_released": 2012}`. Se liberan sus dos
compromisos, 2000 litros de agua y 12 médicos. En la disponibilidad, agua queda en 4000 comprometido
y medicos en 3 comprometido: siguen activos Caritas y MSF.

**CP-25. Cierre del proyecto e idempotencia.**

```bash
curl -s -X POST "$BASE_URL/api/emergencies/7/release/" -H "$AUTH" -H "$JSON" -d '{}'
curl -s -X POST "$BASE_URL/api/emergencies/7/release/" -H "$AUTH"
```

Esperado: la primera llamada devuelve `200 {"emergency_id": 7, "released": 2, "quantity_released": 4003}`
(4000 litros de Caritas y 3 médicos de MSF). La segunda, que va sin body, devuelve
`200 {"emergency_id": 7, "released": 0, "quantity_released": 0}`.

**CP-26. Re-compromiso después de la liberación.** Se repite el CP-19.
Esperado: `409 {"released_offers": [11, 12, 13]}`. Una oferta liberada no se puede volver a
comprometer.

**CP-27. Liberación de las emergencias del CP-22.**

```bash
curl -s -X POST "$BASE_URL/api/emergencies/9/release/" -H "$AUTH"
curl -s -X POST "$BASE_URL/api/emergencies/10/release/" -H "$AUTH"
curl -s "$BASE_URL/api/resources/availability/" -H "$AUTH"
```

Esperado: la emergencia que ganó el CP-22 responde `released: 1, quantity_released: 6` y la otra
`released: 0`. La disponibilidad vuelve a ser **la tabla inicial de la sección 4**, con todo
`committed_quantity` en 0.

**CP-28. Permisos sobre compromiso y liberación.**

```bash
curl -s -X POST "$BASE_URL/api/emergencies/7/release/" -H "$ONG_AUTH"
curl -s -X POST "$BASE_URL/api/emergencies/7/release/" -H "$JSON" -d '{}'
```

Esperado: `403 {"detail": "You do not have permission to perform this action."}` con el token de la
ONG, y `401 {"detail": "Authentication credentials were not provided."}` sin token. Lo mismo pasa con
`commitments/`.

**CP-29 (opcional). Habilitación de la ONG por el administrador nacional.**

1. Ingresar a `<BASE_URL>/admin/` con `<ADMIN_USER>` / `<ADMIN_PASS>`.
2. Ir a **Ongs**, tildar "ONG de Prueba 01", elegir la acción **Habilitar** y pulsar **Go**.
   Aparece el mensaje "1 ONG(s) enabled."
3. Repetir el CP-10 b): ahora responde `200` con la certificación de agua y el recurso declarado
   (500 litros disponibles).
4. Repetir el CP-14: agua pasa a `total_quantity: 10500`.

Este caso queda al final porque cambia la disponibilidad que usan los casos anteriores.

## 8. Pruebas automatizadas

La API tiene una suite de 78 tests con pytest y pytest-django. Corre contra PostgreSQL real, porque
los tests de locking lo requieren:

```bash
cd app_sistema_nacional
make up && make test        # uv run pytest -q  ->  78 passed
```

| Archivo | Tests | Qué cubre |
|---|---|---|
| `apps/ongs/tests/test_auth.py` | 10 | Client credentials, login/refresh, grupo `system`, rechazos y límite de requests. |
| `apps/ongs/tests/test_onboarding_catalog.py` | 14 | Registro, rollback ante errores, filtros del catálogo, visibilidad e idempotencia del seed. |
| `apps/commitments/tests/test_validation.py` | 22 | primary / support / not_enabled, consorcio, vencimientos, stock parcial, contrato del payload de la app local. |
| `apps/commitments/tests/test_commit_release.py` | 17 | Compromiso, faltantes con rollback, idempotencia, liberación total/parcial, concurrencia. |
| `tests/test_config.py`, `tests/test_settings.py` | 15 | Migraciones al día, admin, configuración por variables de entorno. |

Dos tests prueban la concurrencia real. Cada uno abre dos hilos con conexiones independientes a
PostgreSQL y los sincroniza con una barrera para que entren al mismo tiempo:

- `test_concurrent_commits_never_oversell`: dos emergencias piden 7 unidades sobre un stock de 10.
  Una se compromete, la otra recibe un conflicto y el stock comprometido queda en 7.
- `test_concurrent_identical_commits_count_once`: la misma request dos veces en paralelo crea un
  solo compromiso.

## 9. Estimación vs. tiempo real: Etapa 3

Estimación tomada del grooming de la Etapa 3 (entregado con la Entrega 2).

| # | Tarea | Encargado | Estimado (h) | Real (h) | Desvío (h) | Estado |
|---|---|---|---|---|---|---|
| 1 | Diseño y modelado de la API externa del Sistema Nacional | Panelo Tomas | 4 | ___ | ___ | Completada |
| 2 | Seguridad y autenticación con JWT | Dias Lourenco Manuel | 5 | ___ | ___ | Completada |
| 3 | Endpoints críticos: validación y bloqueo concurrente de recursos | Colli Lucio y García Aragon Alejo | 6 | ___ | ___ | Completada |
| 4 | Contenerización con Docker y Docker Compose | Santa Cruz Joaquín | 4 | ___ | ___ | Completada |
| 5 | Integración de conectores REST en Bonita BPM | Colli Lucio y Dias Lourenco Manuel | 6 | ___ | ___ | En curso |
| 6 | Pruebas de integración y casos de prueba | García Aragon Alejo y Panelo Tomas | 4 | ___ | ___ | ___ |
| | **Total** | | **29** | **___** | **___** | |

Tareas realizadas que no estaban en el grooming:

| Tarea | Encargado | Real (h) |
|---|---|---|
| Deploy de la API y la base en el cloud (Render) | ___ | ___ |
| Documentación de la entrega (este documento y Swagger) | ___ | ___ |

**Análisis de desvíos:** ___

## 10. Planificación de la Entrega 4

Tareas necesarias para la Entrega 4 (semana del 05/11):

| # | Tarea | Descripción | Encargado | Estimado (h) |
|---|---|---|---|---|
| 1 | Completar los conectores REST de Bonita contra la API Nacional | Token Bearer, "Validación Externa", "Registrar Compromiso Nacional" y "Liberar Recursos", con manejo de errores 400/409. Se arrastra de la tarea 5 de la Etapa 3. | ___ | ___ |
| 2 | Pruebas de integración de punta a punta | App local, Bonita y la API Nacional: caminos principal y alternativos, bloqueo y token vencido. Se arrastra de la tarea 6 de la Etapa 3. | ___ | ___ |
| 3 | Decisión del Centro Coordinador ante cobertura insuficiente | Pantalla y avance de la tarea de Bonita: reabrir la convocatoria, reformular lotes o continuar con cobertura parcial. | ___ | ___ |
| 4 | Adjudicación y notificación | El Operador Municipal ve solo las ofertas validadas y adjudica. Se notifica a las ONGs seleccionadas. | ___ | ___ |
| 5 | Ejecución y cierre bilateral | Monitoreo del Coordinador. La ONG marca sus actividades como finalizadas y se dispara la liberación en la API Nacional. | ___ | ___ |
| 6 | Diagrama de Gantt con desvíos | Todas las actividades realizadas hasta el momento, con sus desvíos, y las restantes para la entrega final. | ___ | ___ |
| 7 | Validación de estimaciones y planificación de la Entrega 5 | Comparar las horas reales con esta estimación y planificar el dashboard y el informe final. | ___ | ___ |
| | **Total** | | | **___** |
