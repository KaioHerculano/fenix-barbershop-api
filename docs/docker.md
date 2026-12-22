# Docker e operacao local

## Servicos do Compose

| Servico | Funcao |
| --- | --- |
| `db` | PostgreSQL |
| `redis` | Broker Celery |
| `web` | API Django |
| `celery` | Worker de tasks |
| `docs` | Documentacao MkDocs servida por Nginx |

## Subir tudo

```bash
docker compose up --build
```

## Acessar documentacao

```text
http://localhost:8001
```

## Atualizar documentacao

Edite arquivos em `docs/` e `mkdocs.yml`.

Para testar localmente com MkDocs fora do Docker:

```bash
pip install -r requirements_docs.txt
mkdocs serve
```

## OpenAPI e Redoc

A documentacao interativa da API continua sendo gerada pela propria aplicacao:

```text
http://localhost:8000/api/docs/
http://localhost:8000/api/redoc/
http://localhost:8000/api/schema/
```

## Producao em servidor Ubuntu (`docker-compose.prod.yml`)

Para publicar em ambiente de producao sem `runserver` e sem expor portas de banco/Redis:

1. Copie `.env.prod.example` para `.env.prod` no servidor e preencha segredos reais (`SECRET_KEY`, `POSTGRES_PASSWORD`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` e chaves de integracao).
2. Suba os servicos com Gunicorn + WhiteNoise + PostgreSQL + Redis + Celery:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod exec web python manage.py migrate --noinput
docker compose -f docker-compose.prod.yml --env-file .env.prod exec web python manage.py collectstatic --noinput
```

3. Consulte logs e saude da API:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod logs -f web celery
curl -fsS -H "Host: api.seudominio.com.br" -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/health/
```

4. Backup e restauracao do PostgreSQL:

```bash
./scripts/backup_postgres.sh
./scripts/restore_postgres.sh ./backups/fenix_db_YYYYMMDD_HHMMSS.sql.gz
```

Para o procedimento operacional completo em servidor Ubuntu (como ambientes em AWS, Oracle Cloud ou equivalente) — incluindo pre-requisitos, permissoes de `.env.prod`, proxy reverso/HTTPS, rotacao de logs, atualizacao controlada, reinicio, rollback manual e checklist pos-deploy — consulte o runbook [Deploy manual em servidor de producao](production-deploy.md).
