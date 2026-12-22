#!/usr/bin/env bash
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env.prod}"

if [ "$#" -lt 1 ]; then
  echo "Uso: $0 <caminho_backup.sql.gz> [--yes]"
  exit 1
fi

BACKUP_FILE="$1"
AUTO_CONFIRM="${2:-}"

if [ ! -f "$BACKUP_FILE" ]; then
  echo "Arquivo de backup nao encontrado: ${BACKUP_FILE}"
  exit 1
fi

if [ -f "$ENV_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

POSTGRES_DB="${POSTGRES_DB:-postgres}"
POSTGRES_USER="${POSTGRES_USER:-postgres}"

if [ "$AUTO_CONFIRM" != "--yes" ]; then
  read -r -p "Isso ira sobrescrever o banco '${POSTGRES_DB}'. Continuar? [y/N] " REPLY
  case "$REPLY" in
    [yY][eE][sS]|[yY]) ;;
    *)
      echo "Restauracao cancelada."
      exit 0
      ;;
  esac
fi

echo "Restaurando '${BACKUP_FILE}' no banco '${POSTGRES_DB}'..."
gunzip -c "$BACKUP_FILE" | docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"

echo "Restauracao concluida."
