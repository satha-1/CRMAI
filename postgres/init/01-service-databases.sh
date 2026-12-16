#!/bin/sh
# One database and one login per service (ADR-012). Postgres runs this on a new volume.
# Safe to run again on an existing volume:
#   docker compose exec postgres sh /docker-entrypoint-initdb.d/01-service-databases.sh
set -eu

create() {
  # $1 = login, $2 = database, $3 = password
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -v login="$1" -v db="$2" -v pw="$3" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN', :'login') WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'login')
\gexec
ALTER ROLE :"login" WITH LOGIN PASSWORD :'pw';
SELECT format('CREATE DATABASE %I OWNER %I', :'db', :'login') WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'db')
\gexec
-- Only the owning service may connect.
REVOKE CONNECT ON DATABASE :"db" FROM PUBLIC;
SQL
}

create auth_svc auth_db "$AUTH_DB_PASSWORD"
create business_svc business_db "$BUSINESS_DB_PASSWORD"
create crm_svc crm_db "$CRM_DB_PASSWORD"
create omnichannel_svc omnichannel_db "$OMNICHANNEL_DB_PASSWORD"
create notification_svc notification_db "$NOTIFICATION_DB_PASSWORD"
