# Deploy manual em servidor de producao

Este runbook descreve o procedimento operacional completo para publicar, operar, atualizar, fazer backup e executar rollback manual da **Fenix BarberShop API** em um servidor Ubuntu de producao (como instancias em AWS, Oracle Cloud ou ambiente equivalente) usando Docker Compose e Gunicorn.

!!! note "Escopo atual de entrega"
    O deploy desta fase e **100% manual e controlado no servidor**. Pipelines de CD automatizado, push automatico de imagem para registry e rollback automatizado nao fazem parte do escopo atual.

---

## 1. Pre-requisitos

### No servidor Ubuntu

- Sistema Linux (ex.: Debian/Ubuntu Server) com acesso SSH autenticado por chave.
- **Docker Engine** e **Docker Compose Plugin** (`docker compose version`) instalados e ativos.
- **Git** instalado para clone e checkout controlado de commits/tags da branch `main`.
- **Proxy reverso ou tunel HTTPS na borda** (ex.: Nginx, Caddy ou Cloudflare Tunnel) terminando TLS e encaminhando trafego para `127.0.0.1:8000` (ou porta configurada em `WEB_PORT`).
- Firewall do host bloqueando acesso externo direto a portas internas; apenas `80/443` no proxy reverso (se aplicavel) e SSH administrativo devem ficar acessiveis conforme sua topologia.
- Espaco em disco suficiente para imagens Docker, volumes persistentes (`postgres_data`, `redis_data`, `static_volume`, `media_volume`), logs rotacionados e arquivos de backup em `./backups` (ou diretorio externo).

### Dominio e integracoes externas (quando habilitadas)

- Dominio/subdominio apontado para o proxy reverso ou tunel (ex.: `api.seudominio.com.br`).
- Conta/chave da **Resend** (`RESEND_API_KEY` e `RESEND_FROM_EMAIL`), caso deseje envio real de e-mails transacionais.
- Credenciais de producao do **Mercado Pago** (`MERCADO_PAGO_ACCESS_TOKEN`, `MERCADO_PAGO_WEBHOOK_SECRET` e `PAYMENT_WEBHOOK_BASE_URL` com `https://`), caso `PAYMENT_GATEWAY=mercado_pago`.

---

## 2. Variaveis de ambiente e secrets (`.env.prod`)

No servidor de producao, o arquivo `.env.prod` guarda todas as configuracoes e segredos de producao e **nunca deve ser versionado no Git**.

### Preparacao inicial

1. Clone o repositorio no diretorio operacional do servidor e posicione na `main` (ou tag de release desejada):

```bash
git clone <URL_DO_REPOSITORIO> /opt/fenix-barbershop-api
cd /opt/fenix-barbershop-api
git checkout main
```

2. Crie `.env.prod` a partir de `.env.prod.example` e restrinja as permissoes de leitura apenas ao usuario operador:

```bash
cp .env.prod.example .env.prod
chmod 600 .env.prod
```

3. Gere uma `SECRET_KEY` aleatoria forte (minimo de 50 caracteres e alta entropia, sem prefixo `django-insecure-`):

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```

### Regras criticas validadas no boot (`DEBUG=False`)

Quando `DEBUG=False`, `app/settings.py` executa validacao *fail-fast* (`ImproperlyConfigured`) antes de aceitar trafego. Garanta no `.env.prod`:

- `DEBUG=False`
- `SECRET_KEY` com pelo menos 50 caracteres e pelo menos 5 caracteres unicos (nunca usar valores de exemplo).
- `ALLOWED_HOSTS` explicito e sem wildcard `*` (ex.: `api.seudominio.com.br,localhost,127.0.0.1`).
  - **Importante:** o primeiro host listado em `ALLOWED_HOSTS` e usado pelo healthcheck interno do container `web` no cabecalho `Host`.
- `CSRF_TRUSTED_ORIGINS` contendo apenas origens com `https://` (ex.: `https://api.seudominio.com.br`).
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST=db` e `POSTGRES_PORT=5432` preenchidos explicitamente.
- `REDIS_URL=redis://redis:6379/0` preenchido explicitamente.
- Se `PAYMENT_GATEWAY=mercado_pago`: `MERCADO_PAGO_ACCESS_TOKEN`, `MERCADO_PAGO_WEBHOOK_SECRET` e `PAYMENT_WEBHOOK_BASE_URL` (`https://...`) sao obrigatorios.
- Proxy reverso / TLS:
  - `WEB_BIND_HOST=127.0.0.1` e `WEB_PORT=8000` mantem o Gunicorn acessivel apenas localmente no host para o proxy reverso.
  - `USE_X_FORWARDED_HOST=True` e `USE_SECURE_PROXY_SSL_HEADER=True` instruem o Django a confiar em `X-Forwarded-Host` e `X-Forwarded-Proto: https` enviados pelo proxy reverso.

