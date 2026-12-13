# omnichannel-service

Conversations, messages and escalations in its own `omnichannel_db` (ADR-012). Kong routes `/api/v1/(conversations|messages|escalations)` here.

## Routes so far

| Route | Permission | What it does |
| --- | --- | --- |
| `GET /api/v1/conversations` | `conversation.read` | Inbox, newest activity first. Filters: `status` (comma list), `channel`, `customer_id`, `assigned=any\|me\|none`. Executives see unassigned conversations and their own. |
| `GET /api/v1/conversations/{id}` | `conversation.read` | One conversation |
| `GET /api/v1/conversations/{id}/messages` | `conversation.read` | Thread, oldest first |
| `POST /api/v1/conversations/{id}/takeover` | `conversation.takeover` | Locks the conversation to the caller and switches AI off. `escalation.assign` may move the lock. |
| `POST /api/v1/conversations/{id}/release` | lock holder or `escalation.assign` | Clears the lock and switches AI back on |
| `POST /api/v1/messages` | `conversation.reply` | Staff reply. 409 `CONVERSATION_LOCKED` when someone else holds the lock. Takes an unassigned conversation. |

Customer names come from crm-service (`POST /internal/customers/lookup`) and staff names from auth-service (`POST /internal/users/lookup`). If either is down, the inbox still loads without names.

## Website widget and channel router

`/api/v1/widget/*` is public and checked by `X-Widget-Key`. Inbound messages go through `app/channels/router.py`, which picks the channel's adapter, saves a retried message once and reopens a closed conversation. A new channel is a new adapter class added to `ADAPTERS`.

## Next (other tickets)

Escalations (CRM-85). New routes go in `app/api/v1/endpoints/`, protected with `require_permission`, filtered by `member.organization_id`.

## Tests

```bash
docker compose run --rm --build omnichannel-service-test
```
