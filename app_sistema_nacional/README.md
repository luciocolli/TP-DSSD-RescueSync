# RescueSync - National System API

REST API for the national resource and risk management system (Entrega 3). Bonita is its only
machine client: it validates offers against ONG competences, commits resources with PostgreSQL row
locking and releases them when a project closes. ONGs can self-register through the onboarding
endpoint. It has its own database and is independent of `app_local/`.

Swagger UI: `/api/docs/` (always on; `/` redirects there). OpenAPI schema: `/api/schema/`.

## Quickstart

Run from `app_sistema_nacional/`. Ports: PostgreSQL on 5433, API on 8001, so it runs next to
`app_local` (5432 / 8000).

```bash
cp .env.example .env
make up          # postgres only
make install     # uv sync
make migrate
make seed        # 4 demo ONGs + the `bonita` system client
make run         # http://localhost:8001/api/docs/
make test
make lint
make up-all      # db + api container (docker compose up -d --build)
make down
```

## Environment variables

| Variable | Default (dev only) | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | insecure dev key (only if `DJANGO_DEBUG=true`) | Django secret. Mandatory otherwise; startup fails without it. |
| `DJANGO_DEBUG` | `false` | Debug mode. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated hosts. |
| `DJANGO_BEHIND_PROXY` | `false` | Trust `X-Forwarded-Proto` (set `true` behind Render). |
| `NUM_PROXIES` | `0` | Proxies in front of the app; set `1` on Render so throttles see the client IP. |
| `CSRF_TRUSTED_ORIGINS` | empty | Comma-separated origins with scheme (needed behind HTTPS). |
| `DATABASE_URL` | `postgres:///rescuesync_nacional` | PostgreSQL URL. |
| `POSTGRES_PORT` | `5433` | Host port of the compose database. |
| `JWT_ACCESS_MINUTES` | `60` | Access token lifetime; also reported as `expires_in`. |
| `THROTTLE_ANON` | `20/hour` | Rate limit of the public onboarding endpoint. |
| `THROTTLE_AUTH` | `30/min` | Rate limit of `auth/token/` and `auth/login/`. |

## Endpoints

All routes are under `/api/`. "system" means a user in group `system` (or a superuser).

| Group | Route | Auth |
|---|---|---|
| Auth | `POST auth/login/`, `POST auth/refresh/` | public (JWT pair, for humans) |
| Auth | `POST auth/token/` | public (OAuth2 client credentials, form-encoded) |
| Onboarding | `POST ongs/register/` | public, throttled |
| Catalog | `GET ongs/?enabled=true`, `GET ongs/{tax_id}/` | JWT |
| Catalog | `GET certifications/?ong=&resource_type=&valid=true` | JWT |
| Catalog | `GET resources/availability/?resource_type=` | JWT |
| Validation | `POST validations/` | system |
| Commitments | `POST emergencies/{id}/commitments/` | system |
| Commitments | `POST emergencies/{id}/release/` | system |

Notes:
- With `DJANGO_DEBUG=false` (including `make up-all`) cookies are `Secure`, `DJANGO_SECRET_KEY` must be set in `.env`.
- `seed_nacional` only creates missing rows; it never overrides enabled state, stock or certification validity. It always resets the `bonita` password to `bpm` (the Bonita default, as in app_local).
- Non-system users only see enabled ONGs in the catalog.
- The owner ONG of an offer must be registered and enabled, otherwise the offer is `not_enabled`; the competence level can come from any enabled certified consortium member.
- Registered ONGs start disabled. A national administrator enables them in `/admin/` with the
  "Habilitar" action.
- Validation never rejects: each offer gets `assignment` = `primary`, `support` or `not_enabled`
  with `reasons`. `all_lots_covered` feeds the Bonita gateway.
- Commit is atomic and idempotent per offer. A shortfall returns `409` with `{"shortfalls": [...]}`
  and commits nothing. Re-committing offers whose commitments were all released returns `409` with `{"released_offers": [...]}`. Release accepts an optional `{"ong_tax_id": "..."}`; an empty body
  releases the whole project.
- The validation and commit bodies are the payload of app_local's
  `GET /api/emergencies/<id>/offers/`. See `apps/commitments/tests/payload.json`.

## Examples

```bash
# Token (OAuth2 client credentials)
TOKEN=$(curl -s -d grant_type=client_credentials -d client_id=bonita -d client_secret=bpm \
  http://localhost:8001/api/auth/token/ | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')

# Validate a consolidated payload
curl -s -X POST http://localhost:8001/api/validations/ \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d @apps/commitments/tests/payload.json

# Availability
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8001/api/resources/availability/
```

## Deploy (Docker)

The `Dockerfile` runs `migrate` and then gunicorn on `$PORT` (default 8000). Set the variables above;
for Render use the folder `app_sistema_nacional` as Root Directory. Seed against the deployed
database with `python manage.py seed_nacional` and create an admin with
`python manage.py createsuperuser`.