Consulte a tabela completa de variaveis em [Configuracao](configuration.md).

---

## 3. Arquitetura do Docker Compose de producao

O arquivo `docker-compose.prod.yml` isola a operacao de producao em relacao ao ambiente de desenvolvimento (`docker-compose.yml`):

| Servico | Imagem / Build | Papel em producao | Persistencia e rede |
| --- | --- | --- | --- |
| `db` | `postgres:15-alpine` | Banco relacional principal com healthcheck `pg_isready` | Volume `postgres_data`, rede `internal` (sem `ports` no host) |
| `redis` | `redis:7-alpine` | Broker e backend de resultado do Celery (`--appendonly yes`) com healthcheck `redis-cli ping` | Volume `redis_data`, rede `internal` (sem `ports` no host) |
| `web` | Build local (`INSTALL_DEV=false`) | API Django executada via **Gunicorn** com usuario nao-root (`appuser`) e arquivos estaticos servidos por **WhiteNoise** | Volumes `static_volume` (`/app/staticfiles`) e `media_volume` (`/app/media`), bind padrao `127.0.0.1:8000:8000` |
| `celery` | Build local (`INSTALL_DEV=false`) | Worker Celery (`celery -A app worker`) para envio assincrono de e-mails transacionais | Rede `internal`, depende de `db` e `redis` saudaveis |

### Diferencas essenciais para producao

- **Sem `runserver` e sem bind mount de codigo:** o codigo faz parte da imagem construida com `INSTALL_DEV=false` (somente dependencias `main` do Poetry).
- **Usuario nao-root:** o `Dockerfile` cria e utiliza `appuser`.
- **Gunicorn (`gunicorn.conf.py`):** configuravel por `GUNICORN_BIND` (`0.0.0.0:8000`), `GUNICORN_WORKERS` (`3`), `GUNICORN_THREADS` (`2`), `GUNICORN_TIMEOUT` (`60`), `GUNICORN_GRACEFUL_TIMEOUT` (`30`) e `GUNICORN_LOG_LEVEL` (`info`), usando `/dev/shm` quando disponivel e escrevendo logs em `stdout`/`stderr`.
- **Resiliencia e disco:** todos os servicos usam `restart: unless-stopped` e rotacao `json-file` (`max-size: "10m"`, `max-file: "5"`).

### Cabecalhos esperados do proxy reverso

Configure seu proxy reverso (Nginx, Caddy ou Cloudflare Tunnel) para encaminhar para `http://127.0.0.1:8000` preservando:

- `Host`: dominio publico configurado em `ALLOWED_HOSTS`
- `X-Forwarded-For`: IP do cliente
- `X-Forwarded-Host`: dominio publico
- `X-Forwarded-Proto`: `https`

---

## 4. Primeiro deploy passo a passo

Execute todos os comandos a partir da raiz do repositorio no servidor (`/opt/fenix-barbershop-api`):

### 4.1. Validar configuracao do Compose

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod config >/dev/null
```

### 4.2. Construir imagens e subir banco e Redis primeiro

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod build --pull
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d db redis
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
```

Aguarde `db` e `redis` atingirem status `healthy`.

### 4.3. Aplicar migracoes e coletar arquivos estaticos (`collectstatic`)

Execute `migrate` e `collectstatic` em containers descartaveis (`run --rm`) antes de abrir trafego externo, garantindo que o schema do PostgreSQL e o volume `static_volume` (usado pelo WhiteNoise e Django Admin) estejam prontos:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm web python manage.py check --deploy
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm web python manage.py migrate --noinput
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm web python manage.py collectstatic --noinput
```

### 4.4. Subir `web` (Gunicorn) e `celery`

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d web celery
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
```

### 4.5. Criar superusuario administrativo (opcional, apenas na primeira instalacao)

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec web python manage.py createsuperuser
```

---

## 5. Healthcheck e observabilidade de logs

### Verificacao de saude (`GET /api/v1/health/`)

O endpoint `/api/v1/health/` valida a aplicacao (`app`), conexao com PostgreSQL (`SELECT 1`) e conectividade com Redis (`PING`).

- Retorna `HTTP 200` quando todos os componentes estao saudaveis:

```json
{
  "status": "ok",
  "checks": {
    "app": {"status": "ok"},
    "database": {"status": "ok"},
    "redis": {"status": "ok"}
  }
}
```

- Retorna `HTTP 503` com `"status": "unhealthy"` caso PostgreSQL ou Redis falhem.

Para testar diretamente no servidor (simulando os cabecalhos enviados pelo proxy HTTPS para evitar redirect `301` do `SECURE_SSL_REDIRECT`):

```bash
curl -fsS \
  -H "Host: api.seudominio.com.br" \
  -H "X-Forwarded-Proto: https" \
  http://127.0.0.1:8000/api/v1/health/
