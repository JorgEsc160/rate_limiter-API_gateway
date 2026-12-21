import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import main


async def never_rate_limited(redis_client, client_id):
    return None


class RepeatedHeadersTest(unittest.TestCase):
    """Repeated headers must pass through the gateway as separate headers."""

    def setUp(self):
        self.backend_request_headers = []

        # The rate limiter is replaced so the test does not need Redis.
        rate_limit_patch = patch("main.check_rate_limit", never_rate_limited)
        rate_limit_patch.start()
        self.addCleanup(rate_limit_patch.stop)

        self.client = TestClient(main.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

        # Replace the real HTTP client with a fake backend.
        # The lifespan closes whatever client is stored here on shutdown.
        self.client.portal.call(main.app.state.http_client.aclose)
        main.app.state.http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self.fake_backend)
        )

    def fake_backend(self, request: httpx.Request) -> httpx.Response:
        self.backend_request_headers = request.headers.multi_items()
        return httpx.Response(
            200,
            headers=[("Set-Cookie", "a=1"), ("Set-Cookie", "b=2")],
            content=b"ok",
        )

    def test_repeated_response_headers_reach_client(self):
        response = self.client.get("/users/1")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get_list("set-cookie"), ["a=1", "b=2"])
        self.assertEqual(response.headers.get_list("content-length"), ["2"])

    def test_repeated_request_headers_reach_backend(self):
        self.client.get("/users/1", headers=[("X-Test", "one"), ("X-Test", "two")])

        values = [value for name, value in self.backend_request_headers if name == "x-test"]
        self.assertEqual(values, ["one", "two"])


if __name__ == "__main__":
    unittest.main()
