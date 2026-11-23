# RescueSync - agent guide

`AGENTS.md` and `CLAUDE.md` are identical copies of this file. Edit both in the same commit.

RescueSync is the DSSD 2026 final project for Grupo 17. It coordinates disaster response between municipalities, a regional coordination center, NGOs (ONGs) and a national system.

## Repo layout

- `app/` is the Bonita BPM project (Bonita 10.4, Maven), delivered in Entrega 1. Do not modify it unless the task asks for it.
- `app_local/` is the Django web app that talks to Bonita (Entrega 2 onward). Almost all work happens here.
- `docs/` holds the assignment and the group's deliveries. Do not edit it unless the group asks for an update.
- `app_local/README.md` has the env var table, demo credentials, the full endpoint and role table, and the manual test flow. Keep it in sync when routes, roles or the seed change.

## Docs: read these before scoping a task

- `docs/Trabajo integrador 2026.md` is the assignment. It defines the domain rules and what each Entrega must contain.
  - Dates are dd/mm, all deliveries are mandatory.
  - Entrega 3 (week of 22/10) is a dockerized cloud REST API with JWT and Swagger. It covers ONG competence validation and resource lock/commit/release using PostgreSQL locking.
  - Entrega 4 (05/11) is a Gantt chart with deviations.
  - Entrega 5 (19/11) is the final report plus the dashboard combining local data with Bonita API data.
- `docs/DSSD-Grupo17-Entrega1.md` is what was delivered for Entrega 1: the BPM model and its rationale.
- `docs/Grooming Entrega 2 - DSSD.md` is the Entrega 2 grooming. It also holds the Entrega 3 task plan.
- `docs/Correccion-Entrega2.md` is the professor's feedback on Entrega 2. It is already applied on the current branch:
  - Province to locality selects.
  - The lot `is_support` field was dropped.
  - Each ONG representative belongs to exactly one ONG.
  - Consortium is explicit with acceptance: the offer owner picks partner ONGs in the offer form (`OfferPartner`, `apps/offers/consortium.py`); each partner gets a notification and accepts or rejects while the window is open; pending invitations expire when Bonita's GET callback closes the window. Only accepted partners go to the national API (`partner_tax_ids` in `consolidated_payload`). The owner stays responsible for everything (edit, withdraw, adjudication, finish); invited ONGs only see the offer read-only. The offer form also keeps the read-only panel of the other ONGs' offers (`Emergency.partner_ongs`).

## Rules for `app_local/`

1. **Stack**: Django 5.1, DRF, HTMX 2 and Tailwind (CDN for now), on PostgreSQL 16. Do not add frontend frameworks, UI libraries or other ORMs.
2. **Dependencies**: only through `uv add <pkg>`, never `pip install`. Do not add a dependency that is not justified.
3. **Settings**: `config/settings.py` is configured entirely by env vars through `django-environ` (see `.env.example`). Defaults are for local dev only. Never hardcode URLs or real secrets.
4. **Apps** live in `apps/<name>/`: `accounts`, `bonita`, `dashboard`, `emergencies`, `geo`, `offers`, `organizations`. Each app has the standard files it needs (`models.py`, `admin.py`, `urls.py`, `views.py`, `forms.py`, `tests/`, `migrations/`). `dashboard` has no models.
5. **Models**: the custom user is `apps.accounts.models.User`; use `get_user_model()` and never `django.contrib.auth.models.User`. Every FK, O2O and M2M declares an explicit `related_name`.
6. **RBAC**: use `@role_required(...)` for function views and `IsInRole(...)` for DRF permissions. HTMX partial views also take `@htmx_only` as the outermost decorator. All three live in `apps/accounts/decorators.py`.
7. **Bonita**: every HTTP request to Bonita goes through `apps.bonita.client.BonitaClient`. Views and services never make requests directly. They may import `httpx` only to catch its exceptions.
8. **Tests**: pytest only, with no extra frameworks. Use one `tests/` folder per app with `test_*.py` files.
9. **Templates** extend `base.html`.
10. **No emojis** in code, comments, UI copy or commits.
11. **No `Co-Authored-By`** or AI attribution in commits.
12. **Commits** use conventional commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`).

## Commands

Run everything from `app_local/`. PostgreSQL must be running for tests too, because pytest-django creates a `test_` database on the same `DATABASE_URL`.

```bash
make up            # docker compose: postgres:16 only (Bonita is NOT included)
make down          # docker compose down
make install       # uv sync
cp .env.example .env
make migrate       # makemigrations + migrate
make seed          # load_georef + seed_demo (idempotent)
make seed-reset    # flush the whole DB (all rows), then migrate + load_georef + seed_demo
uv run python manage.py seed_happy_path   # delete every emergency, publish one fully coverable (needs seed_demo)
make run           # runserver on :8000
make shell         # manage.py shell
make test          # uv run pytest -q
make lint          # ruff check + ruff format --check
make check         # manage.py check

