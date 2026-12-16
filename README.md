# CRMAI

A CRM with a website chat widget and a shared inbox. A React frontend talks to Python (FastAPI) microservices through the Kong API gateway. Each service has its own PostgreSQL database.

## What you need

- Docker Desktop
- Node.js (for the frontend)
- `sh` and `openssl` (on Windows use Git Bash)

## Set up and run

Run these from the repository root.

Create your local keys and database passwords. You only need this once, and again after a new service is added:

```bash
sh scripts/setup-dev.sh
```

Start the gateway, the services and PostgreSQL:

```bash
docker compose up -d --build --wait
```

Check it is running:

```bash
curl -i http://localhost:8080/api/v1/auth/health
```

Start the frontend on the real API:

```bash
cd frontend && npm install && VITE_USE_MOCK=false npm run dev
```

The staff console is at <http://localhost:5173>.

To try the screens without any backend, leave out `VITE_USE_MOCK=false` after copying `frontend/.env.example` to `frontend/.env`. See [frontend/README.md](frontend/README.md).

## Demo data

With the stack running, create one demo company with a user for each role:

```bash
python3 scripts/seed-dev-users.py
```

| Email | Role |
| --- | --- |
| `admin@crmai.example` | Admin |
| `marketing.manager@crmai.example` | Marketing manager |
| `marketing.exec@crmai.example` | Marketing executive |
| `sales.manager@crmai.example` | Sales manager |
| `sales.exec@crmai.example` | Sales executive |

The password is `password123`. These accounts are for local development only.

## Chat widget

Open `http://localhost:5173/widget.html?key=YOUR_WIDGET_KEY`. The key belongs to a company: sign in as the admin and copy it from the workspace settings.

## Tests

Each service has its own test run:

```bash
docker compose run --rm --build auth-service-test
```

```bash
docker compose run --rm --build business-service-test
```

```bash
docker compose run --rm --build crm-service-test
```

```bash
docker compose run --rm --build omnichannel-service-test
```

```bash
docker compose run --rm --build notification-service-test
```

Frontend type check and build:

```bash
cd frontend && npm run build
```

## After pulling changes

- Run `sh scripts/setup-dev.sh`, then `docker compose up -d --build --wait`.
- If `gateway/kong.yml` changed, run `docker compose restart kong`.
- A new service database is created only on an empty PostgreSQL volume. See [docs/deployment/API-GATEWAY.md](docs/deployment/API-GATEWAY.md).

## More

- [Architecture (C4)](docs/architecture/C4-DIAGRAMS.md)
- [API specification](docs/api/API-SPECIFICATION.md)
- [Gateway and authentication](docs/deployment/API-GATEWAY.md)
