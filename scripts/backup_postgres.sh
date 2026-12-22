#!/usr/bin/env bash
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env.prod}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"

if [ -f "$ENV_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

POSTGRES_DB="${POSTGRES_DB:-postgres}"
POSTGRES_USER="${POSTGRES_USER:-postgres}"

mkdir -p "$BACKUP_DIR"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="${BACKUP_DIR}/fenix_db_${TIMESTAMP}.sql.gz"

echo "Gerando backup do banco '${POSTGRES_DB}' em '${BACKUP_FILE}'..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  pg_dump -U "$POSTGRES_USER" --clean --if-exists "$POSTGRES_DB" | gzip > "$BACKUP_FILE"

echo "Removendo backups com mais de ${RETENTION_DAYS} dias em '${BACKUP_DIR}'..."
find "$BACKUP_DIR" -type f -name "fenix_db_*.sql.gz" -mtime "+${RETENTION_DAYS}" -delete

echo "Backup concluido: ${BACKUP_FILE}"
