# ─────────────────────────────────────────────────────────────────────────────
# Stage 1 — dependency builder
#   Uses Python 3.12 so all pydantic-core / Rust-extension wheels are
#   available pre-built; no Rust toolchain needed in the image.
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# System deps needed only to compile any remaining C extensions (psycopg2, etc.)
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first so Docker caches this layer separately from source
COPY requirements.txt .

# Install into an isolated prefix so we can copy just the site-packages
RUN pip install --upgrade pip \
 && pip install --prefix=/install --no-cache-dir -r requirements.txt


# ─────────────────────────────────────────────────────────────────────────────
# Stage 2 — runtime image
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

WORKDIR /app

# Runtime system lib for psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application source
COPY src/ ./src/

# Non-root user for security
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser
USER appuser

# Expose the API port
EXPOSE 8000

# Health-check so Docker / compose knows when the API is ready
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/docs')"

# Default command — override with env vars via docker-compose or --env-file
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
