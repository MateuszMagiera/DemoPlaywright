"""Tests for Slack webhook URL validation and failure reporting."""

import logging
import urllib.error

import pytest

from src.utils.notifier import SlackNotifier


@pytest.mark.parametrize("url", ["http://example.test/hook", "file:///tmp/hook", "https:///hook"])
def test_rejects_non_https_or_invalid_webhook(url: str) -> None:
    with pytest.raises(ValueError, match="absolute HTTPS"):
        SlackNotifier(url).send("hello")


def test_network_failure_is_reported_without_webhook(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(*args, **kwargs):
        raise urllib.error.URLError("connection failed")

    monkeypatch.setattr("urllib.request.urlopen", fail)
    with caplog.at_level(logging.WARNING):
        assert not SlackNotifier("https://example.test/secret").send("hello")
    assert "Could not send Slack notification" in caplog.text
    assert "secret" not in caplog.text
