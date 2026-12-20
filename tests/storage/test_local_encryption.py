"""Encryption at rest tests for :class:`LocalObjectStorageClient`."""

from __future__ import annotations

import hashlib
import io
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from tempest_common.storage import (
    LOCAL_ENCRYPTION_BLOCK_SIZE,
    LOCAL_ENCRYPTION_MAGIC,
    LocalObjectCipher,
    LocalObjectStorageClient,
    StorageIntegrityError,
)
from tempest_common.storage.local_crypto import (
    LOCAL_ENCRYPTION_TAG_BYTES,
    EncryptedHeader,
    EncryptedObjectReader,
)

SECRET: str = "test-local-encryption-secret"
KEY_1: bytes = bytes(range(32))
KEY_2: bytes = bytes(range(32, 64))
BLOCK: int = LOCAL_ENCRYPTION_BLOCK_SIZE
SEALED: int = BLOCK + LOCAL_ENCRYPTION_TAG_BYTES
SIZES: tuple[int, ...] = (0, 1, BLOCK - 1, BLOCK, BLOCK + 1, 3 * BLOCK, 3 * BLOCK + 7)


def make_client(base: Path, **overrides: object) -> LocalObjectStorageClient:
    kwargs: dict[str, object] = {
        "public_url": "https://api.example.com",
        "signing_secret": SECRET,
        "default_bucket": "media",
        "encryption_keys": {"k1": KEY_1},
    }
    kwargs.update(overrides)
    return LocalObjectStorageClient(base, **kwargs)  # type: ignore[arg-type]


