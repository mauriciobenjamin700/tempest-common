"""Which spellings of the VAPID private key sign a push.

The docstring the module came with said "PEM or base64url": a deploy that
put the *text* of the PEM file in the environment failed on the first send.
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

pytest.importorskip("pywebpush")

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from tempest_common.webpush import (
    WebPushDispatcher,
    WebPushKeysSchema,
    WebPushSubscriptionSchema,
)


def _b64url(raw: bytes) -> str:
    """Encode bytes as unpadded base64url.

    Args:
        raw (bytes): The bytes.

    Returns:
        str: The text.
    """
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@pytest.fixture(name="key")
def _key() -> ec.EllipticCurvePrivateKey:
    """Generate a VAPID key.

    Returns:
        ec.EllipticCurvePrivateKey: The key.
    """
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture(name="signed")
def _signed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Answer ``201`` to every push and keep its ``Authorization``.

    Args:
        monkeypatch (pytest.MonkeyPatch): Replaces the network.

    Returns:
        list[str]: One header per push that was signed and sent.
    """
    headers: list[str] = []

    def request(
        self: object, method: str, url: str, **options: object
    ) -> requests.Response:
        sent = options["headers"]
        assert isinstance(sent, dict)
        headers.append(str({k.lower(): v for k, v in sent.items()}["authorization"]))
        response = requests.Response()
        response.status_code = 201
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    return headers


def _pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    """Serialize the key as ``vapid --gen`` writes it.

    Args:
        key (ec.EllipticCurvePrivateKey): The key.

    Returns:
        bytes: The PEM text.
    """
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


async def _send(private_key: str) -> None:
    """Send one push signed with ``private_key``.

    Args:
        private_key (str): What the deploy configured.
    """
    browser = ec.generate_private_key(ec.SECP256R1()).public_key()
    point = browser.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    await WebPushDispatcher(private_key, vapid_subject="mailto:ops@example.com").send(
        WebPushSubscriptionSchema(
            endpoint="https://93.184.215.14/push/x",
            keys=WebPushKeysSchema(p256dh=_b64url(point), auth=_b64url(b"0" * 16)),
        ),
        "x",
    )


async def test_the_accepted_formats(
    key: ec.EllipticCurvePrivateKey, signed: list[str], tmp_path: Path
) -> None:
    pem_file = tmp_path / "private_key.pem"
    pem_file.write_bytes(_pem(key))
    raw = key.private_numbers().private_value.to_bytes(32, "big")
    der = key.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    for private_key in (str(pem_file), _b64url(raw), _b64url(der)):
        await _send(private_key)
    assert [header.partition(" ")[0] for header in signed] == ["vapid"] * 3


async def test_the_text_of_a_pem_is_refused_without_echoing_it(
    key: ec.EllipticCurvePrivateKey, signed: list[str]
) -> None:
    pem = _pem(key).decode()
    with pytest.raises(ValueError, match="deserialize") as caught:
        await _send(pem)
    assert signed == []
    assert pem.splitlines()[1] not in str(caught.value)
