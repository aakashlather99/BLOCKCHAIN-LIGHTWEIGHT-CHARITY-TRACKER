"""
ClearGive — gunicorn_config.py

Reads CLEARGIVE_WORKERS from the environment (default 2) so the Dockerfile CMD
is fully worker-agnostic. Set CLEARGIVE_WORKERS=4 for a quad-core host, or
leave unset for safe single-socket deployments.

NOTE: If you increase worker count beyond 1, ensure that the Redis-backed
NonceStore is configured (REDIS_URL env var) so nonce replay prevention and
rate limiting remain consistent across all workers. SQLite nonce store only
prevents replays within a single worker process.
"""

import os

# Number of Gunicorn worker processes.
workers = int(os.getenv("CLEARGIVE_WORKERS", "2"))

# Worker class: sync (default) is fine for I/O-bound Flask apps at moderate scale.
# Switch to "gevent" or "gthread" for higher concurrency if needed.
worker_class = os.getenv("GUNICORN_WORKER_CLASS", "sync")

# Maximum number of simultaneous connections per worker.
worker_connections = 1000

# Restart workers after this many requests to reclaim memory (avoids slow leaks).
max_requests = 1000
max_requests_jitter = 50   # randomised to prevent thundering-herd restarts

# Request timeout in seconds.
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))

# Pre-load the application before forking workers (reduces per-worker startup time,
# but means the blockchain is loaded once per master process — safe for read-heavy loads).
preload_app = os.getenv("GUNICORN_PRELOAD", "false").lower() == "true"

# Bind address (overridden by CMD --bind flag; kept here as documentation).
bind = f"0.0.0.0:{os.getenv('PORT', '5000')}"

# Logging
loglevel    = os.getenv("GUNICORN_LOG_LEVEL", "info")
accesslog   = "-"   # stdout
errorlog    = "-"   # stderr