```

Quando o proxy reverso ja estiver ativo na borda:

```bash
curl -fsS https://api.seudominio.com.br/api/v1/health/
```

### Consulta de logs operacionais

Todos os logs da aplicacao incluem `request_id` (`X-Request-ID`) e passam pelo filtro `SensitiveDataFilter` para redigir segredos/tokens conhecidos.

```bash
# Visao geral de status e healthchecks dos containers
docker compose -f docker-compose.prod.yml --env-file .env.prod ps

# Acompanhar logs em tempo real da API (Gunicorn/Django) e worker Celery
docker compose -f docker-compose.prod.yml --env-file .env.prod logs -f --tail=100 web celery

# Inspecionar logs de PostgreSQL e Redis
docker compose -f docker-compose.prod.yml --env-file .env.prod logs --tail=100 db redis

# Filtrar um request especifico pelo X-Request-ID retornado ao cliente
docker compose -f docker-compose.prod.yml --env-file .env.prod logs web celery | grep "request_id=<ID_DA_REQUISICAO>"
```

---

## 6. Backup e restauracao do PostgreSQL

O repositorio fornece dois scripts em `scripts/` que operam sobre `docker-compose.prod.yml` e `.env.prod`.

### Executar backup (`scripts/backup_postgres.sh`)

Gera um dump compactado (`.sql.gz`) com `pg_dump --clean --if-exists` fora do container (padrao em `./backups/fenix_db_YYYYMMDD_HHMMSS.sql.gz`) e remove arquivos locais com mais de `RETENTION_DAYS` (padrao `7` dias):

```bash
./scripts/backup_postgres.sh
```

Voce pode sobrescrever variaveis opcionais na chamada (por exemplo, para gravar em um disco externo montado no servidor):

```bash
BACKUP_DIR=/mnt/storage-externo/fenix-backups RETENTION_DAYS=30 ./scripts/backup_postgres.sh
```

!!! tip "Agendamento no servidor de producao"
    Agende `./scripts/backup_postgres.sh` via `cron` ou `systemd timer` diario no host e mantenha copia periodica em midia ou armazenamento externo ao servidor.

### Restaurar backup (`scripts/restore_postgres.sh`)

!!! warning "Operacao destrutiva"
    O dump gerado contem `--clean --if-exists` e **sobrescreve** os objetos atuais do banco configurado em `POSTGRES_DB`. Pause `web` e `celery` antes de restaurar em producao para evitar escritas concorrentes ou conexoes abertas bloqueando drops.

1. Pare temporariamente `web` e `celery` mantendo `db` em execucao:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod stop web celery
```

2. Execute a restauracao informando o arquivo `.sql.gz` desejado (o script pede confirmacao interativa, a menos que `--yes` seja informado):

```bash
./scripts/restore_postgres.sh ./backups/fenix_db_YYYYMMDD_HHMMSS.sql.gz
```

3. Suba novamente `web` e `celery` e valide o healthcheck:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod start web celery
curl -fsS -H "Host: api.seudominio.com.br" -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/api/v1/health/
```

---

## 7. Atualizacao de versao (deploy manual recorrente)

Sempre atualize o servidor a partir de codigo revisado e aprovado no CI da `main` (preferencialmente usando tags ou hash de commit conhecido).

1. **Registre o commit atual** (para referencia rapida em caso de rollback) e **gere um backup do PostgreSQL antes de qualquer mudanca**:

```bash
cd /opt/fenix-barbershop-api
PREVIOUS_COMMIT="$(git rev-parse HEAD)"
echo "Commit anterior: ${PREVIOUS_COMMIT}"
./scripts/backup_postgres.sh
```

2. **Atualize o codigo** para o commit ou tag alvo da `main`:

```bash
git fetch origin --tags
git checkout main
git pull --ff-only origin main
```

3. **Revise se houve novas variaveis** em `.env.prod.example` e atualize `.env.prod` se necessario:

```bash
git diff "${PREVIOUS_COMMIT}" HEAD -- .env.prod.example
```

4. **Reconstrua a imagem de producao**:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod build web celery
```

