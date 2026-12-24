"""A real S3 server in a container, for the ``docker``-marked storage tests.

The server is SeaweedFS's S3 gateway. ``docker pull minio/minio`` and its
``quay.io`` mirror answered "denied" on 2026-12-24, and SeaweedFS speaks the
S3 API the ``minio`` client calls.
"""

from __future__ import annotations

import asyncio
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from tempest_common.storage import AsyncS3Client, StorageError

IMAGE: str = "chrislusf/seaweedfs:latest"
READY_TIMEOUT_SECONDS: float = 60.0


def build_client(endpoint: str, bucket: str) -> AsyncS3Client:
    """Build a client for the server.

    Args:
        endpoint (str): The ``host:port`` yielded by :func:`s3_server`.
        bucket (str): The client's default bucket.

    Returns:
        AsyncS3Client: The client.
    """
    return AsyncS3Client(
        endpoint=endpoint,
        access_key="minioadmin",
        secret_key="minioadmin",
        default_bucket=bucket,
    )


@contextmanager
def s3_server(container: str) -> Iterator[str]:
    """Run the server in a container and yield its ``host:port``.

    Skips the test when there is no docker daemon or no image.

    Args:
        container (str): The container name; one per test module.

    Yields:
        str: The endpoint.
    """
    if shutil.which("docker") is None:
        pytest.skip("docker CLI not installed")
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        pytest.skip("docker daemon not reachable")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
    subprocess.run(["docker", "rm", "-f", container], capture_output=True)
    started = subprocess.run(
        [
            *("docker", "run", "-d", "--rm", "--name", container),
            *("-p", f"127.0.0.1:{port}:8333", IMAGE, "server", "-s3"),
        ],
        capture_output=True,
        text=True,
    )
    if started.returncode != 0:
        pytest.skip(f"could not start {IMAGE}: {started.stderr.strip()}")
    endpoint = f"127.0.0.1:{port}"
    try:
        client = build_client(endpoint, "ready")
        deadline = time.monotonic() + READY_TIMEOUT_SECONDS
        while True:
            try:
                asyncio.run(client.ensure_bucket())
                break
            except StorageError:
                if time.monotonic() > deadline:
                    pytest.fail("the S3 server never became ready")
                time.sleep(1)
        yield endpoint
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)


__all__: list[str] = ["build_client", "s3_server"]
