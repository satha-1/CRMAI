# CRMAI Microservice Skeleton

## Overview

This reusable microservice skeleton was developed for CRM-18 to provide a consistent starting point for new microservices in the CRMAI project.

The template follows the existing FastAPI-based microservice architecture and provides common infrastructure that can be reused by other development team members.

## Features

- Environment-based configuration using Pydantic Settings.
- PostgreSQL database connectivity using SQLAlchemy and Psycopg.
- Database session management through dependency injection.
- Standard JSON error responses.
- Structured JSON request logging.
- Request ID generation and correlation.
- Sanitized exception stack-frame logging.
- Database-aware health check endpoint.
- Swagger API documentation.
- Multi-stage Docker build for testing and runtime execution.
- Automated testing using Pytest.

## Project Structure

| File | Responsibility |
|---|---|
| app/main.py | FastAPI application and health endpoint |
| app/core/config.py | Environment configuration |
| app/core/errors.py | Standard error handling |
| app/core/logging.py | Structured request logging |
| app/db/session.py | Database engine and session management |
| app/api/deps.py | Database dependency injection |
| tests/test_health.py | Health and response schema tests |
| tests/test_errors.py | Error handling and secure logging tests |
| tests/test_logging.py | Request logging and correlation tests |
| Dockerfile | Test and runtime image configuration |
| pyproject.toml | Python dependencies |
| .env.example | Example environment variables |
| .dockerignore | Docker build exclusions |

## Environment Variables

| Variable | Description |
|---|---|
| SERVICE_NAME | Name of the microservice |
| DATABASE_URL | Database connection URL |
| LOG_LEVEL | Application logging level |

The values in .env.example are placeholders. Actual credentials must not be committed to Git.

## Build the Runtime Image

Run from the CRMAI repository root:

```
docker build --target runtime -t crmai-service-skeleton:dev ./templates/service-skeleton
```

## Build the Testing Image

```
docker build --target test -t crmai-service-skeleton:test ./templates/service-skeleton
```

## Run Automated Tests

Run the automated tests using a temporary SQLite database:

```
docker run --rm -e "DATABASE_URL=sqlite+pysqlite:///:memory:" -e "LOG_LEVEL=INFO" crmai-service-skeleton:test python -m pytest -v
```

## PostgreSQL Integration Testing

Create an isolated Docker network:

```
docker network create crmai-skeleton-test-net
```

Start a temporary PostgreSQL database:

```
docker run -d --name crmai-skeleton-test-db --network crmai-skeleton-test-net -e POSTGRES_USER=skeleton_test -e POSTGRES_PASSWORD=test_password -e POSTGRES_DB=skeleton_test postgres:16
```

Check database readiness:

```
docker exec crmai-skeleton-test-db pg_isready -h 127.0.0.1 -U skeleton_test -d skeleton_test
```

After the database accepts connections, execute the tests:

```
docker run --rm --network crmai-skeleton-test-net -e "DATABASE_URL=postgresql+psycopg://skeleton_test:test_password@crmai-skeleton-test-db:5432/skeleton_test" -e "LOG_LEVEL=INFO" crmai-service-skeleton:test python -m pytest -v
```

## Run the Microservice

```
docker run -d --name crmai-skeleton-demo --network crmai-skeleton-test-net -p 127.0.0.1:8091:8000 -e "DATABASE_URL=postgresql+psycopg://skeleton_test:test_password@crmai-skeleton-test-db:5432/skeleton_test" crmai-service-skeleton:dev
```

The published port is intended for local testing only.

## API Endpoints

- Health check: http://localhost:8091/health
- Swagger documentation: http://localhost:8091/docs
- OpenAPI specification: http://localhost:8091/openapi.json

The health endpoint executes a SELECT 1 query to verify database connectivity.

It returns HTTP 200 when the service and database are available and HTTP 503 when a database operation fails during the health check.

## Testing Results

| Testing activity | Result |
|---|---|
| Initial SQLite automated tests | 9/9 passed |
| Initial PostgreSQL integration tests | 9/9 passed |
| PostgreSQL regression testing | 9/9 passed |
| Final PostgreSQL automated tests | 11/11 passed |
| Actual database failure testing | Passed on initial runtime |
| Database recovery testing | Passed on initial runtime |
| Structured request correlation | Passed |
| Secure error logging test | Passed |
| Health response schema test | Passed |

## Known Limitations

One Starlette dependency deprecation warning related to HTTPX was observed during automated testing. It did not cause test failures.

The skeleton does not include service-specific business logic, database migrations, authentication enforcement or Kong routing. These must be configured when implementing an actual microservice.

The template uses an isolated testing environment and does not modify the existing Auth Service or Business Service.

## Reusing the Template

1. Copy the skeleton into a new service directory under services/.
2. Update the service name and project metadata.
3. Configure a dedicated service-owned database.
4. Add the required business logic, schemas, repositories and API routes.
5. Add authentication, authorization and database migrations as required.
6. Configure Docker Compose and Kong routing according to the project architecture.
7. Extend and execute the automated tests before submitting a pull request.

## Cleanup

After completing local testing, remove only the temporary testing containers and network:

```
docker rm -f crmai-skeleton-demo
docker rm -f -v crmai-skeleton-test-db
docker network rm crmai-skeleton-test-net
```

Do not remove the existing CRMAI application containers or databases.