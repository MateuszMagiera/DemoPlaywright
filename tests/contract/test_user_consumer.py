"""Consumer-side Pact contract tests for the ReqRes User API."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
import requests
from pact import Pact, match

PACT_DIR = Path(os.environ.get("PACT_DIR", Path(__file__).parents[2] / "pacts"))


@pytest.fixture(scope="module")
def pact_collection(tmp_path_factory: pytest.TempPathFactory) -> Iterator[list[Pact]]:
    """Write all interactions from this run into a fresh combined pact."""
    pacts: list[Pact] = []
    pact_dir = tmp_path_factory.mktemp("pacts")
    yield pacts
    for pact in pacts:
        pact.write_file(pact_dir)
    if pacts:
        PACT_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pact_dir / "MyApp-ReqRes.json", PACT_DIR / "myapp-reqres.json")


@pytest.fixture
def pact(pact_collection: list[Pact]) -> Pact:
    pact = Pact("MyApp", "ReqRes").with_specification("V3")
    pact_collection.append(pact)
    return pact


@pytest.mark.api
@pytest.mark.contract
class TestUserConsumerPact:
    """Consumer contracts describing what MyApp expects from ReqRes."""

    def test_get_existing_user(self, pact: Pact) -> None:
        expected_user = {
            "data": match.type(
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
            pact.upon_receiving("a GET request for user 1")
            .given("user 1 exists")
            .with_request("GET", "/api/users/1")
            .will_respond_with(200)
            .with_body(expected_user, content_type="application/json")
        )
        with pact.serve() as server:
            response = requests.get(f"{server.url}/api/users/1", timeout=5)
        assert response.status_code == 200
        assert response.json()["data"]["id"] == 1

    def test_get_missing_user(self, pact: Pact) -> None:
        (
            pact.upon_receiving("a GET request for non-existent user")
            .given("user 9999 does not exist")
            .with_request("GET", "/api/users/9999")
            .will_respond_with(404)
            .with_body({}, content_type="application/json")
        )
        with pact.serve() as server:
            response = requests.get(f"{server.url}/api/users/9999", timeout=5)
        assert response.status_code == 404

    def test_create_user(self, pact: Pact) -> None:
        request_body = {"name": "Contract Tester", "job": "QA"}
        expected_response = {
            "id": match.type("123"),
            "name": match.type("Contract Tester"),
            "job": match.type("QA"),
            "createdAt": match.type("2024-01-01T00:00:00.000Z"),
        }
        (
            pact.upon_receiving("a POST request to /users")
            .given("a request to create a new user")
            .with_request("POST", "/api/users")
            .with_header("Content-Type", "application/json")
            .with_body(request_body, content_type="application/json")
            .will_respond_with(201)
            .with_body(expected_response, content_type="application/json")
        )
        with pact.serve() as server:
            response = requests.post(
                f"{server.url}/api/users",
                json=request_body,
                headers={"Content-Type": "application/json"},
                timeout=5,
            )
        assert response.status_code == 201
        assert "id" in response.json()
        assert "createdAt" in response.json()

    def test_delete_user(self, pact: Pact) -> None:
        (
            pact.upon_receiving("a DELETE request for user 2")
            .given("user 2 exists")
            .with_request("DELETE", "/api/users/2")
            .will_respond_with(204)
        )
        with pact.serve() as server:
            response = requests.delete(f"{server.url}/api/users/2", timeout=5)
        assert response.status_code == 204