uv run pytest apps/offers/tests/test_versioning.py -q                 # one file
uv run pytest apps/offers/tests/test_versioning.py::test_name -q      # one test
```

- Ruff targets py312 with line-length 100 and the rules `E, F, I, B, UP, W` (`E501` ignored).
- `seed_happy_path` (in `emergencies`) deletes every emergency, moves the emergency id sequence to the current Unix minute (an id the shared national API on Render has never seen, so commits never hit its 409 for reused ids), restores the demo ONGs' inventory and certifications (the same ones Render holds), and creates one high-severity emergency in `lots_published` with small quantities that fit Render's remaining stock and that the national validation fully covers; it starts the Bonita case as `operador.municipal` and publishes the lots as `coordinador.regional` (`--no-bonita` skips that). It needs no reset of the national side.
- `seed_demo` (in `accounts`) creates the RBAC groups, users that mirror the Bonita organization in `app/organizations/RescueSync.xml`, and demo municipalities, ONGs (with certifications and inventory that mirror `seed_nacional`; keep them in sync), emergencies, lots, offers with versions (several ONGs on the open Quilmes emergency), and ProcessInstances. `load_georef` (in `geo`) loads the geography.
- Demo users all share the password `bpm` (see `app_local/README.md`). The `admin` user is a superuser. With Bonita down, the login falls back to `ModelBackend`, so demo users still work.
- `tests/test_config.py` runs `makemigrations --check` and admin smoke tests over every registered model. A model change without its migration, or an admin that breaks, fails the suite.

## Architecture

### Bonita <-> Django contract

Bonita owns the process flow and the offer-window timer. Django owns forms and data. The integration runs in two directions, and both depend on names that must match `app/diagrams/RescueSync_BPM-1.0.proc` exactly.

**Django to Bonita**

- All HTTP to Bonita goes through `apps/bonita/client.py` `BonitaClient` (httpx, form login at `/loginservice`, `X-Bonita-API-Token` header).
- Calls happen explicitly from views through `apps/bonita/services.py`. There are no signals.
  - `emergency_create` calls `start_emergency_process`. It instantiates the process with contract inputs `emergencia_id_input` and `duracion_minutos_input`, then auto-executes the human task "Registrar Emergencia".
  - `lot_create` calls `advance_lot_publication` when an emergency moves from `registered` to `lots_published`. It executes "Revisar informacion y desglosar en Lotes de Necesidades".
  - Later human tasks go through `complete_task(emergency, task_name, contract, **bonita_credentials(request))`, with the task names as `TASK_*` constants in `services.py`: "Decidir Curso de Accion" (`inputDecision` = `reabrir`, `reformular` or `coberturaParcial`), "Seleccionar y Adjudicar Ofertas" (`ofertasAdjudicadasInput`, the JSON of the adjudicated offers built by `consolidated_payload`), "Monitorear tareas", and "Recibe notificacion y marca actividades finalizadas" (run once every adjudicated ONG has finished).
  - Reads: `read_case_variable` (Monitoreo shows `codigo_compromiso`) and `fetch_archived_flow_nodes` (dashboard metrics 8.2 and 8.5), both with the technical user from settings.
- `BONITA_PROCESS_ID` is the process **name**, resolved to a numeric id on each call.
- Bonita calls are **best-effort**. Failures are logged and stored as `ProcessInstance.status="error"` with `last_error`, and never block the user flow. Without Bonita running, emergencies still get created.

**Bonita to Django**

- When the timer fires, Bonita's REST connector calls `GET /api/emergencies/<id>/offers/`.
  - It is handled by `apps/bonita/views.py` `OffersByEmergencyView`.
  - Auth is the header `X-Internal-Token == BONITA_API_TOKEN`, with no DRF auth.
  - Side effect: the emergency moves from `lots_published` to `awaiting_validation`, which closes the offer window.
- After "Validacion Externa", Bonita forwards the national validation response to `POST /api/emergencies/<id>/validation/` (`ValidationResultView`, same token). `apply_validation_result` stores `assignment`, `quantity_enabled` and `validation_reasons` on each offer, moves enabled offers to `validated` and the rest to `rejected`, and the emergency to `awaiting_decision` or `awaiting_adjudication` from `all_lots_covered`. Idempotent.
- `docs/Configuracion-Bonita.md` lists the Studio changes these endpoints and contracts need (parameters, connectors, contract input, token refresh). The `.proc` in the repo does not have them yet.

### Authentication

- `AUTHENTICATION_BACKENDS` tries `apps.accounts.backends.BonitaAuthBackend` first, then `ModelBackend` for local superusers.
- The Bonita backend logs into Bonita with the user's credentials, maps the user's first Bonita membership role through `BONITA_ROLE_MAP` (unknown roles map to `auditor`), and upserts the Django `User`.
- It keeps the Bonita credentials in the session so later views can act in Bonita as that user.
- Real logins therefore need the users in `app/organizations/RescueSync.xml` deployed in Bonita.
- The API also exposes DRF token auth at `POST /api/auth/token/`. Entrega 3 asks for JWT.

### RBAC

- Roles are strings in `apps/accounts/rbac.py`: `operador_municipal`, `centro_coordinador`, `representante_ong`, `auditor`. Superusers pass every role check.
- `RoleContextMiddleware` syncs each user to the Django Group that matches their role.
- Views gate access with `@role_required(...)`.
- Data scoping happens **in each view**, not in a manager:
  - Operators see only their municipality's emergencies.
  - ONG representatives list and open only offers where `ong=user.ong`. On the offer form they also see, read-only, other ONGs' submitted/validated/adjudicated offers on the same emergency (`Emergency.visible_offers()`).
- The DRF `EmergencyViewSet` and `OfferViewSet` are read-only, gated with `IsInRole` and scoped in `get_queryset` (operator: own municipality; ONG rep: own ONG; reps cannot list emergencies).
- Operators adjudicate only their municipality's emergencies; ONG reps manage only their ONG's inventory and notifications.

### Domain state

- Emergency statuses run `registered -> lots_published -> awaiting_validation -> (awaiting_decision ->) awaiting_adjudication -> adjudicated -> executing -> closed`. From `awaiting_decision` the coordinator can also go back to `registered` (reformular), which deletes the lots and their offers so new lots start from zero. `reabrir` (back to `lots_published`, validated/rejected offers reset to `submitted`) is still accepted on POST but hidden from the decide form.
- There is no state machine. Transitions are coded in views and services:
  - `emergencies/views.py` `lot_create` sets `lots_published` and notifies every active ONG of the new call (`apps/offers/notifications.py` `notify_new_call`, also used by `reabrir` and `seed_happy_path`). `Notification.selected` is True/False only on adjudication results and None on other notices.
  - The GET callback sets `awaiting_validation`; the validation callback sets `awaiting_decision` or `awaiting_adjudication` and offers to `validated`/`rejected`.
  - `emergency_decide`, `emergency_adjudicate` (offers to `adjudicated`/`rejected`, one `Notification` per offer), `emergency_start_execution` (`executing`).
  - `offers/views.py` `offer_withdraw` (`withdrawn`, new version) and `finish_activities` (sets `Offer.finished_at`; the last ONG closes the emergency).
  - Local state always advances; Bonita failures only land on the `ProcessInstance`.
- The offer window is enforced in `offers/views.py`: create and edit are allowed only while the emergency is `lots_published` and the offer is draft or submitted.
- Offer versioning is manual. `offer_edit` bumps `Offer.version` and writes an immutable `OfferVersion` JSON snapshot (it includes the partners with their invitation status; answering an invitation does not version the offer). The DRF API does not create versions.
- `Lot.quantity_covered` sums validated and adjudicated offers. `Lot.quantity_enabled`, `has_primary` and `is_covered` reproduce the national coverage from the stored assignments.
- `organizations` holds `ONG`, `Certification` and `InventoryItem` (CRUD for the ONG rep under `/organizations/inventory/`). `offers` also holds `Notification`.
- The inventory shows declared, committed and free units (`apps/organizations/stock.py`). Committed comes from `Emergency.national_commitments`, the per-ONG split of the national commit that Bonita reports to `POST /api/emergencies/<id>/commitment/`; until it arrives, adjudicated offers count for their owner. Units free up when the emergency closes. `InventoryItem.available_quantity` stays the declared total.
- `dashboard/metrics.py` computes the section 8 metrics (8.1 to 8.5); 8.2 and 8.5 come from one fetch of the Bonita archived flow nodes (`process_metrics`) and load as an HTMX partial (`/dashboard/stage-times/`) that fills the 8.2 card and swaps 8.5 into its own card out of band and `/dashboard/export/` serves CSV or JSON. Charts use Chart.js from cdnjs on the dashboard page only.
- Geography (`apps/geo`) comes from a committed Georef JSON (`apps/geo/data/georef.json`, loaded by `load_georef`, no network).
  - HTMX is used on two forms:
    - The emergency form's province to locality select calls `/geo/localities/?province=<id>`, which returns `templates/geo/_locality_options.html`.
    - The offer form's emergency select (only `lots_published` emergencies) calls `/offers/lots/?emergency=<id>`, which returns `templates/offers/_lot_options.html` (that emergency's lots) into `#id_lot`. On `change` of `#id_emergency`, the `#other-offers` panel also refreshes from `/offers/other/?emergency=<id>`, which returns `templates/offers/_other_offers.html` (other ONGs' offers on that emergency).
    - The three partial views use `@htmx_only` (in `apps/accounts/decorators.py`) and return 404 to non-HTMX requests, even logged out or with the wrong role. Tests must send `HX-Request: true`.

