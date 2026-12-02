"""Ensure provider verification cannot pass without the complete consumer contract."""

import json
from pathlib import Path

import pytest

from tests.contract import test_user_provider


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
