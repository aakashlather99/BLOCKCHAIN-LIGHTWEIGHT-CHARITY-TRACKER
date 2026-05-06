# ── Stage 1: Frontend Build ─────────────────────────────────────────────────
# Uses a dedicated Node image to build the React/TypeScript SPA with Vite.
# Only the compiled dist/ directory is carried into the runtime image,
# keeping the final container free of Node.js, npm, and node_modules.
FROM node:20-bookworm-slim AS frontend

WORKDIR /app

# Install dependencies first (separate layer for cache efficiency).
COPY package*.json ./
RUN npm ci --ignore-scripts

# Copy source and build. The Vite build output lands in /app/dist/.
COPY . .
RUN npm run build

# ── Stage 2: Python Runtime ──────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLASK_ENV=production \
    CLEARGIVE_DATA_DIR=/app/runtime

# Install curl (health-check) and clean apt cache in a single layer.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies before copying source code so this layer
# is cached unless requirements.txt changes.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code.
COPY . .

# Copy the pre-built frontend from Stage 1.
COPY --from=frontend /app/dist ./dist

# Create runtime directories. /app/runtime is the default DATA_DIR;
# mount this as a Docker volume for persistent blockchain and database storage.
RUN mkdir -p /app/runtime /app/uploads /app/logs

EXPOSE 5000

# Health check: curl the /api/health endpoint every 30s.
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:5000/api/health || exit 1

# CLEARGIVE_WORKERS defaults to 2; override via environment for production.
# gunicorn_config.py reads this variable and sets the worker count dynamically.
CMD ["gunicorn", \
    "--config", "gunicorn_config.py", \
    "--bind", "0.0.0.0:5000", \
    "--timeout", "120", \
    "--access-logfile", "-", \
    "--error-logfile", "-", \
    "app:app"]