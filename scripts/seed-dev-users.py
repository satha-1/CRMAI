# Local dev only: creates a demo company with one user per role. Safe to run again.
# Goes through Kong like the frontend, because each service owns its own database (ADR-012).
# Run with the stack up: python3 scripts/seed-dev-users.py
import json
import sys
import urllib.error
import urllib.request

API = "http://localhost:8080/api/v1"
PASSWORD = "password123"  # same as the mock API's demo accounts (frontend/README.md)
COMPANY = "CRMAI Demo"
ADMIN = ("admin@crmai.example", "Demo Admin")
STAFF = [
    ("marketing.manager@crmai.example", "Demo Marketing Manager", "marketing_manager"),
    ("marketing.exec@crmai.example", "Demo Marketing Executive", "marketing_executive"),
    ("sales.manager@crmai.example", "Demo Sales Manager", "sales_manager"),
    ("sales.exec@crmai.example", "Demo Sales Executive", "sales_executive"),
]


def call(method, path, body=None, headers=None):
    request = urllib.request.Request(
        API + path, json.dumps(body).encode() if body else None,
        {"Content-Type": "application/json", **(headers or {})}, method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


status, body = call("POST", "/auth/signup", {"company_name": COMPANY, "full_name": ADMIN[1], "email": ADMIN[0], "password": PASSWORD})
if status == 201:
    print(f"created  {ADMIN[0]} (admin)")
    token, org = body["access_token"], body["organization_id"]
elif status == 409:
    # Never reset a password someone may have changed: log in with the demo one or stop.
    status, body = call("POST", "/auth/login", {"email": ADMIN[0], "password": PASSWORD})
    if status != 200:
        sys.exit(f"{ADMIN[0]} exists but the demo password no longer works: {body}")
    print(f"exists   {ADMIN[0]}")
    token = body["access_token"]
    _, me = call("GET", "/auth/me", headers={"Authorization": f"Bearer {token}"})
    org = next(m["organization"]["id"] for m in me["memberships"] if m["organization"]["name"] == COMPANY)
else:
    sys.exit(f"Signup failed ({status}): {body}")

headers = {"Authorization": f"Bearer {token}", "X-Organization-Id": org}
for email, full_name, role in STAFF:
    status, body = call("POST", "/users", {"email": email, "full_name": full_name, "password": PASSWORD, "role": role}, headers)
    if status == 201:
        print(f"created  {email} ({role})")
    elif status == 409:
        print(f"exists   {email}")
    else:
        sys.exit(f"Adding {email} failed ({status}): {body}")
