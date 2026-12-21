import logging
from contextlib import asynccontextmanager

import httpx
import redis.asyncio as redis
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

import config
from rate_limiter import check_rate_limit

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("gateway")

# Headers that describe a single connection and must not be passed along.
# Content-Length and Content-Encoding are recalculated for the new response,
# because httpx already decompresses the backend's body.
EXCLUDED_HEADERS = {
    "host",
    "connection",
    "keep-alive",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "content-encoding",
}

ALL_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create shared clients once, so connections are reused between requests.
    # Without timeouts, a Redis that hangs would block every request.
    app.state.redis = redis.from_url(
        config.REDIS_URL,
        socket_connect_timeout=config.REDIS_TIMEOUT_SECONDS,
        socket_timeout=config.REDIS_TIMEOUT_SECONDS,
    )
    app.state.http_client = httpx.AsyncClient(timeout=config.UPSTREAM_TIMEOUT_SECONDS)
    yield
    await app.state.http_client.aclose()
    await app.state.redis.aclose()


app = FastAPI(title="API Gateway", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


def filter_headers(header_pairs) -> list[tuple[str, str]]:
    # A list of pairs (not a dict) keeps repeated headers such as Set-Cookie separate.
    return [
        (name, value)
        for name, value in header_pairs
        if name.lower() not in EXCLUDED_HEADERS
    ]


def get_upstream_path(request: Request) -> str:
    # Use the raw path, still percent-encoded as the client sent it. The decoded
    # path would turn %3F into "?" (a fake query string) and %2F into "/".
    # Example: b"/users/1%3Fadmin=true" -> "1%3Fadmin=true"
    raw_path = request.scope["raw_path"].decode("ascii")
    parts = raw_path.split("/", 2)
    return parts[2] if len(parts) == 3 else ""


async def forward_request(request: Request, base_url: str) -> Response:
    url = f"{base_url}/{get_upstream_path(request)}"
    if request.url.query:
        url += f"?{request.url.query}"

    try:
        upstream_response = await request.app.state.http_client.request(
            method=request.method,
            url=url,
            headers=filter_headers(request.headers.items()),
            content=await request.body(),
        )
    except httpx.RequestError as error:
        logger.error("Could not reach %s: %s", url, error)
        return JSONResponse(status_code=502, content={"detail": "Backend service unavailable"})

    response = Response(
        content=upstream_response.content,
        status_code=upstream_response.status_code,
    )
    # Response(headers=...) only accepts a dict, so add headers one by one.
    # multi_items() is needed because items() on httpx headers joins repeats with commas.
    for name, value in filter_headers(upstream_response.headers.multi_items()):
        response.headers.append(name, value)
    return response


@app.api_route("/{service}", methods=ALL_METHODS)
@app.api_route("/{service}/{path:path}", methods=ALL_METHODS)
async def gateway(service: str, request: Request) -> Response:
    base_url = config.SERVICES.get(service)
    if base_url is None:
        return JSONResponse(status_code=404, content={"detail": f"Unknown service '{service}'"})

    client_id = request.client.host if request.client else "unknown"

    # If Redis is down, let the request through instead of blocking all traffic.
    try:
        retry_after = await check_rate_limit(request.app.state.redis, client_id)
    except redis.RedisError as error:
        logger.error("Rate limiting skipped, Redis is unavailable: %s", error)
        retry_after = None

    if retry_after is not None:
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests"},
            headers={"Retry-After": str(retry_after)},
        )

    return await forward_request(request, base_url)
