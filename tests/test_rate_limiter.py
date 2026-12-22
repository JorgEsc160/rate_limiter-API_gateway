import asyncio
import unittest
from unittest.mock import patch

import fakeredis

import config
from rate_limiter import check_rate_limit


class RateLimiterTest(unittest.IsolatedAsyncioTestCase):
    """Fixed-window counting, using an in-memory Redis."""

    async def asyncSetUp(self):
        self.redis = fakeredis.FakeAsyncRedis()
        self.addAsyncCleanup(self.redis.aclose)

    async def send_requests(self, count: int, client_id: str = "1.2.3.4") -> list[int | None]:
        return [await check_rate_limit(self.redis, client_id) for _ in range(count)]

    async def test_key_has_expiry_after_first_request(self):
        await self.send_requests(1)

        seconds_left = await self.redis.ttl("rate_limit:1.2.3.4")
        self.assertGreater(seconds_left, 0)
        self.assertLessEqual(seconds_left, config.RATE_LIMIT_WINDOW_SECONDS)

    async def test_requests_up_to_the_limit_are_allowed(self):
        results = await self.send_requests(config.RATE_LIMIT_REQUESTS)

        self.assertEqual(results, [None] * config.RATE_LIMIT_REQUESTS)

    async def test_request_over_the_limit_gets_retry_time(self):
        results = await self.send_requests(config.RATE_LIMIT_REQUESTS + 1)

        retry_after = results[-1]
        self.assertIsNotNone(retry_after)
        self.assertGreater(retry_after, 0)
        self.assertLessEqual(retry_after, config.RATE_LIMIT_WINDOW_SECONDS)

    async def test_clients_are_counted_separately(self):
        await self.send_requests(config.RATE_LIMIT_REQUESTS + 1, client_id="1.1.1.1")

        self.assertIsNone(await check_rate_limit(self.redis, "2.2.2.2"))

    async def test_new_window_starts_after_expiry(self):
        with patch("config.RATE_LIMIT_WINDOW_SECONDS", 1):
            await self.send_requests(config.RATE_LIMIT_REQUESTS + 1)
            await asyncio.sleep(1.1)

            self.assertIsNone(await check_rate_limit(self.redis, "1.2.3.4"))


if __name__ == "__main__":
    unittest.main()
