
FROM python:3.12-slim AS base

WORKDIR /app

COPY pyproject.toml .

RUN pip install --no-cache-dir .

COPY app app


# Stage for automated testing
FROM base AS test

RUN pip install --no-cache-dir ".[test]"

COPY tests tests

CMD ["pytest", "-q"]


# Stage for running the microservice
FROM base AS runtime

USER nobody

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
