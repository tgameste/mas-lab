FROM python:3.12-slim

ARG PIP_INDEX_URL=https://pypi.org/simple
ARG UV_DEFAULT_INDEX=https://pypi.org/simple
ARG PIP_DEFAULT_TIMEOUT=15
ARG UV_HTTP_TIMEOUT=30

RUN pip install --no-cache-dir uv==0.8.13 \
    && useradd --create-home --uid 1001 appuser

WORKDIR /code

ENV UV_LINK_MODE=copy

COPY ./pyproject.toml ./README.md ./uv.lock* ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --no-install-project

COPY ./app ./app

RUN --mount=type=cache,target=/root/.cache/uv uv sync \
    && chown -R appuser:appuser /code

USER appuser

ARG COMMIT_SHA=""
ENV COMMIT_SHA=${COMMIT_SHA}

ARG AGENT_VERSION=0.1.0
ENV AGENT_VERSION=${AGENT_VERSION}

EXPOSE 8080

CMD ["uv", "run", "uvicorn", "app.fast_api_app:app", "--host", "0.0.0.0", "--port", "8080"]
