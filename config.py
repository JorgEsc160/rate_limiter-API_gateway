# Gateway settings. Edit these values to change the gateway's behavior.

REDIS_URL = "redis://localhost:6379/0"

# Seconds to wait for Redis to connect or answer. If it takes longer,
# Redis is treated as unavailable and the request is not rate limited.
REDIS_TIMEOUT_SECONDS = 0.5

# Each client may send this many requests per window.
RATE_LIMIT_REQUESTS = 10
RATE_LIMIT_WINDOW_SECONDS = 60

# Maps the first part of the URL path to a backend service.
# Example: GET /users/42 is forwarded to http://localhost:8001/42
SERVICES = {
    "users": "http://localhost:8001",
}

# Seconds to wait for a backend service before giving up.
UPSTREAM_TIMEOUT_SECONDS = 10.0
