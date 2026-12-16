# notification-service

In-app notifications in its own `notification_db` (ADR-012). Kong routes `/api/v1/notifications` here.

| Route | Who | What it does |
| --- | --- | --- |
| `GET /api/v1/notifications?unread=` | `notification.read` | The caller's own, newest first |
| `POST /api/v1/notifications/{id}/read` | the owner | Marks one read |
| `POST /internal/notifications` | other services only | Creates one. Kong has no route to it |

Sent today: `task_assigned` (crm-service) and `conversation_assigned` when a supervisor moves a lock (omnichannel-service).
The follow-up and SLA scanner and its `reminders` table come with CRM-52.

## Tests

```bash
docker compose run --rm --build notification-service-test
```
