#!/bin/sh
# Creates the local files that git ignores: the JWT keys and the database passwords.
# Safe to run again, because it never replaces files that already exist.
set -eu
cd "$(dirname "$0")/.."

mkdir -p secrets
if [ ! -f secrets/jwt_private.pem ]; then
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out secrets/jwt_private.pem
  openssl pkey -in secrets/jwt_private.pem -pubout -out secrets/jwt_public.pem
  echo "Created JWT keys in secrets/"
fi

touch .env
# Adds only the passwords that are missing, so an older .env keeps its values.
for name in POSTGRES_PASSWORD AUTH_DB_PASSWORD BUSINESS_DB_PASSWORD CRM_DB_PASSWORD OMNICHANNEL_DB_PASSWORD NOTIFICATION_DB_PASSWORD; do
  if ! grep -q "^$name=" .env; then
    echo "$name=$(openssl rand -hex 24)" >> .env
    echo "Added $name to .env"
  fi
done
