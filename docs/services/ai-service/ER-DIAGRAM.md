# ai-service: `ai_db` ER diagram

**Status:** Planned. No code yet; build the tables from this diagram.  
**Rules:** [ADR-012](../../adr/ADR-012-database-per-service.md). Only `ai-service` connects to `ai_db`. A column marked `ref` holds another service's id as a plain `uuid` with no foreign key. Every business table carries `organization_id` for tenancy ([ADR-010](../../adr/ADR-010-multi-tenancy.md)).

```mermaid
erDiagram
    knowledge_documents ||--o{ knowledge_chunks : "split into"
    ai_conversation_contexts ||..o{ ai_actions : "same conversation"
    ai_actions {
        uuid id PK
        uuid organization_id "ref business"
        uuid conversation_id "ref omnichannel"
        uuid message_id "ref omnichannel"
        uuid customer_id "ref crm"
        varchar intent
        jsonb entities
        varchar tool_name
        jsonb tool_input
        jsonb tool_output
        enum tool_status
        varchar tool_error
        char idempotency_key UK
        numeric confidence_raw
        numeric confidence_final
        enum decision "respond, tool, escalate, failed"
        varchar escalation_reason
        uuid_array retrieved_chunk_ids
        varchar model_name
        int latency_ms
        timestamptz created_at
    }
    ai_conversation_contexts {
        uuid id PK
        uuid organization_id "ref business"
        uuid conversation_id UK "ref omnichannel"
        varchar summary
        varchar last_intent
        jsonb rolling_facts
        int turn_count
        timestamptz updated_at
    }
    knowledge_documents {
        uuid id PK
        uuid organization_id "ref business"
        varchar title
        enum source_type
        enum status "draft, published, archived"
        text body
        int version
        uuid created_by "ref auth.users"
        timestamptz created_at
        timestamptz updated_at
    }
    knowledge_chunks {
        uuid id PK
        uuid organization_id "ref business"
        uuid document_id FK
        int chunk_index
        text content
        vector embedding "768, HNSW index"
        int token_count
        jsonb metadata
    }
```
