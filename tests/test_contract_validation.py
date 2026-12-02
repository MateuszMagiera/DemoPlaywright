"""Ensure provider verification cannot pass without the complete consumer contract."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from tests.contract import test_user_consumer, test_user_provider


@pytest.mark.parametrize("fails", [False, True])
def test_pact_server_starts_from_install_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fails: bool
) -> None:
    service_dir = tmp_path / "pact-bin"
    service_dir.mkdir()
    monkeypatch.setattr(test_user_consumer, "MOCK_SERVICE_PATH", str(service_dir / "service"))
    original_directory = Path.cwd()
    pact = Mock()

    def start_service() -> None:
        assert Path.cwd() == service_dir
        if fails:
            raise RuntimeError("startup failed")

    pact.start_service.side_effect = start_service
    if fails:
        with pytest.raises(RuntimeError, match="startup failed"):
            test_user_consumer.start_pact_service(pact)
    else:
        test_user_consumer.start_pact_service(pact)

    pact.start_service.assert_called_once_with()
    assert Path.cwd() == original_directory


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
