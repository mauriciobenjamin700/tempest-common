"""``encrypt_existing`` and ``reencrypt`` against objects an uploader planted.

Before encryption at rest is turned on, an object's bytes are whatever the
uploader sent, so its first bytes can imitate the encrypted header. The
migration must neither stop at such an object (leaving every later key in
plaintext) nor skip it as "already encrypted" without checking.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from tempest_common.storage import (
    LOCAL_ENCRYPTION_MAGIC,
    LocalObjectStorageClient,
    StorageIntegrityError,
)

SECRET: str = "test-local-encryption-secret"
KEY_1: bytes = bytes(range(32))
KEY_2: bytes = bytes(range(32, 64))
BAD_VERSION: bytes = LOCAL_ENCRYPTION_MAGIC + b"\x09\x01junk"
UNKNOWN_KEY_HEADER: bytes = (
    LOCAL_ENCRYPTION_MAGIC + b"\x01\x02zz" + b"\x00" * 7 + b"user plaintext"
)
KNOWN_KEY_FORGED: bytes = (
    LOCAL_ENCRYPTION_MAGIC + b"\x01\x02k1" + b"\x00" * 7 + b"x" * 64 + b"plaintext"
)


def plain_client(base: Path) -> LocalObjectStorageClient:
    return LocalObjectStorageClient(
        base,
        public_url="https://x.example",
        signing_secret=SECRET,
        default_bucket="media",
    )


def encrypted_client(
    base: Path, keys: dict[str, bytes] | None = None
) -> LocalObjectStorageClient:
    return LocalObjectStorageClient(
        base,
        public_url="https://x.example",
        signing_secret=SECRET,
        default_bucket="media",
        encryption_keys=keys or {"k1": KEY_1},
    )


async def collect(stream: AsyncIterator[bytes]) -> bytes:
    return b"".join([chunk async for chunk in stream])


def sealed_with(client: LocalObjectStorageClient, key: str, key_id: str) -> bool:
    stored = client.object_path(key).read_bytes()
    prefix = LOCAL_ENCRYPTION_MAGIC + b"\x01" + bytes([len(key_id)]) + key_id.encode()
    return stored.startswith(prefix)


async def plant(base: Path, middle: bytes) -> None:
    plain = plain_client(base)
    await plain.put_object("a.txt", b"first-user-a")
    await plain.put_object("b.txt", middle)
    await plain.put_object("c.txt", b"third-user-c")


class TestEncryptExisting:
    async def test_malformed_header_is_encrypted_as_plaintext(
        self, tmp_path: Path
    ) -> None:
        """
        Cenário: objeto do meio começa com a mágica e versão inválida
        Esperado: a migração não para; os três ficam cifrados e b.txt
            devolve exatamente os bytes enviados
        """
        await plant(tmp_path, BAD_VERSION)
        client = encrypted_client(tmp_path)

        assert await client.encrypt_existing() == 3

        for key in ("a.txt", "b.txt", "c.txt"):
            assert sealed_with(client, key, "k1"), key
        assert await collect(await client.stream_object("b.txt")) == BAD_VERSION
        assert await client.encrypt_existing() == 0

    async def test_unverifiable_header_is_reported_not_skipped(
        self, tmp_path: Path
    ) -> None:
        """
        Cenário: objeto do meio com cabeçalho bem formado de chave desconhecida
        Esperado: os outros são cifrados; o erro nomeia b.txt em failed_keys
        """
        await plant(tmp_path, UNKNOWN_KEY_HEADER)
        client = encrypted_client(tmp_path)

        with pytest.raises(StorageIntegrityError) as caught:
            await client.encrypt_existing()

        assert caught.value.failed_keys == ("b.txt",)
        assert caught.value.reason == "unknown_key"
        assert "b.txt" not in str(caught.value.details)
        assert sealed_with(client, "a.txt", "k1")
        assert sealed_with(client, "c.txt", "k1")

    async def test_forged_header_with_known_key_is_reported(
        self, tmp_path: Path
    ) -> None:
        """
        Cenário: cabeçalho forjado com o id de uma chave do anel
        Esperado: não autentica, então não é pulado: vai para failed_keys
        """
        await plant(tmp_path, KNOWN_KEY_FORGED)
        client = encrypted_client(tmp_path)

        with pytest.raises(StorageIntegrityError) as caught:
            await client.encrypt_existing()

        assert caught.value.failed_keys == ("b.txt",)
        assert sealed_with(client, "c.txt", "k1")

    async def test_genuinely_encrypted_object_is_still_skipped(
        self, tmp_path: Path
    ) -> None:
        """
        Cenário: objeto já cifrado com a chave do anel ao lado de um plaintext
        Esperado: só o plaintext é reescrito
        """
        client = encrypted_client(tmp_path)
        await client.put_object("sealed.txt", b"already")
        await plain_client(tmp_path).put_object("plain.txt", b"not yet")
        before = client.object_path("sealed.txt").read_bytes()

        assert await client.encrypt_existing() == 1

        assert client.object_path("sealed.txt").read_bytes() == before


class TestReencrypt:
    async def test_malformed_object_does_not_stop_rotation(
        self, tmp_path: Path
    ) -> None:
        """
        Cenário: rotação com um objeto de cabeçalho inválido no meio
        Esperado: os outros rodam para a chave nova; o inválido é nomeado
        """
        old = encrypted_client(tmp_path)
        await old.put_object("a.txt", b"a")
        await plain_client(tmp_path).put_object("b.txt", BAD_VERSION)
        await old.put_object("c.txt", b"c")
        rotated = encrypted_client(tmp_path, {"k2": KEY_2, "k1": KEY_1})

        with pytest.raises(StorageIntegrityError) as caught:
            await rotated.reencrypt()

        assert caught.value.failed_keys == ("b.txt",)
        assert sealed_with(rotated, "a.txt", "k2")
        assert sealed_with(rotated, "c.txt", "k2")