5. **Verifique e aplique migracoes e estaticos**:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm web python manage.py showmigrations
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm web python manage.py migrate --noinput
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm web python manage.py collectstatic --noinput
```

6. **Recrie `web` e `celery` com a nova imagem** (preservando `db` e `redis`):

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --no-deps web celery
```

7. **Execute o checklist pos-deploy** (secao 10).

---

## 8. Reinicio operacional de servicos

Quando for necessario apenas reiniciar processos (ex.: apos alteracao em `.env.prod` ou recuperacao operacional):

- **Apos alterar `.env.prod`** (use `up -d` para recriar containers com o novo ambiente, pois `restart` nao recarrega `env_file`):

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d
```

- **Reiniciar apenas aplicacao e worker na ordem recomendada** (`web` e depois `celery`):

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod restart web
docker compose -f docker-compose.prod.yml --env-file .env.prod restart celery
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
```

- **Parar toda a stack com seguranca** (preservando volumes de dados):

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod stop
```

*(Nunca utilize `docker compose down -v` em producao, pois a flag `-v` apaga os volumes persistentes do PostgreSQL e do Redis.)*

---

## 9. Rollback manual

Se uma atualizacao apresentar falha critica no healthcheck, erro de inicializacao ou regressao funcional, execute o rollback manual para o commit/tag anterior (`PREVIOUS_COMMIT`) registrado antes do deploy.

### Caso A — Sem migracoes incompativeis de banco

Quando a release nao introduziu migracoes destrutivas ou o schema atual permanece compativel com a versao anterior:

1. Volte o codigo para o commit ou tag estavel anterior:

```bash
cd /opt/fenix-barbershop-api
git checkout <COMMIT_OU_TAG_ANTERIOR>
```

2. Reconstrua as imagens da versao anterior, atualize os estaticos e suba `web` e `celery`:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod build web celery
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm web python manage.py collectstatic --noinput
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --no-deps web celery
```

3. Confirme status `healthy` e logs limpos:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
docker compose -f docker-compose.prod.yml --env-file .env.prod logs --tail=100 web celery
```

### Caso B — Com migracoes incompativeis (reversao de schema ou restauracao de backup)

1. **Opcao 1 — Migracao reversivel:** antes de fazer checkout para o commit anterior (enquanto os arquivos da migracao nova ainda existem no codigo atual), reverta a migracao do app afetado para a ultima migracao da versao anterior e somente depois volte o codigo. Se ja houve dados gravados apos o deploy, gere um novo backup antes de reverter.
2. **Opcao 2 — Restauracao completa do backup pre-deploy:** se a migracao nao for reversivel com seguranca e for aceitavel retornar ao estado exato anterior ao deploy:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod stop web celery
./scripts/restore_postgres.sh ./backups/fenix_db_<TIMESTAMP_PRE_DEPLOY>.sql.gz
git checkout <COMMIT_OU_TAG_ANTERIOR>
docker compose -f docker-compose.prod.yml --env-file .env.prod build web celery
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm web python manage.py collectstatic --noinput
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --no-deps web celery
```

---

## 10. Checklist pos-deploy

Execute este checklist ao final do primeiro deploy, de cada atualizacao ou de qualquer rollback:

- [ ] `.env.prod` presente apenas no servidor, com permissao `600`, `DEBUG=False` e sem credenciais de exemplo.
- [ ] `docker compose -f docker-compose.prod.yml --env-file .env.prod ps` mostra `db`, `redis` e `web` como `healthy` e `celery` como `Up`.
- [ ] Nenhuma porta de `db` (`5432`) ou `redis` (`6379`) esta publicada no host (`PORTS` vazio para ambos) e `web` faz bind apenas em `127.0.0.1`.
- [ ] `GET /api/v1/health/` retorna `HTTP 200` com `app`, `database` e `redis` em `"ok"` (tanto localmente via `127.0.0.1` quanto via HTTPS publico no proxy reverso).
- [ ] Respostas HTTP retornam o cabecalho `X-Request-ID` e cabecalhos de seguranca (`Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`).
- [ ] Arquivos estaticos do Django Admin (`/admin/login/`) carregam normalmente via WhiteNoise sem erro `404`/`500`.
- [ ] `docker compose -f docker-compose.prod.yml --env-file .env.prod logs --tail=50 celery` confirma worker conectado ao Redis (`ready`) sem tracebacks.
- [ ] `docker compose -f docker-compose.prod.yml --env-file .env.prod logs --tail=50 web` nao apresenta `ImproperlyConfigured`, `DisallowedHost` ou erros `500`.
- [ ] Um backup recente existe em `./backups/` (ou storage externo configurado) com tamanho maior que zero (`ls -lh backups/`).
