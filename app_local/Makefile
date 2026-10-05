.PHONY: up down install migrate seed seed-reset run test lint shell check

up:
	docker compose up -d db

down:
	docker compose down

install:
	uv sync

migrate:
	uv run python manage.py makemigrations
	uv run python manage.py migrate

seed:
	uv run python manage.py load_georef
	uv run python manage.py seed_demo

seed-reset:
	uv run python manage.py load_georef
	uv run python manage.py seed_demo --reset

run:
	uv run python manage.py runserver

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .

shell:
	uv run python manage.py shell

check:
	uv run python manage.py check
