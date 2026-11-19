# RescueSync - National System API

REST API for the national resource and risk management system (Entrega 3). Bonita is its only
machine client: it validates offers against ONG competences, commits resources with PostgreSQL row
locking and releases them when a project closes. National administrators (superusers) log in
through `auth/login/`. ONGs self-register through the onboarding endpoint, without credentials:
they never log in. It has its own database and is independent of `app_local/`.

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
uv run python manage.py seed_nacional --reset  # back to the demo values, deletes every commitment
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
| `SEED_ON_START` | `false` | Container only: `true` runs `seed_nacional` after `migrate` on every start. |
| `SEED_RESET` | `false` | `true` makes `seed_nacional` run with `--reset` (needs `SEED_ON_START=true` in the container). **Deletes every commitment on every start**, including Render's wake-ups: turn it back to `false` after the reset. |
| `DJANGO_SUPERUSER_USERNAME` | empty | Superuser that `seed_nacional` creates or updates (needs the password too). |
| `DJANGO_SUPERUSER_PASSWORD` | empty | Its password; re-seeding resets it to this value. |
| `DJANGO_SUPERUSER_EMAIL` | empty | Optional email of that superuser. |

## Endpoints

All routes are under `/api/`. "system" means a user in group `system` (or a superuser).

| Group | Route | Auth |
|---|---|---|
| Auth | `POST auth/login/` | public; superusers only (JWT `access`, no refresh) |
| Auth | `POST auth/token/` | public (OAuth2 client credentials, form-encoded) |
| Onboarding | `POST ongs/register/` | public, throttled |
| Catalog | `GET ongs/?enabled=true\|false`, `GET ongs/{tax_id}/` | JWT |
| Catalog | `GET certifications/?ong=&resource_type=&valid=true\|false` | JWT |
| Catalog | `GET resources/availability/?resource_type=` | JWT |
| Validation | `POST validations/` | system |
| Commitments | `POST emergencies/{id}/commitments/` | system |
| Commitments | `POST emergencies/{id}/release/` | system |

Notes:
- With `DJANGO_DEBUG=false` (including `make up-all`) cookies are `Secure`, `DJANGO_SECRET_KEY` must be set in `.env`.
- `seed_nacional` only creates missing rows; it never overrides enabled state, stock or certification validity. `--reset` (or `SEED_RESET=true`) does: it deletes every commitment (deleted, not released, so reused app_local ids never answer 409), re-enables the 4 demo ONGs, restores their stock with nothing committed and replaces their certifications with the seed ones. The ONG admin action "Restablecer datos de demo" runs the same reset without a redeploy. It always resets the `bonita` password to `bpm` (the Bonita default, as in app_local).
- With `DJANGO_SUPERUSER_USERNAME` and `DJANGO_SUPERUSER_PASSWORD` set, `seed_nacional` also creates
  that superuser, or resets its password and email if it exists. It never promotes an existing
  non-superuser account (for example `bonita`, or a user left by an older onboarding that still
  created credentials).
- `auth/login/` only accepts superusers. Any other account gets the same `401` as bad
  credentials, so the response does not reveal which accounts exist. Bonita uses `auth/token/`.
- `ongs/register/` creates only the ONG, its certifications and its resources; it creates no user.
- Non-system users only see enabled ONGs in the catalog.
- Boolean filters accept `true`/`1`/`yes` and `false`/`0`/`no`; an empty or unknown value does not
  filter. `enabled=false` lists pending ONGs (system only); `valid=false` lists expired certifications.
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

The `Dockerfile` runs `migrate`, then `seed_nacional` if `SEED_ON_START=true`, and then gunicorn on
`$PORT` (default 8000). Set the variables above; for Render use the folder `app_sistema_nacional` as
Root Directory.

Render's free plan has no shell, so the seed and the admin come from the environment:

1. Set `SEED_ON_START=true`, `DJANGO_SUPERUSER_USERNAME` and `DJANGO_SUPERUSER_PASSWORD` (and
   optionally `DJANGO_SUPERUSER_EMAIL`) on the service.
2. Leave the service's "Docker Command" empty; a value there replaces the image `CMD`.
3. Deploy or restart. The log shows `Seeded 4 ONGs ...` and the superuser line. Re-runs on later
   starts are safe because the seed is idempotent.
4. To start a demo from clean data, use the admin action "Restablecer datos de demo" on the ONG list
   (`/admin/ongs/ong/`, select any ONG). The alternative is `SEED_RESET=true` plus a restart, then
   setting it back to `false`: the free plan restarts on every wake-up and would wipe the commitments
   in the middle of a demo.
