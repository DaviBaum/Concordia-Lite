FROM node:20-bookworm-slim AS frontend
WORKDIR /work/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock README.md LICENSE NOTICE DATA_LICENSES.md ./
COPY src/ src/
RUN uv sync --frozen --no-dev
COPY configs/ configs/
COPY scripts/ scripts/
COPY data/licenses/ data/licenses/
COPY data/provenance/ data/provenance/
COPY frontend/package-lock.json frontend/package-lock.json
COPY --from=frontend /work/frontend/dist frontend/dist
EXPOSE 8000
ENTRYPOINT ["uv", "run", "--no-sync", "concordia"]
CMD ["doctor"]
