"""``normalize_unicode`` is ``unicodedata.normalize`` without the quadratic cost."""

from __future__ import annotations

import random
import re
import sys
import unicodedata
from pathlib import Path
from typing import Literal

import pytest

from tempest_common.br import is_valid_city
from tempest_common.redaction import mask_person_name
from tempest_common.storage.tus import sanitize_upload_filename
from tempest_common.text import (
    MAX_COMBINING_RUN,
    normalize_text,
    normalize_unicode,
    strip_accents,
)

FORMS: tuple[Literal["NFC", "NFD", "NFKC", "NFKD"], ...] = (
    "NFC",
    "NFD",
    "NFKC",
    "NFKD",
)
HOSTILE: str = "a" + "\u0301\u0327" * 40_000
"""Marks of alternating classes: the shape that makes the sort quadratic."""

PACKAGE: Path = Path(__file__).parents[2] / "tempest_common"


@pytest.mark.parametrize("form", FORMS)
def test_every_code_point_normalizes_like_the_standard_function(
    form: Literal["NFC", "NFD", "NFKC", "NFKD"],
) -> None:
    """Alone, and after a letter, no code point changes result."""
    for code in range(sys.maxunicode + 1):
        text = f"a{chr(code)}"
        assert normalize_unicode(text, form) == unicodedata.normalize(form, text)


@pytest.mark.parametrize("form", FORMS)
def test_a_run_up_to_the_limit_is_untouched(
    form: Literal["NFC", "NFD", "NFKC", "NFKD"],
) -> None:
    """Random runs of up to 30 marks come out as the standard function's."""
    marks = [chr(c) for c in range(0x300, 0x370) if unicodedata.combining(chr(c))]
    rng = random.Random(7)
    for _ in range(500):
        run = "".join(rng.choices(marks, k=rng.randint(1, MAX_COMBINING_RUN)))
        text = f"São {run}é{run} ação"
        assert normalize_unicode(text, form) == unicodedata.normalize(form, text)


@pytest.mark.parametrize("form", FORMS)
def test_a_long_run_never_reaches_the_standard_function(
    form: Literal["NFC", "NFD", "NFKC", "NFKD"], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cut comes first, so the cost does not depend on the run."""
    received: list[str] = []
    real = unicodedata.normalize

    def spy(name: Literal["NFC", "NFD", "NFKC", "NFKD"], text: str) -> str:
        received.append(text)
        return real(name, text)

    monkeypatch.setattr("tempest_common.text.normalize.unicodedata.normalize", spy)
    normalize_unicode(HOSTILE + "b" + HOSTILE, form)
    assert [len(text) for text in received] == [2 * (MAX_COMBINING_RUN + 1) + 1]


def test_what_a_stranger_types_goes_through_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The name, search, city and upload functions share the bound."""
    longest = 0
    real = unicodedata.normalize

    def spy(name: Literal["NFC", "NFD", "NFKC", "NFKD"], text: str) -> str:
        nonlocal longest
        longest = max(longest, len(text))
        return real(name, text)

    monkeypatch.setattr("tempest_common.text.normalize.unicodedata.normalize", spy)
    assert strip_accents(HOSTILE) == "a"
    assert normalize_text(HOSTILE) == "a"
    assert not is_valid_city("SP", HOSTILE)
    mask_person_name(f"{HOSTILE} b")
    sanitize_upload_filename(f"{HOSTILE}.txt")
    assert 0 < longest < 100


def test_nothing_else_calls_the_standard_function() -> None:
    """A new ``unicodedata.normalize`` would bring the quadratic cost back."""
    call = re.compile(r"unicodedata\.normalize\(|from unicodedata import")
    offenders = [
        str(path.relative_to(PACKAGE))
        for path in PACKAGE.rglob("*.py")
        if call.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == ["text/normalize.py"]
