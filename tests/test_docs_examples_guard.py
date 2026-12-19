"""Guard: every Python example in ``docs/`` and the README runs and type-checks.

The pages promise output in trailing comments (``print(x)  # 1``). Those
comments were written from a run, and this guard keeps them honest: each
``python`` block is executed in a fresh interpreter, every ``print`` whose
line ends in ``# <expected>`` must print exactly that, and the blocks pass
``mypy --strict`` under this repository's configuration -- the examples are
what a consumer copies, so an annotation that the checker refuses is a defect
of the example.

Blind spot: prose around the blocks, and output not written as a trailing
comment on a ``print`` line.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT: Path = Path(__file__).resolve().parent.parent

_BLOCK_RE: re.Pattern[str] = re.compile(r"^```python\n(.*?)^```", re.S | re.M)
_PRINT_RE: re.Pattern[str] = re.compile(r"^\s*print\(.*\)\s+#\s(.+)$")


def example_pages(root: Path) -> list[Path]:
    """List the files whose examples are checked: the README and ``docs/``.

    Args:
        root (Path): Repository root.

    Returns:
        list[Path]: The README first, then every docs page, sorted.
    """
    return [root / "README.md", *sorted((root / "docs").rglob("*.md"))]


def blocks(pages: list[Path], root: Path) -> list[tuple[str, str]]:
    """Collect every ``python`` block of ``pages``.

    Args:
        pages (list[Path]): Markdown files to scan.
        root (Path): Directory the ids are relative to.

    Returns:
        list[tuple[str, str]]: ``(id, source)`` pairs, ids ``path#n``.
    """
    found: list[tuple[str, str]] = []
    for page in pages:
        text = page.read_text(encoding="utf-8")
        for index, match in enumerate(_BLOCK_RE.finditer(text)):
            label = page.relative_to(root).as_posix()
            found.append((f"{label}#{index}", match.group(1)))
    return found


def expected_output(source: str) -> list[str]:
    """Read the output a block promises in its ``print`` comments.

    Args:
        source (str): The block.

    Returns:
        list[str]: One expected line per commented ``print``.
    """
    return [
        match.group(1).strip()
        for line in source.splitlines()
        if (match := _PRINT_RE.match(line))
    ]


def run_block(source: str) -> list[str]:
    """Run a block and return its stdout lines.

    Args:
        source (str): The block.

    Returns:
        list[str]: The printed lines.
    """
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.splitlines()


BLOCKS: list[tuple[str, str]] = blocks(example_pages(ROOT), ROOT)


def test_the_docs_have_examples() -> None:
    """The scan is not vacuous: every module page carries a block."""
    pages = {block_id.split("#", 1)[0] for block_id, _ in BLOCKS}
    for name in ("context", "enums", "http", "images", "lifecycle", "schemas"):
        assert f"docs/{name}.md" in pages
        assert f"docs/{name}.en.md" in pages
    assert "README.md" in pages


@pytest.mark.parametrize(("block_id", "source"), BLOCKS, ids=[b for b, _ in BLOCKS])
def test_block_prints_what_it_promises(block_id: str, source: str) -> None:
    """The commented ``print`` lines appear, in order, in the real output."""
    promised = expected_output(source)
    printed = run_block(source)
    position = 0
    for line in promised:
        while position < len(printed) and printed[position] != line:
            position += 1
        assert position < len(printed), f"{block_id}: never printed {line!r}"
        position += 1


def test_blocks_pass_mypy_strict() -> None:
    """Every block type-checks under the repository's mypy configuration."""
    with tempfile.TemporaryDirectory() as tmp:
        paths: list[str] = []
        for index, (_, source) in enumerate(BLOCKS):
            path = Path(tmp) / f"block_{index}.py"
            path.write_text(source, encoding="utf-8")
            paths.append(str(path))
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "mypy",
                "--config-file",
                str(ROOT / "pyproject.toml"),
                "--cache-dir",
                str(Path(tmp) / "cache"),
                "--no-error-summary",
                *paths,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_guard_fires_on_a_wrong_promise() -> None:
    """A block promising ``2`` for ``print(1)`` is caught."""
    source = "print(1)  # 2\n"
    assert expected_output(source) == ["2"]
    assert run_block(source) == ["1"]
