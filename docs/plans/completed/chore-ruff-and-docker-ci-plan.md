# Plano Técnico — Migração para Ruff e CI Docker no `Makefile`

> [!NOTE]
> **Status:** Concluído na branch `chore/ruff-and-docker-ci`.

---

## 1. Objetivo

Padronizar o lint e a formatação em Python com o **Ruff** (substituindo `flake8`, `black` e `isort`) e simplificar a execução completa da suíte de validação em Docker com um único comando no `Makefile`.

---

## 2. Alterações Implementadas

1. **Migração para Ruff (`pyproject.toml`, `.pre-commit-config.yaml` e remoção do `.flake8`):**
   - Substituídas as dependências de desenvolvimento `flake8`, `black` e `isort` por `ruff` no `pyproject.toml`.
   - Configurado `[tool.ruff]` (`target-version = "py313"`, `line-length = 120`, `extend-exclude = ["*/migrations/*"]`) e `[tool.ruff.lint]` (`select = ["E", "F", "W", "I"]`).
   - Atualizado `.pre-commit-config.yaml` para usar `astral-sh/ruff-pre-commit` (`ruff` e `ruff-format`).
   - Removido o arquivo legado `.flake8`.
2. **Alvos de CI e documentação no `Makefile`:**
   - Atualizados `make lint` (`poetry run ruff check .`) e `make format` (`poetry run ruff check --fix .` e `poetry run ruff format .`).
   - Adicionados `make django-check`, `make openapi-validate`, `make ci-image` (build da imagem `barberflow-ci:latest` com dependências `dev`), `make ci-docker` (sobe PostgreSQL 15 temporário, executa `ruff check`, `makemigrations --check`, `manage.py check`, `spectacular --validate` e `coverage >= 90%`, garantindo limpeza do container ao final) e `make docs-check` (`mkdocs build --strict` via `Dockerfile.mkdocs`).

---

## 3. Verificação

- `poetry lock`
- `make ci-image`
- `make ci-docker`
- `make docs-check`
