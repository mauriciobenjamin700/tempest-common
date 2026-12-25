"""Display masks: e-mail, person name and IP (tempest-fastapi-sdk#1199)."""

from __future__ import annotations

import unicodedata

import pytest

from tempest_common.redaction import (
    DISPLAY_MASK,
    mask_email,
    mask_ip,
    mask_person_name,
)


class TestMaskEmail:
    @pytest.mark.parametrize(
        ("email", "masked", "masked_domain"),
        [
            ("ana@example.com", "a***@example.com", "a***@e***.com"),
            ("  Ana.Souza@Example.com ", "A***@Example.com", "A***@E***.com"),
            ("a@x.com", "a***@x.com", "a***@x***.com"),
            ("ana@mail.example.com.br", "a***@mail.example.com.br", "a***@m***.br"),
            ("joão+tag@exämple.com", "j***@exämple.com", "j***@e***.com"),
        ],
    )
    def test_keeps_the_first_letter(
        self,
        email: str,
        masked: str,
        masked_domain: str,
    ) -> None:
        assert mask_email(email) == masked
        assert mask_email(email, mask_domain=True) == masked_domain

    @pytest.mark.parametrize("mask_domain", [False, True])
    @pytest.mark.parametrize(
        "value",
        [
            None,
            "",
            "   ",
            "ana",
            "@example.com",
            "ana@",
            "ana@localhost",
            "ana@.com",
            "ana@example..com",
            "ana@example.com.",
            "a@b@example.com",
            "ana souza@example.com",
            "Ana <ana@example.com>",
            "ana@example.com\nadmin=true",
            "ana@example.com?token=abc",
        ],
    )
    def test_anything_else_is_hidden_whole(
        self,
        value: str | None,
        mask_domain: bool,
    ) -> None:
        assert mask_email(value, mask_domain=mask_domain) == DISPLAY_MASK


class TestMaskPersonName:
    @pytest.mark.parametrize(
        ("name", "masked"),
        [
            ("Maria Benedita dos Santos", "Maria B. S."),
            ("Maria da Silva e Souza", "Maria S. S."),
            ("João DE Deus das Neves do Carmo", "João D. N. C."),
            ("  ana   clara  ", "ana C."),
            ("Ana-Maria D'Ávila", "Ana-Maria D."),
            ("maria érica", "maria É."),
            ("Maria Silva (financeiro) 2", "Maria S. F."),
            ("Maria B. S.", "Maria B. S."),
        ],
    )
    def test_first_name_and_initials(self, name: str, masked: str) -> None:
        assert mask_person_name(name) == masked

    def test_decomposed_accents_read_the_same(self) -> None:
        name = "João Érico"
        assert mask_person_name(unicodedata.normalize("NFD", name)) == "João É."

    @pytest.mark.parametrize(
        ("name", "masked"),
        [("Maria", "M***"), ("jo", "J***"), ("da Silva", "S***"), ("Maria de", "M***")],
    )
    def test_a_single_word_is_not_shown_whole(self, name: str, masked: str) -> None:
        assert mask_person_name(name) == masked

    @pytest.mark.parametrize(
        ("name", "shown"),
        [
            ("Maria", "Maria"),
            (" da Silva ", "Silva"),
            ("Maria 2", "Maria"),
            ("Maria Benedita dos Santos", "Maria B. S."),
        ],
    )
    def test_a_single_word_can_be_kept(self, name: str, shown: str) -> None:
        assert mask_person_name(name, keep_single_name=True) == shown

    @pytest.mark.parametrize(
        "value",
        [
            None,
            "",
            "   ",
            "da de dos",
            "52998224725",
            "52998224725 Silva",
            "ana@example.com Silva",
            "ana_souza Silva",
            "<b>Maria Silva",
            "...",
            "- Silva",
        ],
    )
    def test_a_first_word_that_is_no_name_is_hidden(self, value: str | None) -> None:
        assert mask_person_name(value) == DISPLAY_MASK
        assert mask_person_name(value, keep_single_name=True) == DISPLAY_MASK


class TestMaskIp:
    @pytest.mark.parametrize(
        ("ip", "network"),
        [
            ("203.0.113.45", "203.0.113.0/24"),
            (" 203.0.113.45 ", "203.0.113.0/24"),
            ("2001:db8:1:2:3:4:5:6", "2001:db8:1::/48"),
            ("2001:0DB8:0001:0002::1", "2001:db8:1::/48"),
            ("::ffff:203.0.113.45", "203.0.113.0/24"),
            ("fe80::1%eth0", "fe80::/48"),
        ],
    )
    def test_keeps_the_network(self, ip: str, network: str) -> None:
        assert mask_ip(ip) == network

    @pytest.mark.parametrize(
        "value",
        [
            None,
            "",
            "unknown",
            "203.0.113",
            "203.0.113.45:443",
            "203.0.113.45, 10.0.0.1",
            "203.0.113.0/24",
            "3405803821",
        ],
    )
    def test_anything_else_is_hidden_whole(self, value: str | None) -> None:
        assert mask_ip(value) == DISPLAY_MASK
