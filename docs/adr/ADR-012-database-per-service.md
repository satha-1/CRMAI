# ADR-012: One database per service

**Status:** Accepted, 2026-12-03  
**Answers:** open questions 2 and 5 in [ADR-011](ADR-011-microservices-kong-gateway.md)  
**Amends:** [ADR-010](ADR-010-multi-tenancy.md), which assumed one shared database

## Context

ADR-011 moved CRMAI to microservices, but `auth-service` and `business-service` still shared the `crmai` database. Both services mapped the same `users`, `memberships`, `roles` and `permissions` tables, and `auth-service` ran every migration. A change to one service's tables could break the other without anyone noticing, and neither could be deployed or changed on its own.

## Decision

- Each service has its own database and its own database login. No service reads or writes another service's database.
- One PostgreSQL 16 server holds all the databases, so the number of containers does not change. `postgres/init/01-service-databases.sh` creates each database and login, and revokes `CONNECT` from everyone else.
- A column that points at another service's record is a plain `uuid` with no foreign key. The owning service checks it through its API.
- Services talk over internal HTTP routes under `/internal`, which Kong does not expose. A message broker is added only when the Inbox → AI agent flow is built, because that is the first real event. Until then, synchronous calls are enough. *[ADR-013](ADR-013-membership-events-rabbitmq.md) (proposed) brings RabbitMQ in earlier, for membership events.*
- Ownership of the existing data:

  | Data | Owner | Database |
  | --- | --- | --- |
  | Accounts, password hashes, refresh tokens, sign-in audit | `auth-service` | `auth_db` |
  | Companies, channel settings, memberships, roles, permissions | `business-service` | `business_db` |

- `auth-service` asks `business-service` for a person's memberships, role and permissions on login, refresh and `/auth/me` (`GET /internal/users/{id}/access`). The access token carries no role: a person can have a different role in each company, so a service reads the role for the `X-Organization-Id` workspace from `business-service`. Login and `/auth/me` still return the role in the first company the person joined, for the frontend.
- `business-service` asks `auth-service` for names and emails (`POST /internal/users/lookup`) and to create accounts (`POST /internal/accounts`).
- A step that spans two services undoes its first half when the second half fails:
  - Signup creates the account, then asks `business-service` for the company. If that fails, the account is deleted.
  - Adding staff creates the account, then saves the membership. If that fails and the account was new, `business-service` calls `DELETE /internal/accounts/{id}`. An account that already existed is kept.
- The ER diagram for each service's database is in [docs/services](../services/).

## Alternatives

- **Keep one shared database.** Rejected. It is the main coupling microservices are meant to remove.
- **One database with a schema per service.** Rejected. Separate databases with separate logins enforce the boundary in PostgreSQL itself, at no extra cost on one server.
- **A PostgreSQL server per service.** Rejected for now. More containers and backups for a small team, with no benefit at this size.

## Consequences

- Sign-in needs `business-service` to be running. If it is down, login and refresh return `502 UPSTREAM_FAILED`, and nobody can sign in.
- No transaction spans two services. The compensations above cover today's cross-service steps. A failed compensation is logged for someone to fix by hand.
- `business-service` no longer sees account status on each request. A person deactivated in `auth-service` keeps a valid access token until it expires (15 minutes), and their refresh is refused.
- Reports can no longer join across services. `analytics-service` keeps its own daily snapshots instead.
- An existing local volume needs the init script run once: `docker compose exec postgres sh /docker-entrypoint-initdb.d/01-service-databases.sh`. The old `crmai` database is no longer used.
