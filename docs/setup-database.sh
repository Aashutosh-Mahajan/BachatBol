#!/usr/bin/env bash
# Create the API's database role, then store its address in Google Secret Manager.
# Run by the account owner, once, after approval. See docs/deploy.md.
set -euo pipefail
: "${PROJECT_ID:?set PROJECT_ID}"
SECRET=${SECRET:-bachatbol-database-url}
cd "$(dirname "$0")/.."

read -rp "Database host (direct, not -pooler): " PGHOST
read -rp "Database name [bachatbol]: " PGDATABASE
read -rp "Owner role [neondb_owner]: " PGUSER
read -rsp "Owner password (hidden): " PGPASSWORD; echo
PGDATABASE=${PGDATABASE:-bachatbol}
PGUSER=${PGUSER:-neondb_owner}
export PGHOST PGDATABASE PGUSER PGPASSWORD PGSSLMODE=${PGSSLMODE:-require} PGPORT=${PGPORT:-5432}

APP_PASSWORD=$(openssl rand -hex 24)
export APP_PASSWORD
psql -X -q -f api/init.sql

# Check the new role as the API will use it, before storing anything.
export PGUSER=bachatbol_api PGPASSWORD=$APP_PASSWORD
bad=$(psql -XAtc "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user")
[ "$bad" = f ] || { echo "The new role can skip row security. Nothing was stored." >&2; exit 1; }

# printf is a shell builtin, so the address never appears in the process list.
printf 'postgresql://bachatbol_api:%s@%s:%s/%s?sslmode=%s' "$APP_PASSWORD" "$PGHOST" "$PGPORT" "$PGDATABASE" "$PGSSLMODE" |
  gcloud secrets create "$SECRET" --project="$PROJECT_ID" --replication-policy=automatic --data-file=- --quiet
echo "Role bachatbol_api is ready and its address is stored as $SECRET."
