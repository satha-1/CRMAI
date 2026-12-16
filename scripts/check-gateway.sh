#!/bin/sh
# CRM-38: with the stack up, checks that Kong exposes no /internal route of any service.
# Run: sh scripts/check-gateway.sh   (Kong on localhost:8080, or pass another base URL)
set -u
BASE="${1:-http://localhost:8080}"
ID=00000000-0000-0000-0000-000000000000
failed=0
for request in \
  "GET /internal/users/$ID/access" \
  "GET /internal/organizations/$ID/members/$ID" \
  "GET /internal/organizations/$ID/staff" \
  "POST /internal/workspaces" \
  "POST /internal/accounts" \
  "POST /internal/customers/visitor" \
  "POST /internal/notifications" \
  "POST /internal/events/notification" \
  "GET /api/v1/internal/users/$ID/access"; do
  method=${request%% *}
  path=${request#* }
  code=$(curl -s -o /dev/null -w '%{http_code}' -X "$method" -H 'Content-Type: application/json' -d '{}' "$BASE$path")
  if [ "$code" = 404 ]; then echo "ok    $method $path -> 404"; else echo "FAIL  $method $path -> $code"; failed=1; fi
done
exit $failed
