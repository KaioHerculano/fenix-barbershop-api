PYTHON = python
MANAGE = $(PYTHON) manage.py
TEST_SETTINGS = app.settings_test
MIN_COVERAGE = 90
CI_IMAGE ?= barberflow-ci:latest
DOCS_IMAGE ?= barberflow-docs-builder:latest
CI_PG_CONTAINER ?= bf-pg-verify

.PHONY: help install safety run migrate migrations shell loaddata format lint test test-app test-coverage pre-commit check-migrations django-check openapi-validate ci-check ci-image ci-docker docs-check clean

help:
	@echo "Comandos disponíveis:"
	@echo "  install          - Instala as dependências via poetry"
	@echo "  run              - Inicia o servidor"
	@echo "  migrate          - Aplica as migrações"
	@echo "  migrations       - Cria migrações (uso: make migrations APP=nome)"
	@echo "  shell            - Abre o shell do Django"
	@echo "  format           - Roda ruff check --fix e ruff format"
	@echo "  lint             - Roda ruff check"
	@echo "  test             - Roda todos os testes"
	@echo "  test-coverage    - Relatório de cobertura"
	@echo "  ci-image         - Gera imagem Docker para rodar o CI localmente"
	@echo "  ci-docker        - Roda lint, migrações, check, OpenAPI e testes no Docker"
	@echo "  docs-check       - Valida mkdocs build --strict no Docker"
	@echo "  clean            - Limpa cache e arquivos .pyc"

install:
	poetry install

safety:
	safety check -r requirements.txt --full-report

run:
	$(MANAGE) runserver

migrate:
	$(MANAGE) migrate

migrations:
	$(MANAGE) makemigrations $(APP)

shell:
	$(MANAGE) shell_plus

loaddata:
	$(MANAGE) loaddata $(FIXTURE)

format:
	poetry run ruff check --fix .
	poetry run ruff format .

lint:
	poetry run ruff check .

test:
	$(MANAGE) test --settings=$(TEST_SETTINGS) -v 2

test-app:
	$(MANAGE) test $(APP) --settings=$(TEST_SETTINGS) -v 2

test-coverage:
	poetry run coverage erase
	poetry run coverage run manage.py test --settings=$(TEST_SETTINGS) -v 2
	poetry run coverage report -m --fail-under=$(MIN_COVERAGE)
	poetry run coverage html

pre-commit:
	pre-commit run --all-files

check-migrations:
	$(MANAGE) makemigrations --check --no-input

django-check:
	$(MANAGE) check --settings=$(TEST_SETTINGS)

openapi-validate:
	$(MANAGE) spectacular --file /tmp/openapi.yml --validate

ci-check: lint check-migrations django-check openapi-validate test-coverage

ci-image:
	docker build --build-arg INSTALL_DEV=true -t $(CI_IMAGE) .

ci-docker:
	docker rm -f $(CI_PG_CONTAINER) 2>/dev/null || true
	docker run -d --name $(CI_PG_CONTAINER) -e POSTGRES_DB=barberflow -e POSTGRES_USER=barberflow -e POSTGRES_PASSWORD=barberflow postgres:15 >/dev/null
	sleep 3
	docker run --rm --link $(CI_PG_CONTAINER):postgres -v "$$(pwd):/app" -w /app \
		-e POSTGRES_HOST=postgres \
		-e POSTGRES_PORT=5432 \
		-e POSTGRES_DB=barberflow \
		-e POSTGRES_USER=barberflow \
		-e POSTGRES_PASSWORD=barberflow \
		-e CSRF_TRUSTED_ORIGINS=https://localhost \
		$(CI_IMAGE) sh -c "ruff check . && python manage.py makemigrations --check --no-input && python manage.py check --settings=$(TEST_SETTINGS) && python manage.py spectacular --file /tmp/openapi.yml --validate && coverage erase && coverage run manage.py test --settings=$(TEST_SETTINGS) -v 2 && coverage report -m --fail-under=$(MIN_COVERAGE)"; \
	rc=$$?; docker rm -f $(CI_PG_CONTAINER) >/dev/null 2>&1 || true; exit $$rc

docs-check:
	docker build --target builder -f Dockerfile.mkdocs -t $(DOCS_IMAGE) .
	docker run --rm $(DOCS_IMAGE) mkdocs build --strict

clean:
	find . -type f -name "*.pyc" -delete
	find . -type d -name "__pycache__" -delete
