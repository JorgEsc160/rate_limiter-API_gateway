import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import main


async def never_rate_limited(redis_client, client_id):
    return None


class ForwardingTest(unittest.TestCase):
    """Requests and responses must pass through the gateway unchanged."""

    def setUp(self):
        self.backend_request = None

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


if __name__ == "__main__":
    unittest.main()
