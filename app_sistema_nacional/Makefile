.PHONY: up up-all down install migrate seed run test lint shell check

up:
	docker compose up -d db

up-all:
	docker compose up -d --build

down:
	docker compose down

install:
	uv sync

migrate:
	uv run python manage.py makemigrations
	uv run python manage.py migrate

seed:
	uv run python manage.py seed_nacional

run:
	uv run python manage.py runserver 8001

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .

shell:
	uv run python manage.py shell

check:
	uv run python manage.py check
