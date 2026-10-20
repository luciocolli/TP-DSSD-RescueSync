FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.10.11 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies first: this layer is cached until the lockfile changes.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

RUN useradd --system --create-home app
COPY --chown=app . .

# Dummy secret: collectstatic only needs settings to import.
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput

USER app

EXPOSE 8000

# SEED_ON_START=true also runs the idempotent seed (Render's free plan has no shell).
# ponytail: migrate/seed-on-start assume a single instance; move them to a release step to scale out
CMD ["sh", "-c", "python manage.py migrate --noinput && if [ \"$SEED_ON_START\" = true ]; then python manage.py seed_nacional; fi && gunicorn config.wsgi -b 0.0.0.0:${PORT:-8000} -w 2"]
