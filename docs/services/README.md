# Services

One folder per service. Each holds that service's database design. The decision is [ADR-012](../adr/ADR-012-database-per-service.md), and the architecture is in the [C4 diagrams](../architecture/C4-DIAGRAMS.md).

All the databases run on one PostgreSQL 16 server, each with its own login. `postgres/init/01-service-databases.sh` creates the ones that exist so far.

| Service | Database | Status |
| --- | --- | --- |
| [auth-service](auth-service/ER-DIAGRAM.md) | `auth_db` | Built |
| [business-service](business-service/ER-DIAGRAM.md) | `business_db` | Built |
| [crm-service](crm-service/ER-DIAGRAM.md) | `crm_db` | Tables built |
| [omnichannel-service](omnichannel-service/ER-DIAGRAM.md) | `omnichannel_db` | Tables built |
| [ai-service](ai-service/ER-DIAGRAM.md) | `ai_db` | Planned |
| [notification-service](notification-service/ER-DIAGRAM.md) | `notification_db` | Planned |
| [analytics-service](analytics-service/ER-DIAGRAM.md) | `analytics_db` | Planned |
