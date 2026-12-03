"""Ensure provider verification cannot pass without the complete consumer contract."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from pact import Pact

from tests.contract import test_user_consumer, test_user_provider


def test_consumer_pact_copy_uses_generated_filename(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(test_user_consumer, "PACT_DIR", tmp_path)
    original_copy = test_user_consumer.shutil.copy2

    def copy_case_sensitive(src: Path, dst: Path) -> Path:
        assert src.name in [entry.name for entry in src.parent.iterdir()]
        return original_copy(src, dst)

    monkeypatch.setattr(test_user_consumer.shutil, "copy2", copy_case_sensitive)
    collection = test_user_consumer.pact_collection.__wrapped__(tmp_path_factory)
    pacts = next(collection)
    pact = Pact("MyApp", "ReqRes").with_specification("V3")
    pact.upon_receiving("a request").with_request("GET", "/").will_respond_with(200)
    pacts.append(pact)
    with pytest.raises(StopIteration):
        next(collection)
    assert (tmp_path / "myapp-reqres.json").is_file()


def test_missing_contract_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_user_provider, "PACT_FILE", tmp_path / "missing.json")
    with pytest.raises(AssertionError, match="Run consumer tests first"):
        test_user_provider.TestUserProviderVerification().test_provider_satisfies_consumer_pact()


def test_incomplete_contract_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "partial.json"
    path.write_text(json.dumps({"interactions": []}), encoding="utf-8")
    monkeypatch.setattr(test_user_provider, "PACT_FILE", path)
    with pytest.raises(AssertionError, match="Pact is incomplete"):
        test_user_provider.TestUserProviderVerification().test_provider_satisfies_consumer_pact()


@pytest.mark.parametrize("valid", [True, False])
def test_generated_contract_verifies_against_local_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, valid: bool
) -> None:
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PACT_DIR"] = str(tmp_path)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(root / "tests" / "contract" / "test_user_consumer.py"),
            "-o",
            "addopts=-q",
        ],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    calls: list[tuple[str, str]] = []

    class Provider(BaseHTTPRequestHandler):
        def respond(self, status: int, data: dict | None = None) -> None:
            calls.append((self.command, self.path))
            self.send_response(status)
            if data is not None:
                body = json.dumps(data).encode()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
            else:
                body = b""
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/api/users/1":
                self.respond(
                    200,
                    {
                        "data": {
                            "id": "wrong-type" if not valid else 7,
                            "email": "user@example.test",
                            "first_name": "A",
                            "last_name": "B",
                            "avatar": "https://example.test/avatar",
                        }
                    },
                )
            else:
                self.respond(404, {})

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            self.respond(201, {"id": "1", "name": "Name", "job": "Job", "createdAt": "now"})

        def do_DELETE(self) -> None:
            self.respond(204)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    monkeypatch.setattr(test_user_provider, "PACT_FILE", tmp_path / "myapp-reqres.json")
    monkeypatch.setattr(
        test_user_provider, "PROVIDER_BASE_URL", f"http://127.0.0.1:{server.server_port}"
    )
    try:
        if valid:
            test_user_provider.TestUserProviderVerification().test_provider_satisfies_consumer_pact()
            assert set(calls) == {
                ("GET", "/api/users/1"),
                ("GET", "/api/users/9999"),
                ("POST", "/api/users"),
                ("DELETE", "/api/users/2"),
            }
        else:
            with pytest.raises(RuntimeError, match="verif"):
                test_user_provider.TestUserProviderVerification().test_provider_satisfies_consumer_pact()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
