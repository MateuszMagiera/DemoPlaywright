"""Examples of exercising AWS integrations without an AWS account."""

from typing import Any

import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber

from src.aws_examples import (
    delete_message,
    read_item,
    read_object,
    receive_message,
    save_item,
    send_message,
    store_object,
)

pytestmark = pytest.mark.api
BUCKET = "example-test-bucket"


def test_s3_put_and_get(s3: Any) -> None:
    store_object(s3, BUCKET, "example.txt", b"hello")
    assert read_object(s3, BUCKET, "example.txt") == b"hello"


def test_s3_starts_empty(s3: Any) -> None:
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)


def test_sqs_send_receive_delete(sqs: tuple[Any, str]) -> None:
    client, queue_url = sqs
    assert receive_message(client, queue_url) is None
    send_message(client, queue_url, "hello")
    received = receive_message(client, queue_url)
    assert received is not None
    body, receipt = received
    assert body == "hello"
    delete_message(client, queue_url, receipt)
    assert receive_message(client, queue_url) is None


def test_sqs_starts_empty(sqs: tuple[Any, str]) -> None:
    client, queue_url = sqs
    assert receive_message(client, queue_url) is None


def test_dynamodb_put_and_get(table: Any) -> None:
    assert read_item(table, "item-1") is None
    save_item(table, "item-1", "hello")
    assert read_item(table, "item-1") == {"id": "item-1", "value": "hello"}


def test_dynamodb_starts_empty(table: Any) -> None:
    assert read_item(table, "item-1") is None


@pytest.mark.parametrize("iteration", [1, 2])
def test_resource_state_is_isolated(
    s3: Any, sqs: tuple[Any, str], table: Any, iteration: int
) -> None:
    client, queue_url = sqs
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)
    assert receive_message(client, queue_url) is None
    assert read_item(table, "shared-key") is None
    store_object(s3, BUCKET, "shared-key", str(iteration).encode())
    send_message(client, queue_url, str(iteration))
    save_item(table, "shared-key", str(iteration))


def test_s3_error_propagates(s3: Any) -> None:
    with Stubber(s3) as stubber:
        stubber.add_client_error(
            "put_object",
            service_error_code="AccessDenied",
            http_status_code=403,
            expected_params={"Bucket": BUCKET, "Key": "example.txt", "Body": b"hello"},
        )
        with pytest.raises(ClientError, match="AccessDenied"):
            store_object(s3, BUCKET, "example.txt", b"hello")
        stubber.assert_no_pending_responses()


def test_sqs_error_propagates(sqs: tuple[Any, str]) -> None:
    client, queue_url = sqs
    with Stubber(client) as stubber:
        stubber.add_client_error(
            "send_message",
            service_error_code="QueueDoesNotExist",
            expected_params={"QueueUrl": queue_url, "MessageBody": "hello"},
        )
        with pytest.raises(ClientError, match="QueueDoesNotExist"):
            send_message(client, queue_url, "hello")
        stubber.assert_no_pending_responses()


def test_dynamodb_error_propagates(table: Any) -> None:
    with Stubber(table.meta.client) as stubber:
        stubber.add_client_error(
            "put_item",
            service_error_code="ResourceNotFoundException",
            expected_params={
                "TableName": "example-test-table",
                "Item": {"id": "item-1", "value": "hello"},
            },
        )
        with pytest.raises(ClientError, match="ResourceNotFoundException"):
            save_item(table, "item-1", "hello")
        stubber.assert_no_pending_responses()
