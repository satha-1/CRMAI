# crm-service

Customers, contacts, leads, follow-ups, tasks, the customer timeline, calls and site visits, in its own `crm_db` (ADR-012). Kong routes `/api/v1/(customers|leads|followups|tasks|calls|visits)` here.

## Adding an endpoint

1. Put the route in `app/api/v1/endpoints/`, include it in `app/api/v1/router.py`.
2. Protect it with `member = Depends(require_permission("<code>"))`. `member.organization_id` is the workspace from `X-Organization-Id`; filter every query by it, and return 404 for another company's record.
3. When the change belongs on the customer's timeline, call `journey_service.append(db, ...)` before `db.commit()`, so both save together.
4. The models for every table are in `app/models/__init__.py`. A schema change is a new Alembic migration in `app/db/migrations/versions/`.

## Tests

```bash
docker compose run --rm --build crm-service-test
```

`tests/conftest.py` stands in for business-service: `member(org_id, role)` returns headers for a person with that role.
