import redis.asyncio as redis

import config


async def check_rate_limit(redis_client: redis.Redis, client_id: str) -> int | None:
    """Count one request for the client using a fixed window.

    Returns None if the request is allowed, or the number of seconds
    the client must wait if it is over the limit.
    """
    key = f"rate_limit:{client_id}"

    # The first request of a window creates the key together with its expiry
    # (SET with NX does nothing if the key exists). INCR keeps that expiry.
    # The transaction runs all three commands or none, so a key can never
    # be left without an expiry.
    async with redis_client.pipeline(transaction=True) as pipe:
        pipe.set(key, 0, ex=config.RATE_LIMIT_WINDOW_SECONDS, nx=True)
        pipe.incr(key)
        pipe.ttl(key)
        _, request_count, seconds_left = await pipe.execute()

    if request_count > config.RATE_LIMIT_REQUESTS:
        return max(seconds_left, 1)
    return None