### Layout notes

- `config/api_urls.py` mounts DRF under `/api/`. drf-spectacular docs at `/api/docs/` exist only when `DEBUG=True`.
- `dashboard` is the root redirect target (`/dashboard/`).
- Templates are project-level in `app_local/templates/<app>/`. Partials are prefixed with `_`.
- Test fixtures live in the root `app_local/conftest.py`. Per-app tests live in `apps/<app>/tests/`; `app_local/tests/` holds only project-level config tests.

## Testing gotchas

- The autouse fixture `block_bonita_http` replaces httpx in `apps.bonita.client`. Any Bonita request made during a test **fails that test at teardown**, even if production code swallowed the error. Use the `bonita_transport(handler)` fixture to fake Bonita responses.
- Authenticate with the `client_as(user)` fixture, which uses `force_login`. Never use `client.login()`, because it goes through `BonitaAuthBackend`.
  - When a test needs the login path, patch `apps.accounts.backends.BonitaClient` (for example `side_effect=ConnectionError`) so `ModelBackend` takes over.
- `time.sleep` is patched out (the autouse `no_sleep` fixture). Bonita services sleep and retry while waiting for human tasks to appear.
- Passwords use a fast hasher in tests (the autouse `fast_password_hasher` fixture).
- Reuse the conftest factories (`make_user`, `make_emergency`, `muni`, `ong`, `lot`, `offer`, and the role users `operador`, `coordinador`, `rep_ong`, `auditor`, `superuser`) instead of building objects by hand.

## Working with agents

- When a task crosses 4+ files or touches the full Bonita flow, delegate it to a sub-agent. Run atomic patches inline.