def payload(size: int) -> bytes:
    pattern = b"PLAINTEXT-MARKER-0123456789"
    return (pattern * (size // len(pattern) + 1))[:size]


async def collect(stream: AsyncIterator[bytes]) -> bytes:
    return b"".join([chunk async for chunk in stream])


async def chunked(data: bytes, size: int) -> AsyncIterator[bytes]:
    for start in range(0, len(data), size):
        yield data[start : start + size]


def raw(client: LocalObjectStorageClient, key: str) -> bytes:
    return client.object_path(key).read_bytes()


def header_length(client: LocalObjectStorageClient, key: str) -> int:
    with client.object_path(key).open("rb") as handle:
        header = EncryptedHeader.read(handle)
    assert header is not None
    return len(header.raw)


class TestAtRestAndRoundTrip:
    async def test_put_object_leaves_no_plaintext_on_disk(self, tmp_path: Path) -> None:
        client = make_client(tmp_path)
        await client.put_object("a.bin", payload(3 * BLOCK + 7))
        stored = raw(client, "a.bin")
        assert stored.startswith(LOCAL_ENCRYPTION_MAGIC)
        assert b"PLAINTEXT-MARKER" not in stored

    async def test_put_object_stream_and_etag(self, tmp_path: Path) -> None:
        client = make_client(tmp_path)
        data = payload(BLOCK + 10)
        etag = await client.put_object("a.bin", io.BytesIO(data), length=BLOCK + 5)
        assert b"PLAINTEXT-MARKER" not in raw(client, "a.bin")
        assert etag == hashlib.md5(raw(client, "a.bin")).hexdigest()
        assert await collect(await client.stream_object("a.bin")) == data[: BLOCK + 5]

    @pytest.mark.parametrize("size", SIZES)
    async def test_put_and_stat_round_trip(self, tmp_path: Path, size: int) -> None:
        client = make_client(tmp_path)
        data = payload(size)
        await client.put_object("a.bin", data, content_type="text/plain")
        assert await collect(await client.stream_object("a.bin")) == data
        assert (await client.stat_object("a.bin")).size == size

    @pytest.mark.parametrize(
        ("offset", "length"),
        [
            (0, 1),
            (BLOCK - 1, 2),
            (BLOCK, BLOCK),
            (10, 2 * BLOCK + 5),
            (3 * BLOCK, 7),
            (3 * BLOCK + 7, None),
        ],
    )
    async def test_ranges_decrypt_exactly(
        self, tmp_path: Path, offset: int, length: int | None
    ) -> None:
        client = make_client(tmp_path)
        data = payload(3 * BLOCK + 7)
        await client.put_object("a.bin", data)
        stream = await client.stream_object(
            "a.bin", offset=offset, length=length, chunk_size=1000
        )
        end = None if length is None else offset + length
        assert await collect(stream) == data[offset:end]

    async def test_range_decrypts_only_needed_block(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client = make_client(tmp_path)
        await client.put_object("big.bin", payload(3 * BLOCK + 7))
        decrypted: list[int] = []
        original = EncryptedObjectReader.read_block

        def counting(reader: EncryptedObjectReader, index: int) -> bytes:
            decrypted.append(index)
            return original(reader, index)

        monkeypatch.setattr(EncryptedObjectReader, "read_block", counting)
        assert await collect(await client.stream_object("big.bin", length=10)) == (
            payload(10)
        )
        assert decrypted == [0]


class TestIntegrityAndRotation:
    async def stored(self, tmp_path: Path) -> tuple[LocalObjectStorageClient, int]:
        client = make_client(tmp_path)
        await client.put_object("a.bin", payload(3 * BLOCK + 7))
        return client, header_length(client, "a.bin")

    async def test_tampered_later_block_fails(self, tmp_path: Path) -> None:
        client, head = await self.stored(tmp_path)
        path = client.object_path("a.bin")
        data = bytearray(path.read_bytes())
        data[head + SEALED + 5] ^= 0x01
        path.write_bytes(bytes(data))
        stream = await client.stream_object("a.bin", chunk_size=BLOCK)
        served = [await anext(stream)]
        with pytest.raises(StorageIntegrityError) as caught:
            served.extend([chunk async for chunk in stream])
        assert caught.value.reason == "authentication"
        assert served == [payload(BLOCK)]

    async def test_moved_to_another_key_fails(self, tmp_path: Path) -> None:
        client, _ = await self.stored(tmp_path)
        os.replace(client.object_path("a.bin"), client.object_path("b.bin"))
        with pytest.raises(StorageIntegrityError) as caught:
            await client.stream_object("b.bin")
        assert caught.value.reason == "authentication"

    async def test_unknown_key_fails(self, tmp_path: Path) -> None:
        await make_client(tmp_path).put_object("a.bin", b"secret")
        other = make_client(tmp_path, encryption_keys={"k9": KEY_2})
        with pytest.raises(StorageIntegrityError) as caught:
            await other.stream_object("a.bin")
        assert caught.value.reason == "unknown_key"

    async def test_reencrypt_and_encrypt_existing(self, tmp_path: Path) -> None:
        plain = LocalObjectStorageClient(
            tmp_path,
            public_url="https://x.example",
            signing_secret=SECRET,
            default_bucket="media",
        )
        await plain.put_object("p.txt", b"plain")
        enc = make_client(tmp_path)
        with pytest.raises(StorageIntegrityError) as caught:
            await enc.stream_object("p.txt")
        assert caught.value.reason == "plaintext"
        assert await enc.encrypt_existing() == 1
        assert await enc.encrypt_existing() == 0
        rotated = make_client(tmp_path, encryption_keys={"k2": KEY_2, "k1": KEY_1})
        assert await rotated.reencrypt() == 1
        assert await rotated.reencrypt() == 0
        only_new = make_client(tmp_path, encryption_keys={"k2": KEY_2})
        assert await collect(await only_new.stream_object("p.txt")) == b"plain"


class TestMissingExtraAndConfig:
    def test_missing_cryptography_names_both_extras(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(
            sys.modules, "cryptography.hazmat.primitives.ciphers.aead", None
        )
        with pytest.raises(ImportError, match=r"tempest-common\[storage-encryption\]"):
            LocalObjectCipher({"k1": KEY_1})
        with pytest.raises(
            ImportError, match=r"tempest-fastapi-sdk\[storage-encryption\]"
        ):
            LocalObjectCipher({"k1": KEY_1})

    def test_short_key_refused_without_leaking_key(self, tmp_path: Path) -> None:
        secret = b"\x01" * 31
        with pytest.raises(ValueError) as caught:
            make_client(tmp_path, encryption_keys={"prod": secret})
        assert "prod" in str(caught.value)
        assert repr(secret) not in str(caught.value)
