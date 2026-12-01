#!/bin/sh
set -eu

if [ -z "${DATABASE_URL:-}" ]; then
    if [ -z "${POSTGRES_PASSWORD:-}" ]; then
        echo "ERROR: DATABASE_URL is not set and POSTGRES_PASSWORD is missing." >&2
        echo "Set DATABASE_URL (postgresql+psycopg://...) or POSTGRES_* variables in the .env file next to docker-compose.yml." >&2
        exit 1
    fi
    export DATABASE_URL="postgresql+psycopg://${POSTGRES_USER:-imgqa_user}:${POSTGRES_PASSWORD}@${POSTGRES_HOST:-db}:${POSTGRES_PORT:-5432}/${POSTGRES_DB:-imgqa}"
fi

exec "$@"
