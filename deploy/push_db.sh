#!/usr/bin/env bash
# Copy the local recordings (the `leo` database in docker compose) to the
# hosted database, replacing what is there. Run it after every re-record.
#
#   NEON_URL='postgresql://...neon.tech/neondb?sslmode=require' deploy/push_db.sh
#
# Uses the postgres:16 image's pg_dump/pg_restore, so nothing needs installing.
set -euo pipefail
: "${NEON_URL:?set NEON_URL to the Neon connection string}"
cd "$(dirname "$0")/.."
U=$(docker compose exec -T postgres printenv POSTGRES_USER)
echo "Dumping the local leo database..."
docker compose exec -T postgres pg_dump -U "$U" -d leo -Fc --no-owner --no-acl > /tmp/leo.dump
echo "Restoring into the hosted database ($(du -h /tmp/leo.dump | cut -f1))..."
docker run --rm -i postgres:16 pg_restore --clean --if-exists --no-owner --no-acl -d "$NEON_URL" < /tmp/leo.dump
rm -f /tmp/leo.dump
echo "Done. The deployed API reads the new recordings straight away."
