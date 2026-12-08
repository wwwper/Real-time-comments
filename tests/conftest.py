import os
from contextlib import contextmanager
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest


@pytest.fixture(scope="session")
def server():
    url = os.environ.get("WALL_TEST_ORIGIN")
    if not url:
        pytest.skip("Set WALL_TEST_ORIGIN to an isolated, migrated test instance.")
    parsed = urlsplit(url)
    assert parsed.hostname in {"127.0.0.1", "localhost"}, "Use an isolated local instance."
    return url.rstrip("/")


@pytest.fixture(scope="session")
def passwords():
    return {
        "alice": os.environ.get("WALL_TEST_ALICE_PASSWORD", "local-alice-test-42"),
        "bob": os.environ.get("WALL_TEST_BOB_PASSWORD", "local-bob-test-42"),
    }


@pytest.fixture
def account(server, passwords):
    @contextmanager
    def login(username):
        with httpx.Client(base_url=server, headers={"Origin": server}, trust_env=False) as client:
            response = client.post(
                "/api/session", json={"username": username, "password": passwords[username]}
            )
            assert response.status_code == 200, response.text
            client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
            yield client

    return login


def write(client, method, path, data, key=None):
    return client.request(method, path, json=data, headers={"Idempotency-Key": key or uuid4().hex})
