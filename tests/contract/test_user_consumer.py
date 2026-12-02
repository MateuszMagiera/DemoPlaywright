"""Consumer-side Pact contract tests for ReqRes User API.

Defines what our "MyApp" consumer expects from the "ReqRes" provider.
Generated pact files are saved to the pacts/ directory.
"""

from __future__ import annotations

import os
import shutil
import socket
from pathlib import Path

import pytest
import requests
from pact import Consumer, Like, Pact, Provider  # type: ignore[import]
from pact.pact import MOCK_SERVICE_PATH  # type: ignore[import]

PACT_DIR = Path(os.environ.get("PACT_DIR", Path(__file__).parents[2] / "pacts"))


def start_pact_service(pact: Pact) -> None:
    """Start the bundled Ruby service from the same drive as its installation."""
    original_directory = Path.cwd()
    try:
        os.chdir(Path(MOCK_SERVICE_PATH).resolve().parent)
        pact.start_service()
    finally:
        os.chdir(original_directory)


@pytest.fixture(scope="module")
def pact(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    """Create and manage the Pact consumer/provider pair."""
    pact_dir = tmp_path_factory.mktemp("pacts")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    pact = Consumer("MyApp").has_pact_with(
        Provider("ReqRes"),
        host_name="127.0.0.1",
        port=port,
        log_dir=str(pact_dir),
        pact_dir=str(pact_dir),
    )
    start_pact_service(pact)
    yield pact, f"http://127.0.0.1:{port}"
    pact.stop_service()
    PACT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pact_dir / "myapp-reqres.json", PACT_DIR / "myapp-reqres.json")


@pytest.mark.api
@pytest.mark.contract
class TestUserConsumerPact:
    """Consumer contracts — what MyApp expects from the ReqRes provider."""

    def test_get_existing_user(self, pact) -> None:  # type: ignore[no-untyped-def]
        """GET /users/1 returns a user object with required fields."""
        pact, url = pact
        expected_user = {
            "data": Like(
                {
                    "id": 1,
                    "email": "george.bluth@reqres.in",
                    "first_name": "George",
                    "last_name": "Bluth",
                    "avatar": "https://reqres.in/img/faces/1-image.jpg",
                }
            )
        }

        (
            pact.given("user 1 exists")
            .upon_receiving("a GET request for user 1")
            .with_request(method="GET", path="/api/users/1")
            .will_respond_with(status=200, body=expected_user)
        )

        with pact:
            response = requests.get(f"{url}/api/users/1", timeout=5)

        assert response.status_code == 200
        body = response.json()
        assert "data" in body
        assert body["data"]["id"] == 1

    def test_get_missing_user(self, pact) -> None:  # type: ignore[no-untyped-def]
        """GET /users/9999 returns 404 for a non-existent user."""
        pact, url = pact
        (
            pact.given("user 9999 does not exist")
            .upon_receiving("a GET request for non-existent user")
            .with_request(method="GET", path="/api/users/9999")
            .will_respond_with(status=404, body={})
        )

        with pact:
            response = requests.get(f"{url}/api/users/9999", timeout=5)

        assert response.status_code == 404

    def test_create_user(self, pact) -> None:  # type: ignore[no-untyped-def]
        """POST /users creates a new user and returns 201 with id and createdAt."""
        pact, url = pact
        request_body = {"name": "Contract Tester", "job": "QA"}
        expected_response = {
            "id": Like("123"),
            "name": Like("Contract Tester"),
            "job": Like("QA"),
            "createdAt": Like("2024-01-01T00:00:00.000Z"),
        }

        (
            pact.given("a request to create a new user")
            .upon_receiving("a POST request to /users")
            .with_request(
                method="POST",
                path="/api/users",
                body=request_body,
                headers={"Content-Type": "application/json"},
            )
            .will_respond_with(status=201, body=expected_response)
        )

        with pact:
            response = requests.post(
                f"{url}/api/users",
                json=request_body,
                headers={"Content-Type": "application/json"},
                timeout=5,
            )

        assert response.status_code == 201
        body = response.json()
        assert "id" in body
        assert "createdAt" in body

    def test_delete_user(self, pact) -> None:  # type: ignore[no-untyped-def]
        """DELETE /users/2 returns 204 No Content."""
        pact, url = pact
        (
            pact.given("user 2 exists")
            .upon_receiving("a DELETE request for user 2")
            .with_request(method="DELETE", path="/api/users/2")
            .will_respond_with(status=204)
        )

        with pact:
            response = requests.delete(f"{url}/api/users/2", timeout=5)

        assert response.status_code == 204
