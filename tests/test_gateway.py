import socket
import time
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import main


async def never_rate_limited(redis_client, client_id):
    return None


def start_gateway(test: unittest.TestCase, fake_backend) -> TestClient:
    """Start the gateway with its HTTP client replaced by a fake backend."""
    client = TestClient(main.app)
    client.__enter__()
    test.addCleanup(client.__exit__, None, None, None)

    # The lifespan closes whatever client is stored here on shutdown.
    client.portal.call(main.app.state.http_client.aclose)
    main.app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(fake_backend))
    return client


class ForwardingTest(unittest.TestCase):
    """Requests and responses must pass through the gateway unchanged."""

    def setUp(self):
        self.backend_request = None

        # The rate limiter is replaced so the test does not need Redis.
        rate_limit_patch = patch("main.check_rate_limit", never_rate_limited)
        rate_limit_patch.start()
        self.addCleanup(rate_limit_patch.stop)

        self.client = start_gateway(self, self.fake_backend)

    def fake_backend(self, request: httpx.Request) -> httpx.Response:
        self.backend_request = request
        return httpx.Response(
            200,
            headers=[("Set-Cookie", "a=1"), ("Set-Cookie", "b=2")],
            content=b"ok",
        )

    # Repeated headers

    def test_repeated_response_headers_reach_client(self):
        response = self.client.get("/users/1")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get_list("set-cookie"), ["a=1", "b=2"])
        self.assertEqual(response.headers.get_list("content-length"), ["2"])

    def test_repeated_request_headers_reach_backend(self):
        self.client.get("/users/1", headers=[("X-Test", "one"), ("X-Test", "two")])

        values = self.backend_request.headers.get_list("x-test")
        self.assertEqual(values, ["one", "two"])

    # Path encoding

    def test_encoded_question_mark_stays_in_path(self):
        self.client.get("/users/1%3Fadmin=true")

        self.assertEqual(self.backend_request.url.raw_path, b"/1%3Fadmin=true")
        self.assertEqual(self.backend_request.url.query, b"")

    def test_encoded_slash_is_not_decoded(self):
        self.client.get("/users/..%2F..%2Fadmin")

        self.assertEqual(self.backend_request.url.raw_path, b"/..%2F..%2Fadmin")

    def test_real_query_string_is_forwarded(self):
        self.client.get("/users/1?page=2")

        self.assertEqual(self.backend_request.url.raw_path, b"/1?page=2")

    def test_service_root_paths(self):
        self.client.get("/users")
        self.assertEqual(self.backend_request.url.raw_path, b"/")

        self.client.get("/users/")
        self.assertEqual(self.backend_request.url.raw_path, b"/")


class HangingRedisTest(unittest.TestCase):
    """A Redis that never answers must not block requests."""

    def setUp(self):
        # A socket that listens but never accepts: the operating system
        # completes the connection, but no reply is ever sent.
        self.silent_redis = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(self.silent_redis.close)
        port = self.silent_redis.getsockname()[1]

        # The lifespan reads these values when the gateway starts.
        for name, value in [
            ("REDIS_URL", f"redis://127.0.0.1:{port}/0"),
            ("REDIS_TIMEOUT_SECONDS", 0.2),
        ]:
            config_patch = patch(f"config.{name}", value)
            config_patch.start()
            self.addCleanup(config_patch.stop)

        self.client = start_gateway(self, lambda request: httpx.Response(200, content=b"ok"))

    def test_request_is_forwarded_after_redis_timeout(self):
        start = time.monotonic()
        with self.assertLogs("gateway", level="ERROR") as logs:
            response = self.client.get("/users/1")
        elapsed = time.monotonic() - start

        self.assertEqual(response.status_code, 200)
        self.assertLess(elapsed, 2)
        self.assertIn("Rate limiting skipped", logs.output[0])


if __name__ == "__main__":
    unittest.main()
