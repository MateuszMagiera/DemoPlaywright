"""Small AWS integration examples; callers provide configured SDK objects."""

from __future__ import annotations

from typing import Any


def store_object(s3: Any, bucket: str, key: str, content: bytes) -> None:
    """Store bytes in an S3 object."""
    s3.put_object(Bucket=bucket, Key=key, Body=content)


def read_object(s3: Any, bucket: str, key: str) -> bytes:
    """Read an S3 object and close its streaming body."""
    with s3.get_object(Bucket=bucket, Key=key)["Body"] as body:
        return body.read()


def send_message(sqs: Any, queue_url: str, body: str) -> None:
    """Send a message to an SQS queue."""
    sqs.send_message(QueueUrl=queue_url, MessageBody=body)


def receive_message(sqs: Any, queue_url: str) -> tuple[str, str] | None:
    """Receive one message and return its body and receipt handle, if present."""
    messages = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=1).get("Messages", [])
    if not messages:
        return None
    return messages[0]["Body"], messages[0]["ReceiptHandle"]


def delete_message(sqs: Any, queue_url: str, receipt_handle: str) -> None:
    """Delete a previously received message."""
    sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt_handle)


def save_item(table: Any, item_id: str, value: str) -> None:
    """Save an item in a DynamoDB table."""
    table.put_item(Item={"id": item_id, "value": value})


def read_item(table: Any, item_id: str) -> dict[str, Any] | None:
    """Return a stored item, or None when its key does not exist."""
    return table.get_item(Key={"id": item_id}).get("Item")
