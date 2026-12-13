# ADR-013: Membership events over RabbitMQ

**Status:** Proposed, 2026-12-12 (for team review)  
**Amends:** [ADR-012](ADR-012-database-per-service.md), which deferred a message broker until the Inbox → AI agent flow  
**Answers more fully:** open question 5 in [ADR-011](ADR-011-microservices-kong-gateway.md) (how other services check permissions)

## Context

Since ADR-012, roles and permissions live only in `business_db`. Every request to crm-service and omnichannel-service therefore calls `GET /internal/organizations/{org}/members/{user}` on business-service before it does anything (`app/api/deps.py`, `app/services/business_client.py`).

The call is fast (2–5 ms measured through the stack), so speed is not the problem. Dependency is:

- If business-service is down or slow, every CRM and inbox request fails with `502 UPSTREAM_FAILED`, not just staff management.
- Each new service (notification, ai, analytics) would add the same call, so business-service becomes a runtime dependency of the whole product.
- Load on business-service grows with every request any service handles.

## Decision

Each service keeps its own copy of the memberships it needs. business-service announces every change as an event over RabbitMQ, and services check permissions against their local copy, with no call on the request path.

### Events

- One durable **topic exchange**, `business.events`, in a RabbitMQ virtual host `crmai`.
- Routing key `membership.upserted` for every change to a membership: created, role changed, manager changed, deactivated, reactivated. Memberships are deactivated, never deleted, so there is no delete event.
- Payload (JSON, UTF-8):

  ```json
  {
    "event_id": "uuid",
    "occurred_at": "2026-12-12T09:30:00Z",
    "organization_id": "uuid",
    "user_id": "uuid",
    "role": "marketing_manager",
    "permissions": ["customer.read", "lead.write"],
    "is_active": true,
    "version": 7
  }
  ```

- The event carries the full current state, not the change, so a consumer never needs an earlier event to apply a later one.
- A change to a role's permission list (a migration in business-service) writes one `membership.upserted` per affected membership, in the same transaction.

### Publishing: transactional outbox

- `business_db` gets an `outbox_events` table: `id`, `routing_key`, `payload jsonb`, `created_at`, `published_at`.
- Every membership change writes its outbox row **in the same transaction** as the change. A change is never saved without its event, and an event is never sent for a change that rolled back.
- A publisher process (the business-service image with a different command, `business-outbox` in Compose) reads unpublished rows in `created_at` order every second, publishes with RabbitMQ publisher confirms, then sets `published_at`.
- If RabbitMQ is down, rows wait in the outbox and go out when it returns. Nothing is lost.
- `memberships` gets a `version` integer, raised by one on every change, and copied into the event.

### Consuming: local copies

- crm-service and omnichannel-service each get a `member_access` table in their own database: `organization_id`, `user_id`, `role`, `permissions text[]`, `is_active`, `version`, `updated_at`. Primary key `(organization_id, user_id)`.
- Each runs a consumer process (its own image, `crm-consumer` and `omnichannel-consumer` in Compose) on its own durable **quorum queue** (`crm-service.memberships`, `omnichannel-service.memberships`) bound to `membership.*`.
- **Idempotent and order-safe:** the consumer upserts a row only when the event's `version` is higher than the stored one. A duplicate or late event changes nothing.
- The consumer acknowledges a message only after its database commit. A crash before commit means RabbitMQ redelivers it.
- A message that fails 5 times (`x-delivery-limit`) goes to a dead-letter queue, `business.events.dlq`, for a person to inspect, instead of looping.
- `require_permission` reads `member_access`. No row, or an inactive one, means `403 FORBIDDEN`, as today.

### Starting from empty and repairing

- business-service gets `GET /internal/memberships?after=<cursor>`, a paged list of every membership in the event payload shape.
- A consumer whose `member_access` table is empty loads everything from that route first, then follows the queue. Because both carry `version`, the two cannot overwrite each other with older data.
- The same load runs on demand (`python -m app.consumers.memberships --resync`) to repair a copy.

### Security

- Separate RabbitMQ users: business-service may only publish to `business.events`; each consumer may only read its own queue. Passwords are created by `scripts/setup-dev.sh` like the database passwords.
- RabbitMQ publishes no port to clients. Its management UI is bound to `127.0.0.1` in development only.
- Events carry ids, roles and permission codes, never names, emails or passwords.

### Scope

- In: membership events for crm-service and omnichannel-service, which replace their per-request call.
- Not in: auth-service still asks business-service for access on login, refresh and `/auth/me`. That is once per 15 minutes per user, not per request, and it is where a removed person is refused a new token.
- Later services (notification, ai, analytics) use the same exchange and pattern. The Inbox → AI events that ADR-012 deferred, and notification events, use this broker when they are built (CRM-132).

## Alternatives

- **Keep the synchronous call.** Simplest and always current, but business-service stays a single point of failure for the whole product. Kept until this ADR's rollout is finished.
- **Short in-memory cache in each service (30–60 s).** Small change, but business-service is still needed every minute and after every restart. A good stopgap, not a fix.
- **Workspace-scoped token with permissions in its claims.** No calls at all and no broker, but a role change or removal waits for the token to expire (up to 15 minutes), and switching company needs a new token. Rejected because the team wants changes to apply in seconds and a broker the inbox and notifications can reuse.
- **Redis as a shared permission cache.** Still needs a way to fill and invalidate it, which is the same event problem, plus one more store.
- **Authorization in Kong.** Kong would still call business-service, and it does not know which permission each route needs.

## Consequences

- **Eventual consistency.** After a change, services agree within about a second. A newly added staff member may get 403 for that second; a removed one keeps access for that second.
- **If RabbitMQ is down,** requests keep working on the local copies, but changes stop arriving until it returns. Removals are delayed for that long. Mitigation: a health check that warns when the oldest unpublished outbox row is more than 60 seconds old, and auth-service still refuses the removed person's next refresh.
- **More to run and watch:** RabbitMQ, an outbox publisher, a consumer per service, queue depth and the dead-letter queue. Local development needs all of them in Compose.
- **Debugging crosses systems.** "Why does crm-service still think this person is a manager?" means checking `outbox_events`, the queue and `member_access`, in that order.
- **Tests:** a contract test that business-service's event and each consumer agree on the payload; consumer tests for duplicates, out-of-order versions and resync; an end-to-end test that a role change in business-service reaches crm-service.

## Rollout

1. Agree this ADR as a team.
2. RabbitMQ in Compose, with users and passwords from `setup-dev.sh`.
3. business-service: `version` column, `outbox_events`, writes in the same transaction, `business-outbox` publisher, `/internal/memberships` route.
4. crm-service: `member_access` table, consumer, resync. `require_permission` reads the local table, with the HTTP call kept behind a setting for one sprint as a fallback.
5. omnichannel-service: the same.
6. Remove the per-request HTTP call and the fallback setting once both copies are proven.

## Questions for the team

1. Is "about one second" acceptable for a removal to apply, and is "as long as RabbitMQ is down" acceptable in the worst case?
2. Python client: `pika` (synchronous, simple, fits the current synchronous FastAPI code) or `aio-pika` (async)? The proposal is `pika`.
3. Should a removal also revoke the person's refresh tokens in auth-service straight away, instead of at their next refresh?
