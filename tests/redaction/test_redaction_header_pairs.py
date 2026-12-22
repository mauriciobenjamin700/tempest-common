"""Tests for ``(name, value)`` header pairs in ``RedactionPolicy.redact_in_place``.

The ASGI ``scope`` holds headers as a list of ``(name, value)`` tuples, and
``sentry-sdk`` renders them in frame vars as two-item lists of strings
(``["b'cookie'", "b'...'"]``). The name is a sibling item, not a mapping
key, so the value of a ``Cookie`` or ``X-Token`` header carries no shape a
text pattern recognises. These tests pin that the pair is read as
key/value.
"""

from typing import NamedTuple

from tempest_common.redaction import (
    REDACTED,
    SENTRY_FILTERED,
    RedactionPolicy,
    make_sentry_before_send,
)

SESSION_COOKIE: str = "tempest_session=OPAQUESESSIONID; tempest_admin=SIGNEDADMIN"
X_TOKEN: str = "SHAREDXTOKENSECRET"


class Header(NamedTuple):
    """A named ``(name, value)`` pair, to check the named tuple survives."""

    name: bytes
    value: bytes


class TestInProcessPairs:
    """Header tuples as the ASGI server hands them to the app."""

    def test_cookie_and_x_token_tuples_redacted(self) -> None:
        """
        Cenário: headers do ASGI com Cookie de sessão e X-Token opaco
        Esperado: os dois valores viram o marcador, em bytes; host fica
        """
        headers: list[tuple[bytes, bytes]] = [
            (b"host", b"api.example.com"),
            (b"cookie", SESSION_COOKIE.encode()),
            (b"x-token", X_TOKEN.encode()),
        ]

        RedactionPolicy().redact_in_place({"headers": headers})

        assert headers == [
            (b"host", b"api.example.com"),
            (b"cookie", REDACTED.encode()),
            (b"x-token", REDACTED.encode()),
        ]
        assert all(type(pair) is tuple for pair in headers)

    def test_named_tuple_pair_keeps_type(self) -> None:
        """
        Cenário: NamedTuple (nome, valor) com nome sensível
        Esperado: continua o mesmo tipo, com o valor redigido
        """
        items: list[object] = [Header(b"Set-Cookie", b"sid=abc")]

        RedactionPolicy().redact_in_place(items)

        assert items == [Header(b"Set-Cookie", REDACTED.encode())]
        assert type(items[0]) is Header

    def test_str_list_pair_redacted(self) -> None:
        """
        Cenário: par como lista de str, nome com maiúsculas
        Esperado: o valor vira o marcador; a lista é a mesma
        """
        pair: list[object] = ["X-Token", X_TOKEN]

        result = RedactionPolicy().redact_in_place(pair)

        assert result is pair
        assert pair == ["X-Token", REDACTED]

    def test_bytearray_value_rewritten(self) -> None:
        """
        Cenário: par cujo valor é bytearray
        Esperado: o mesmo bytearray, reescrito com o marcador
        """
        value = bytearray(X_TOKEN.encode())
        pair: list[object] = [b"x-token", value]

        RedactionPolicy().redact_in_place(pair)

        assert pair[1] is value
        assert value == bytearray(REDACTED.encode())


class TestNotAPair:
    """What must stay as it was."""

    def test_non_sensitive_name_kept(self) -> None:
        """
        Cenário: par com nome comum
        Esperado: nada muda
        """
        pair = (b"accept", b"application/json")

        assert RedactionPolicy().redact_in_place(pair) == pair

    def test_prose_first_item_is_not_a_name(self) -> None:
        """
        Cenário: lista de duas frases, a primeira citando "token"
        Esperado: não é tratada como par; a segunda frase fica
        """
        items: list[object] = ["the token is below", "plain words"]

        RedactionPolicy().redact_in_place(items)

        assert items == ["the token is below", "plain words"]

    def test_container_value_is_walked_not_replaced(self) -> None:
        """
        Cenário: par cujo segundo item é um dict
        Esperado: o dict continua dict e é percorrido
        """
        inner: dict[str, object] = {"user": "ana", "password": "x"}
        pair: list[object] = ["token", inner]

        RedactionPolicy().redact_in_place(pair)

        assert pair[1] is inner
        assert inner == {"user": "ana", "password": REDACTED}

    def test_three_items_is_not_a_pair(self) -> None:
        """
        Cenário: lista de três itens começando por um nome sensível
        Esperado: nada é tratado como par
        """
        items: list[object] = ["token", "a", "b"]

        RedactionPolicy().redact_in_place(items)

        assert items == ["token", "a", "b"]


class TestSentryRendering:
    """Pairs as ``sentry-sdk`` serializes them into frame vars."""

    def test_rendered_bytes_pairs_filtered(self) -> None:
        """
        Cenário: scope serializado pelo Sentry, com cookie e x-token
        Esperado: os valores viram b'[Filtered]'; host fica
        """
        headers: list[list[str]] = [
            ["b'host'", "b'api.example.com'"],
            ["b'cookie'", f"b'{SESSION_COOKIE}'"],
            ["b'x-token'", f"b'{X_TOKEN}'"],
        ]
        frame: dict[str, object] = {"vars": {"scope": {"headers": headers}}}
        event: dict[str, object] = {
            "exception": {"values": [{"stacktrace": {"frames": [frame]}}]}
        }

        make_sentry_before_send()(event, {})

        assert headers == [
            ["b'host'", "b'api.example.com'"],
            ["b'cookie'", f"b'{SENTRY_FILTERED}'"],
            ["b'x-token'", f"b'{SENTRY_FILTERED}'"],
        ]

    def test_session_cookie_in_free_text_filtered(self) -> None:
        """
        Cenário: mensagem de exceção citando o cookie de sessão como texto
        Esperado: a política default do Sentry esconde o valor de *session*
        """
        event: dict[str, object] = {"message": "bad cookie tempest_session=ABC123"}

        make_sentry_before_send()(event, {})

        assert event["message"] == f"bad cookie tempest_session={SENTRY_FILTERED}"
