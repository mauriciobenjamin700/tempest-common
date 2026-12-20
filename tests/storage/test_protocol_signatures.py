"""Protocol signature parity and ``BucketCredentialLike`` mypy proof."""

from __future__ import annotations

import inspect
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from tempest_common.storage import (
    AsyncS3Client,
    DownloadableStore,
    LocalObjectStorageClient,
)

REPO_ROOT: Path = Path(__file__).resolve().parents[2]


def _methods(protocol: type[Any]) -> list[str]:
    return [
        name
        for name, member in vars(protocol).items()
        if not name.startswith("_") and callable(member)
    ]


def _parameters(owner: type[Any], name: str) -> list[inspect.Parameter]:
    return list(inspect.signature(getattr(owner, name)).parameters.values())[1:]


def _shape(parameter: inspect.Parameter) -> tuple[str, Any, Any]:
    return (parameter.name, parameter.kind, parameter.default)


@pytest.mark.parametrize("client", [AsyncS3Client, LocalObjectStorageClient])
def test_clients_match_downloadable_store_signatures(client: type[Any]) -> None:
    for name in _methods(DownloadableStore):
        assert inspect.iscoroutinefunction(getattr(client, name)) == (
            inspect.iscoroutinefunction(getattr(DownloadableStore, name))
        )
        expected = _parameters(DownloadableStore, name)
        actual = _parameters(client, name)
        expected_pos = [
            p for p in expected if p.kind is not inspect.Parameter.KEYWORD_ONLY
        ]
        actual_pos = [p for p in actual if p.kind is not inspect.Parameter.KEYWORD_ONLY]
        assert [_shape(p) for p in actual_pos[: len(expected_pos)]] == [
            _shape(p) for p in expected_pos
        ]
        by_name = {p.name: p for p in actual}
        for wanted in expected:
            if wanted.kind is inspect.Parameter.KEYWORD_ONLY:
                assert _shape(by_name[wanted.name]) == _shape(wanted)
        assert str(inspect.signature(getattr(client, name)).return_annotation) == str(
            inspect.signature(getattr(DownloadableStore, name)).return_annotation
        )


def test_bucket_credential_like_and_tus_protocol_mypy_strict() -> None:
    """A frozen Pydantic model shaped like SDK ``StorageBucketCredential`` satisfies
    ``BucketCredentialLike``, and both clients satisfy ``DownloadableStore`` and
    ``TusObjectClient`` under ``mypy --strict``.
    """
    snippet = """
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from tempest_common.storage import (
    AsyncS3Client,
    BucketCredentialLike,
    BucketRoutedS3Client,
    DownloadableStore,
    LocalObjectStorageClient,
    TusObjectClient,
)


class SDKLikeCredential(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    access_key: str = Field(min_length=1)
    secret_key: SecretStr


cred: BucketCredentialLike = SDKLikeCredential(
    access_key="ak", secret_key=SecretStr("sk")
)
s3 = AsyncS3Client("h:9000", "ak", "sk", enabled=False)
local = LocalObjectStorageClient(
    "/tmp/x", public_url="https://api.example.com", signing_secret="s", enabled=False
)
routed = BucketRoutedS3Client(
    "h:9000", "ak", "sk", bucket_credentials={"docs": cred}, enabled=False
)
d1: DownloadableStore = s3
d2: DownloadableStore = local
d3: DownloadableStore = routed
t1: TusObjectClient = s3
t2: TusObjectClient = local
t3: TusObjectClient = routed
_ = (d1, d2, d3, t1, t2, t3)
"""
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "storage_protocol_probe.py"
        probe.write_text(snippet, encoding="utf-8")
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "mypy",
                "--config-file",
                str(REPO_ROOT / "pyproject.toml"),
                "--no-error-summary",
                "--cache-dir",
                str(Path(tmp) / "cache"),
                str(probe),
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
    assert proc.returncode == 0, proc.stdout + proc.stderr
