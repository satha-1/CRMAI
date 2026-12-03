# auth-service: `auth_db` ER diagram

**Status:** Built. Migrations: `services/auth-service/app/db/migrations`.  
**Rules:** [ADR-012](../../adr/ADR-012-database-per-service.md). Only `auth-service` connects to `auth_db`. A column marked `ref` holds another service's id as a plain `uuid` with no foreign key. Every business table carries `organization_id` for tenancy ([ADR-010](../../adr/ADR-010-multi-tenancy.md)).

Owns sign-in only: accounts, refresh tokens and the sign-in audit log. Companies, roles and memberships are in [business-service](../business-service/ER-DIAGRAM.md).

```mermaid
erDiagram
    users ||--o{ refresh_tokens : "has"
    users ||--o{ auth_audit_logs : "acts in"
    users {
        uuid id PK
        varchar email UK
        varchar password_hash
        varchar full_name
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        char token_hash UK
        uuid family_id "rotation family"
        timestamptz expires_at
        timestamptz revoked_at
        timestamptz created_at
    }
    auth_audit_logs {
        uuid id PK
        uuid user_id FK "null for failed logins"
        varchar action "user.login, user.logout, token.reuse"
        inet ip
        jsonb metadata
        timestamptz created_at
    }
```
