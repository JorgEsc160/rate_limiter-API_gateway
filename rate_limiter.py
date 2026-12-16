import redis.asyncio as redis

import config


async def check_rate_limit(redis_client: redis.Redis, client_id: str) -> int | None:
    """Count one request for the client using a fixed window.

    Returns None if the request is allowed, or the number of seconds
    the client must wait if it is over the limit.
    """
    key = f"rate_limit:{client_id}"

    # INCR creates the key at 1 if it does not exist yet.
    # Both commands run together, so the count and TTL are consistent.
    async with redis_client.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.ttl(key)
        request_count, seconds_left = await pipe.execute()

    # A TTL of -1 means the key has no expiry: this is the first request
    # of a new window, so start the window now.
    if seconds_left == -1:
        await redis_client.expire(key, config.RATE_LIMIT_WINDOW_SECONDS)
        seconds_left = config.RATE_LIMIT_WINDOW_SECONDS

    if request_count > config.RATE_LIMIT_REQUESTS:
        return max(seconds_left, 1)
    return None
