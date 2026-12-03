# C4 Diagrams

**Architecture:** microservices behind a Kong API gateway ([ADR-011](../adr/ADR-011-microservices-kong-gateway.md), accepted 2026-12-03).  
**Authentication:** built in-house in `auth-service`. No Keycloak or other external identity provider.

The diagrams follow the [C4 model](https://c4model.com): system context, containers, components, then deployment. Solid lines exist in the MVP. Dashed lines are planned, simulated, or waiting for a provider account.

| Colour | Meaning |
| --- | --- |
| Dark blue | Person |
| Blue | Container or component in CRMAI that is **built** |
| Light blue | Container or component in CRMAI that is **planned** |
| Grey | External system |

Where a diagram depends on an open question in ADR-011, the label says so, for example "open question 4". Those parts may change when the team answers it.

## Level 1: System context

Who uses CRMAI and which outside systems it talks to.

```mermaid
flowchart TB
    customer["<b>Customer</b><br/>[Person]<br/>Asks questions and books visits<br/>through the website or other channels"]
    agent["<b>Staff agent</b><br/>[Person]<br/>Handles conversations, leads,<br/>follow-ups, calls and visits"]
    supervisor["<b>Supervisor</b><br/>[Person]<br/>Assigns work, handles escalations,<br/>publishes knowledge, reads reports"]
    admin["<b>Administrator</b><br/>[Person]<br/>Manages the company, staff and roles"]

    crmai["<b>CRMAI</b><br/>[Software system]<br/>AI-assisted CRM. An AI agent answers customers<br/>across channels and hands over to staff when needed"]

    llm["<b>LLM provider</b><br/>[External system]<br/>OpenAI-compatible API:<br/>chat, tool calls, embeddings"]
    mail["<b>Email provider</b><br/>[External system]<br/>SMTP out, inbound webhook.<br/>Mailpit in development"]
    meta["<b>Meta platforms</b><br/>[External system]<br/>WhatsApp, Facebook, Instagram"]
    voice["<b>Voice provider</b><br/>[External system]<br/>Call transcripts"]

    customer -->|"Chats on the website widget<br/>[HTTPS, WebSocket]"| crmai
    customer -.->|"Sends email, WhatsApp<br/>and social messages"| mail & meta
    agent -->|"Uses the staff console<br/>[HTTPS]"| crmai
    supervisor -->|"Uses the staff console<br/>[HTTPS]"| crmai
    admin -->|"Uses the staff console<br/>[HTTPS]"| crmai

    crmai -->|"Classifies, plans, replies, embeds<br/>[HTTPS/JSON]"| llm
    crmai -->|"Sends and receives email<br/>[SMTP, webhook]"| mail
    crmai -.->|"Sends and receives messages<br/>[webhooks, simulated for now]"| meta
    crmai -.->|"Receives transcripts<br/>[future]"| voice

    classDef person fill:#08427b,stroke:#052e56,color:#fff
    classDef system fill:#1168bd,stroke:#0b4884,color:#fff
    classDef external fill:#999,stroke:#6b6b6b,color:#fff
    class customer,agent,supervisor,admin person
    class crmai system
    class llm,mail,meta,voice external
```

## Level 2: Containers

The deployable parts of CRMAI. Clients reach the API only through Kong. Services publish no ports.

```mermaid
flowchart TB
    customer["<b>Customer</b><br/>[Person]"]
    staff["<b>Staff</b><br/>[Person]<br/>Agent, supervisor, admin"]

    subgraph crmai["CRMAI"]
        direction TB
        widget["<b>Chat widget</b><br/>[Container: React, TypeScript]<br/>Public chat embedded on<br/>the company website"]
        console["<b>Staff console</b><br/>[Container: React, TypeScript, Vite]<br/>Inbox, customers, leads, calls,<br/>visits, knowledge, analytics, admin"]
        mobile["<b>Staff mobile app</b><br/>[Container: Expo]<br/>Inbox, customers, follow-ups,<br/>escalations"]

        kong["<b>API gateway</b><br/>[Container: Kong, DB-less]<br/>Single entry point. Routes by path,<br/>checks the JWT signature, adds X-Request-ID"]

        auth["<b>auth-service</b><br/>[Container: FastAPI]<br/>Accounts, passwords, login,<br/>RS256 tokens, permissions"]
        business["<b>business-service</b><br/>[Container: FastAPI]<br/>Companies, staff, roles,<br/>workspace settings"]
        crm["<b>crm-service</b><br/>[Container: FastAPI]<br/>Customers, contacts, leads, follow-ups,<br/>tasks, timeline, calls, site visits"]
        omni["<b>omnichannel-service</b><br/>[Container: FastAPI]<br/>Channel adapters, shared inbox,<br/>conversations, human handover"]
        ai["<b>ai-service</b><br/>[Container: FastAPI]<br/>AI agent, escalation policy,<br/>knowledge base, RAG"]
        notify["<b>notification-service</b><br/>[Container: FastAPI]<br/>In-app and email alerts,<br/>follow-up and overdue scanners"]
        analytics["<b>analytics-service</b><br/>[Container: FastAPI]<br/>Read-only dashboards<br/>and team reports"]

        db[("<b>Database</b><br/>[Container: PostgreSQL 16 + pgvector]<br/>Shared crmai database for now<br/>(open question 2)")]
    end

    llm["<b>LLM provider</b><br/>[External system]"]
    mail["<b>Email provider</b><br/>[External system]"]
    meta["<b>Meta platforms</b><br/>[External system]"]

    customer -->|"Chats<br/>[HTTPS, WebSocket]"| widget
    staff -->|"Uses<br/>[HTTPS]"| console
    staff -.->|"Uses"| mobile

    widget -->|"/api/v1/widget, /ws/widget"| kong
    console -->|"/api/v1/* with JWT<br/>[HTTPS, WebSocket]"| kong
    mobile -.->|"/api/v1/* with JWT"| kong
    mail -.->|"/api/v1/webhooks/email"| kong
    meta -.->|"webhooks, simulated"| kong

    kong -->|"/auth"| auth
    kong -->|"/users, /organizations"| business
    kong -.->|"/customers, /leads, /followups,<br/>/tasks, /calls, /visits"| crm
    kong -.->|"/conversations, /messages, /escalations,<br/>/widget, /webhooks, /ws"| omni
    kong -.->|"/knowledge, /agent"| ai
    kong -.->|"/notifications"| notify
    kong -.->|"/analytics"| analytics

    business -->|"Creates login accounts<br/>POST /internal/accounts"| auth
    omni -.->|"Runs an agent turn<br/>[internal HTTP, open question 4]"| ai
    ai -.->|"Tool calls: customer, lead,<br/>follow-up, task [internal HTTP]"| crm
    ai -.->|"Sends reply, escalates"| omni
    crm -.->|"Follow-up and task events"| notify
    omni -.->|"Escalation events"| notify

    auth & business --> db
    crm & omni & ai & notify -.-> db
    analytics -.->|"Reads only"| db

    ai -.->|"HTTPS/JSON"| llm
    notify -.->|"SMTP"| mail
    omni -.->|"SMTP, provider APIs"| mail & meta

    classDef person fill:#08427b,stroke:#052e56,color:#fff
    classDef built fill:#1168bd,stroke:#0b4884,color:#fff
    classDef planned fill:#85bbf0,stroke:#5d82a8,color:#000
    classDef external fill:#999,stroke:#6b6b6b,color:#fff
    class customer,staff person
    class widget,console,kong,auth,business,db built
    class mobile,crm,omni,ai,notify,analytics planned
    class llm,mail,meta external
```

Every service checks the token again and checks its expiry, because Kong does not check expiry and only the service can return `AUTH_EXPIRED`. How services other than `auth-service` load permissions is open question 5.

## Level 3: Components

Every service uses the same layers: `api` → `services` → `repositories` → `models`, with `core` for config, errors and security.

### auth-service (built)

```mermaid
flowchart TB
    kong["<b>Kong</b><br/>[Container]"]
    business["<b>business-service</b><br/>[Container]"]
    db[("<b>Database</b><br/>[Container]")]

    subgraph auth["auth-service"]
        authApi["<b>Auth endpoints</b><br/>[FastAPI router]<br/>login, refresh, logout,<br/>signup, /auth/me"]
        usersApi["<b>User endpoints</b><br/>[FastAPI router]<br/>Account lookups"]
        internalApi["<b>Internal endpoints</b><br/>[FastAPI router]<br/>POST /internal/accounts.<br/>Not routed by Kong"]
        deps["<b>Auth dependencies</b><br/>[FastAPI deps]<br/>Verifies token and expiry,<br/>require_permission"]
        authSvc["<b>AuthService</b><br/>[Python]<br/>Login, refresh rotation,<br/>logout, account creation"]
        security["<b>Security</b><br/>[core]<br/>Password hashing, RS256 signing<br/>with the private key"]
        rate["<b>Rate limiter</b><br/>[core]<br/>In-memory login limits<br/>(open question 7)"]
        userRepo["<b>UserRepository</b><br/>[SQLAlchemy]"]
        tokenRepo["<b>TokenRepository</b><br/>[SQLAlchemy]<br/>Refresh tokens"]
        migrations["<b>Migrations</b><br/>[Alembic]<br/>Runs all shared-database migrations"]
    end

    kong --> authApi & usersApi
    business -->|"POST /internal/accounts"| internalApi
    authApi --> rate
    authApi & usersApi & internalApi --> deps
    authApi & internalApi --> authSvc
    usersApi --> userRepo
    authSvc --> security
    authSvc --> userRepo & tokenRepo
    userRepo & tokenRepo --> db
    migrations --> db

    classDef built fill:#1168bd,stroke:#0b4884,color:#fff
    classDef comp fill:#85bbf0,stroke:#5d82a8,color:#000
    class kong,business,db built
    class authApi,usersApi,internalApi,deps,authSvc,security,rate,userRepo,tokenRepo,migrations comp
```

### business-service (built)

```mermaid
flowchart TB
    kong["<b>Kong</b><br/>[Container]"]
    auth["<b>auth-service</b><br/>[Container]"]
    db[("<b>Database</b><br/>[Container]")]

    subgraph business["business-service"]
        orgApi["<b>Organization endpoints</b><br/>[FastAPI router]<br/>/api/v1/organizations"]
        staffApi["<b>Staff endpoints</b><br/>[FastAPI router]<br/>/api/v1/users"]
        deps["<b>Auth dependencies</b><br/>[FastAPI deps]<br/>Verifies token and expiry"]
        orgSvc["<b>OrganizationService</b><br/>[Python]<br/>Company and workspace settings"]
        staffSvc["<b>StaffService</b><br/>[Python]<br/>Invite staff, assign roles"]
        authClient["<b>AuthClient</b><br/>[HTTP client]<br/>Asks auth-service to create<br/>accounts. Never sees passwords"]
        repos["<b>Repositories</b><br/>[SQLAlchemy]"]
    end

    kong --> orgApi & staffApi
    orgApi & staffApi --> deps
    orgApi --> orgSvc
    staffApi --> staffSvc
    staffSvc --> authClient
    authClient -->|"POST /internal/accounts"| auth
    orgSvc & staffSvc --> repos
    repos --> db

    classDef built fill:#1168bd,stroke:#0b4884,color:#fff
    classDef comp fill:#85bbf0,stroke:#5d82a8,color:#000
    class kong,auth,db built
    class orgApi,staffApi,deps,orgSvc,staffSvc,authClient,repos comp
```

### crm-service (planned)

A lead change and its timeline entry save in one transaction, so they live in the same service.

```mermaid
flowchart TB
    kong["<b>Kong</b><br/>[Container]"]
    ai["<b>ai-service</b><br/>[Container]"]
    omni["<b>omnichannel-service</b><br/>[Container]"]
    notify["<b>notification-service</b><br/>[Container]"]
    db[("<b>Database</b><br/>[Container]")]

    subgraph crm["crm-service"]
        api["<b>CRM endpoints</b><br/>[FastAPI routers]<br/>customers, leads, follow-ups,<br/>tasks, calls, visits, timeline"]
        internalApi["<b>Internal endpoints</b><br/>[FastAPI router]<br/>Used by AI tool calls"]
        customerSvc["<b>CustomerService</b><br/>Profiles and contacts"]
        identitySvc["<b>IdentityService</b><br/>Channel identity to customer"]
        leadSvc["<b>LeadService</b><br/>Lead rules and status transitions"]
        followSvc["<b>FollowUpService</b><br/>Schedule, complete, cancel"]
        taskSvc["<b>TaskService</b><br/>Internal tasks"]
        callVisitSvc["<b>Call and VisitService</b><br/>Call assignment, site visits"]
        journeySvc["<b>JourneyService</b><br/>Appends the timeline and audit log"]
        repos["<b>Repositories</b><br/>[SQLAlchemy]"]
    end

    kong --> api
    ai -->|"get_customer, create_lead,<br/>create_followup, create_support_task"| internalApi
    omni -->|"Resolve customer from<br/>channel identity"| internalApi
    api & internalApi --> customerSvc & leadSvc & followSvc & taskSvc & callVisitSvc
    internalApi --> identitySvc
    leadSvc & followSvc & taskSvc & callVisitSvc & customerSvc --> journeySvc
    followSvc & taskSvc -.->|"Due and assigned events"| notify
    customerSvc & identitySvc & leadSvc & followSvc & taskSvc & callVisitSvc & journeySvc --> repos
    repos --> db

    classDef ext fill:#1168bd,stroke:#0b4884,color:#fff
    classDef comp fill:#85bbf0,stroke:#5d82a8,color:#000
    class kong,ai,omni,notify,db ext
    class api,internalApi,customerSvc,identitySvc,leadSvc,followSvc,taskSvc,callVisitSvc,journeySvc,repos comp
```

### omnichannel-service (planned)

All channels implement `ChannelAdapter` and produce a `CanonicalMessage` ([ADR-006](../adr/ADR-006-omnichannel.md)).

```mermaid
flowchart TB
    kong["<b>Kong</b><br/>[Container]"]
    ai["<b>ai-service</b><br/>[Container]"]
    crm["<b>crm-service</b><br/>[Container]"]
    notify["<b>notification-service</b><br/>[Container]"]
    db[("<b>Database</b><br/>[Container]")]
    mail["<b>Email provider</b><br/>[External]"]
    meta["<b>Meta platforms</b><br/>[External]"]

    subgraph omni["omnichannel-service"]
        widgetApi["<b>Widget API</b><br/>[FastAPI + WebSocket]<br/>/widget, /ws/widget"]
        inboxApi["<b>Inbox API</b><br/>[FastAPI + WebSocket]<br/>/conversations, /messages, /ws/inbox"]
        hooks["<b>Webhooks and simulator</b><br/>[FastAPI]<br/>/webhooks/email, /simulator/inbound"]
        escApi["<b>Escalation API</b><br/>[FastAPI]<br/>/escalations"]
        router["<b>ChannelRouter</b><br/>Dedupe and dispatch"]
        adapters["<b>Channel adapters</b><br/>Website, email (real).<br/>WhatsApp, Facebook,<br/>Instagram, voice (simulated)"]
        convSvc["<b>ConversationService</b><br/>Threads, history, lock"]
        handover["<b>HandoverService</b><br/>Takeover, release,<br/>turns the AI off"]
        escSvc["<b>EscalationService</b><br/>Queue and SLA"]
        repos["<b>Repositories</b><br/>[SQLAlchemy]"]
    end

    kong --> widgetApi & inboxApi & hooks & escApi
    widgetApi & hooks --> router
    router --> adapters
    router --> convSvc
    convSvc -->|"Resolve customer"| crm
    convSvc -.->|"Run an agent turn<br/>(open question 4)"| ai
    ai -.->|"send_message, escalate_to_human"| inboxApi
    inboxApi --> convSvc & handover
    escApi --> escSvc
    escSvc --> handover
    escSvc -.->|"Escalation created"| notify
    adapters -.-> mail & meta
    convSvc & handover & escSvc --> repos
    repos --> db

    classDef ext fill:#1168bd,stroke:#0b4884,color:#fff
    classDef comp fill:#85bbf0,stroke:#5d82a8,color:#000
    classDef external fill:#999,stroke:#6b6b6b,color:#fff
    class kong,ai,crm,notify,db ext
    class widgetApi,inboxApi,hooks,escApi,router,adapters,convSvc,handover,escSvc,repos comp
    class mail,meta external
```

### ai-service (planned)

The orchestrator owns the loop, the round cap and the policy ([ADR-003](../adr/ADR-003-ai-strategy.md), [ADR-008](../adr/ADR-008-human-in-loop.md)). Tools are not public HTTP endpoints.

```mermaid
flowchart TB
    kong["<b>Kong</b><br/>[Container]"]
    omni["<b>omnichannel-service</b><br/>[Container]"]
    crm["<b>crm-service</b><br/>[Container]"]
    db[("<b>Database + pgvector</b><br/>[Container]")]
    llm["<b>LLM provider</b><br/>[External]"]

    subgraph ai["ai-service"]
        turnApi["<b>Agent turn endpoint</b><br/>[FastAPI, internal]<br/>Called per inbound message"]
        knowApi["<b>Knowledge endpoints</b><br/>[FastAPI]<br/>/knowledge: draft, publish"]
        orch["<b>Orchestrator</b><br/>Turn loop and round cap"]
        planner["<b>Intent and planner</b><br/>Structured model calls"]
        policy["<b>Escalation policy</b><br/>Respond or escalate,<br/>with a reason code"]
        executor["<b>Tool executor</b><br/>Authorizes and runs tools,<br/>records ai_actions"]
        rag["<b>RAG</b><br/>Chunk, embed, search"]
        llmClient["<b>LLMClient</b><br/>[OpenAI-compatible adapter]<br/>Chat, tool calls, embeddings"]
        repos["<b>Repositories</b><br/>[SQLAlchemy]<br/>ai_actions, documents, chunks"]
    end

    omni -.->|"(open question 4)"| turnApi
    kong --> knowApi
    turnApi --> orch
    orch --> planner & policy & executor
    planner --> rag
    planner --> llmClient
    knowApi --> rag
    rag --> llmClient
    llmClient --> llm
    executor -->|"Customer, lead,<br/>follow-up, task tools"| crm
    executor -->|"send_message,<br/>escalate_to_human"| omni
    executor & rag --> repos
    repos --> db

    classDef ext fill:#1168bd,stroke:#0b4884,color:#fff
    classDef comp fill:#85bbf0,stroke:#5d82a8,color:#000
    classDef external fill:#999,stroke:#6b6b6b,color:#fff
    class kong,omni,crm,db ext
    class turnApi,knowApi,orch,planner,policy,executor,rag,llmClient,repos comp
    class llm external
```

### notification-service (planned)

```mermaid
flowchart TB
    kong["<b>Kong</b><br/>[Container]"]
    crm["<b>crm-service</b><br/>[Container]"]
    omni["<b>omnichannel-service</b><br/>[Container]"]
    db[("<b>Database</b><br/>[Container]")]
    mail["<b>Email provider</b><br/>[External]"]

    subgraph notify["notification-service"]
        api["<b>Notification endpoints</b><br/>[FastAPI + WebSocket]<br/>/notifications: list, mark read"]
        events["<b>Event intake</b><br/>[FastAPI, internal]<br/>Events from other services"]
        notifSvc["<b>NotificationService</b><br/>Creates in-app alerts,<br/>sends optional email"]
        scanner["<b>Follow-up scanner</b><br/>[Background job]<br/>Due and missed follow-ups"]
        overdue["<b>Overdue checker</b><br/>[Background job]<br/>Escalation SLA warnings"]
        repos["<b>Repositories</b><br/>[SQLAlchemy]"]
    end

    kong --> api
    crm & omni -.-> events
    events --> notifSvc
    scanner & overdue --> notifSvc
    scanner & overdue --> repos
    api --> repos
    notifSvc --> repos
    notifSvc -.->|"SMTP"| mail
    repos --> db

    classDef ext fill:#1168bd,stroke:#0b4884,color:#fff
    classDef comp fill:#85bbf0,stroke:#5d82a8,color:#000
    classDef external fill:#999,stroke:#6b6b6b,color:#fff
    class kong,crm,omni,db ext
    class api,events,notifSvc,scanner,overdue,repos comp
    class mail external
```

Run one replica of this service only. Two would run the scanners twice and send duplicate alerts.

### analytics-service (planned)

```mermaid
flowchart TB
    kong["<b>Kong</b><br/>[Container]"]
    db[("<b>Database</b><br/>[Container]")]

    subgraph analytics["analytics-service"]
        api["<b>Analytics endpoints</b><br/>[FastAPI]<br/>/analytics: overview, agents"]
        metrics["<b>MetricsService</b><br/>Date range and role filters"]
        queries["<b>Report queries</b><br/>[SQL, read-only]<br/>Leads, conversations, escalations,<br/>AI actions, team performance"]
    end

    kong --> api
    api --> metrics
    metrics --> queries
    queries -->|"Reads only"| db

    classDef ext fill:#1168bd,stroke:#0b4884,color:#fff
    classDef comp fill:#85bbf0,stroke:#5d82a8,color:#000
    class kong,db ext
    class api,metrics,queries comp
```

## Dynamic view: a customer message answered by the AI

```mermaid
sequenceDiagram
    autonumber
    actor C as Customer
    participant W as Chat widget
    participant K as Kong
    participant O as omnichannel-service
    participant R as crm-service
    participant A as ai-service
    participant L as LLM provider
    participant N as notification-service

    C->>W: Types a question
    W->>K: POST /api/v1/widget/messages
    K->>O: Forwards with X-Request-ID
    O->>R: Resolve customer from channel identity
    O->>A: Run agent turn (open question 4)
    A->>L: Classify intent and plan
    A->>R: Tool call, for example create_lead
    A->>A: Escalation policy
    alt AI is confident
        A->>O: send_message
        O-->>W: Reply over /ws/widget
    else Needs a person
        A->>O: escalate_to_human
        O->>O: Turn AI off, lock conversation
        O->>N: Escalation created
        N-->>N: Alert staff in-app
    end
```

## Deployment

One host running Docker Compose. Only Kong and the static web files are reachable from outside.

```mermaid
flowchart TB
    browser["<b>Browser or phone</b><br/>[Device]"]
    llm["<b>LLM provider</b><br/>[External]"]
    mail["<b>SMTP / Mailpit</b><br/>[External, dev profile]"]

    subgraph host["Host: one Linux VM or lab machine (Docker Compose)"]
        subgraph edge["Published ports"]
            kong["<b>kong</b><br/>[Container]<br/>:8080"]
            web["<b>Static web</b><br/>[Container]<br/>Console and widget builds"]
        end
        subgraph net["Internal Docker network, no published ports"]
            auth["auth-service"]
            business["business-service"]
            crm["crm-service"]
            omni["omnichannel-service"]
            ai["ai-service"]
            notify["notification-service<br/>(one replica)"]
            analytics["analytics-service"]
            db[("postgres<br/>pgvector/pgvector:pg16<br/>volume: postgres-data")]
        end
        keys["<b>jwt keys</b><br/>[Docker secrets]<br/>Private key: auth-service only.<br/>Public key: Kong and services"]
    end

    browser --> kong & web
    kong --> auth & business & crm & omni & ai & notify & analytics
    auth & business & crm & omni & ai & notify & analytics --> db
    ai --> llm
    notify & omni --> mail
    keys -.-> auth & kong

    classDef built fill:#1168bd,stroke:#0b4884,color:#fff
    classDef planned fill:#85bbf0,stroke:#5d82a8,color:#000
    classDef external fill:#999,stroke:#6b6b6b,color:#fff
    class kong,web,auth,business,db,keys built
    class crm,omni,ai,notify,analytics planned
    class browser,llm,mail external
```

TLS, CORS and gateway rate limiting are not configured yet (ADR-011, Consequences).
