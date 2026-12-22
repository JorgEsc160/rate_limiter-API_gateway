# Rate Limiter and API Gateway

A minimal API gateway built with FastAPI. It forwards requests to backend
services and limits how many requests each client can send, using Redis
to keep the counts.

## How it works

```
client ──► gateway (:8000) ──► backend service (e.g. :8001)
               │
               └── Redis: request count per client
```

1. A request such as `GET /users/1` arrives at the gateway.
2. The gateway counts the request for the client's IP address in Redis.
3. If the client is over the limit, the gateway answers `429 Too Many Requests`
   with a `Retry-After` header.
4. Otherwise it forwards the request to the `users` service as `GET /1`
   and returns the service's response.

Rate limiting uses a **fixed window**: each client gets `RATE_LIMIT_REQUESTS`
requests per `RATE_LIMIT_WINDOW_SECONDS`. If Redis is unavailable, or does not
answer within `REDIS_TIMEOUT_SECONDS`, the gateway logs an error and lets
requests through without limiting them.

## Project structure

| File | Purpose |
|---|---|
| `main.py` | Gateway app: routing, rate limit check, request forwarding |
| `rate_limiter.py` | Fixed-window rate limiting with Redis |
| `config.py` | Services, limits and Redis address |
| `mock_service.py` | Small backend service for local testing |
| `tests/` | Automated tests |

## Setup

Requires Python 3.10+ and a running Redis server.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Redis does not run natively on Windows. The simplest option is WSL.
If WSL is not set up yet, run `wsl --install` in an administrator terminal
and restart. Then, inside WSL:

```bash
sudo apt update
sudo apt install redis-server
redis-server
```

## Running

Start each command in its own terminal, with the virtual environment active:

```powershell
uvicorn mock_service:app --port 8001   # backend service
uvicorn main:app --port 8000           # gateway
```

## Trying it out

```powershell
curl http://localhost:8000/health
curl http://localhost:8000/users/
curl http://localhost:8000/users/1
```

Send more than 10 requests within a minute to see the `429` response.

## Tests

The gateway tests use a fake backend, and the rate limiter tests use an
in-memory Redis (`fakeredis`), so neither Redis nor the mock service needs
to be running. From the project root:

```powershell
python -m unittest discover tests -v
```

## Configuration

Edit `config.py`:

- `SERVICES`: maps a path prefix to a backend URL. Add entries to route more services.
- `RATE_LIMIT_REQUESTS` and `RATE_LIMIT_WINDOW_SECONDS`: the limit per client.
- `REDIS_URL`: where Redis is running.
- `REDIS_TIMEOUT_SECONDS`: how long to wait for Redis before skipping rate limiting.
- `UPSTREAM_TIMEOUT_SECONDS`: how long to wait for a backend service before answering `502`.

## Running behind a proxy

Clients are rate limited by IP address. Behind a reverse proxy or load
balancer, every request arrives from the proxy's IP, so all users would
share one limit unless the gateway reads the real client IP from the
`X-Forwarded-For` header.

uvicorn does this, but only for proxies it trusts. By default it trusts
`127.0.0.1` and `::1`, so a proxy on the same machine already works.
For a proxy on another host or network, set `FORWARDED_ALLOW_IPS` to its
IP address or network range:

```powershell
$env:FORWARDED_ALLOW_IPS = "10.0.0.5"
uvicorn main:app --port 8000
```

- Only list your own proxies. Do not use `*` unless the gateway can only be
  reached through the proxy, or any client can fake its IP with the header.
- The proxy must append the client IP to `X-Forwarded-For` instead of passing
  the client's value through unchanged. In nginx:
  `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`

## Possible next steps

- Sliding window or token bucket algorithm (fixed windows allow bursts at window edges)
- Identify clients by API key instead of IP address
- Different limits per service or per client
- `X-RateLimit-Limit` and `X-RateLimit-Remaining` response headers
- More automated tests (error handling)
- Docker Compose setup for the gateway, Redis and services
