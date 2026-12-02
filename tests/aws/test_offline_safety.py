"""Checks that the offline environment does not use real credentials or sockets."""

import socket
from pathlib import Path

import boto3
import pytest
from botocore.exceptions import HTTPClientError

pytestmark = pytest.mark.api
pytest_plugins = ["pytester"]


def test_uses_dummy_credentials_and_region() -> None:
    session = boto3.Session()
    credentials = session.get_credentials()
    assert credentials is not None
    assert credentials.access_key == "testing"
    assert credentials.secret_key == "testing"
    assert credentials.token == "testing"
    assert session.region_name == "us-east-1"


def test_unmocked_sdk_request_is_blocked() -> None:
    client = boto3.client("s3", region_name="us-east-1")
    with pytest.raises(HTTPClientError, match="Network access is forbidden"):
        client.list_buckets()


def test_socket_calls_are_blocked() -> None:
    with pytest.raises(RuntimeError, match="Network access is forbidden"):
        socket.getaddrinfo("example.invalid", 443)
    with socket.socket() as sock:
        with pytest.raises(RuntimeError, match="Network access is forbidden"):
            sock.connect(("127.0.0.1", 443))


def test_inherited_aws_settings_are_isolated(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "inherited-sentinel")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "inherited-sentinel")
    monkeypatch.setenv("AWS_PROFILE", "inherited-profile")
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://example.invalid")
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    pytester.makeini("[pytest]\naddopts = -q\n")
    pytester.makeconftest((Path(__file__).parent / "conftest.py").read_text(encoding="utf-8"))
    pytester.makepyfile(
        """
        import boto3
        import os

        def test_environment():
            session = boto3.Session()
            credentials = session.get_credentials()
            assert credentials.access_key == "testing"
            assert credentials.secret_key == "testing"
            assert session.region_name == "us-east-1"
            assert "AWS_PROFILE" not in os.environ
            assert "AWS_ENDPOINT_URL_S3" not in os.environ
        """
    )
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=1)
