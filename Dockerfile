FROM python:3.11-slim@sha256:a3ab0b966bc4e91546a033e22093cb840908979487a9fc0e6e38295747e49ac0 AS base
WORKDIR /app
RUN pip install --no-cache-dir uv==0.11.7
COPY pyproject.toml uv.lock ./
FROM base AS runtime
RUN uv sync --locked --no-dev
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY config.json ./
COPY backend backend
COPY experiments experiments
COPY tests tests
COPY deploy/runner_index.py deploy/
COPY data data
COPY tools tools

FROM base AS dev
RUN uv sync --locked --only-dev

FROM runtime AS app
