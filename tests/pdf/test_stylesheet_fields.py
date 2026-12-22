"""Document fields written into a stylesheet, and the remote asset size cap.

A value interpolated inside ``<style>`` is escaped for HTML, not for CSS:
``}`` and ``;`` pass through and close the rule. Every such field is
shape-constrained, so document data cannot add a ``url()`` the renderer
would fetch. The remote branch of the fetcher holds an asset to
``max_bytes`` like the ``file://`` branch does.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib import resources

import pytest
from pydantic import ValidationError

from tempest_common.pdf import documents
from tempest_common.pdf.assets import AssetPolicy, AssetRefused, build_url_fetcher
from tempest_common.pdf.documents import Branding, PdfDocument, VoucherDocument

INJECTION: str = "1mm} .voucher{background-image:url(http://127.0.0.1:9/probe)} .z{"

_STYLE_BLOCK: re.Pattern[str] = re.compile(r"<style>(.*?)</style>", re.DOTALL)
_DOC_FIELD: re.Pattern[str] = re.compile(r"{{\s*doc\.([a-z_.]+)\s*}}")


def _stylesheet_fields() -> set[str]:
    """Return every ``doc.<path>`` the bundled templates write into CSS.

    Returns:
        set[str]: Dotted paths such as ``height`` or ``branding.margin``.
    """
    templates = resources.files("tempest_common.pdf") / "templates"
    found: set[str] = set()
    for entry in templates.iterdir():
        text = entry.read_text(encoding="utf-8")
        if entry.name.endswith(".css"):
            found.update(_DOC_FIELD.findall(text))
        for block in _STYLE_BLOCK.findall(text):
            found.update(_DOC_FIELD.findall(block))
    return found


def _has_pattern(model: type[PdfDocument] | type[Branding], name: str) -> bool:
    """Tell whether a model field carries a ``pattern`` constraint.

    Args:
        model (type[PdfDocument] | type[Branding]): The model.
        name (str): The field name.

    Returns:
        bool: ``True`` when the field's metadata has a pattern.
    """
    info = model.model_fields[name]
    return any(getattr(item, "pattern", None) for item in info.metadata)


class TestVoucherHeight:
    """``VoucherDocument.height`` lands in a ``<style>`` rule."""

    def test_rule_breaking_height_is_refused(self) -> None:
        """
        Cenário: height que fecha a regra e injeta url()
        Esperado: ValidationError antes de chegar ao template
        """
        with pytest.raises(ValidationError):
            VoucherDocument(heading="V", fields={"k": "v"}, height=INJECTION)

    @pytest.mark.parametrize("height", ["99mm", "148mm", "70.5mm", "4in", "50%"])
    def test_css_lengths_are_accepted(self, height: str) -> None:
        """
        Cenário: comprimentos CSS comuns
        Esperado: aceitos como antes
        """
        voucher = VoucherDocument(heading="V", fields={"k": "v"}, height=height)

        assert voucher.height == height


class TestStylesheetFieldGuard:
    """Every field a bundled template writes into CSS is constrained."""

    def test_every_stylesheet_field_has_a_pattern(self) -> None:
        """
        Cenário: varre os templates embutidos atrás de doc.* dentro de CSS
        Esperado: todo campo achado tem pattern no schema
        """
        fields = _stylesheet_fields()
        assert "height" in fields
        assert "branding.accent_color" in fields

        bare: list[str] = []
        for path in sorted(fields):
            if path.startswith("branding."):
                if not _has_pattern(Branding, path.removeprefix("branding.")):
                    bare.append(path)
                continue
            owners = [
                model
                for model in vars(documents).values()
                if isinstance(model, type)
                and issubclass(model, PdfDocument)
                and path in model.model_fields
            ]
            assert owners, path
            bare.extend(path for model in owners if not _has_pattern(model, path))

        assert bare == []


class _BigAsset(BaseHTTPRequestHandler):
    """Serve 4 KiB of bytes on any path."""

    def do_GET(self) -> None:
        """Answer with a body larger than the test's ``max_bytes``."""
        body = b"\x89PNG" + b"\x00" * 4096
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output quiet."""
        del format, args


@pytest.fixture
def loopback_url() -> Iterator[str]:
    """Run a loopback HTTP server for the duration of one test.

    Yields:
        str: The base URL of the server.
    """
    pytest.importorskip("weasyprint")
    server = HTTPServer(("127.0.0.1", 0), _BigAsset)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


class TestRemoteSizeCap:
    """``max_bytes`` holds for ``http(s)://`` assets too."""

    def test_remote_asset_over_max_bytes_is_refused(self, loopback_url: str) -> None:
        """
        Cenário: allow_remote=True e um asset remoto maior que max_bytes
        Esperado: AssetRefused, como no file://
        """
        policy = AssetPolicy(allow_remote=True, max_bytes=1024)
        fetch = build_url_fetcher(policy)

        with pytest.raises(AssetRefused, match="larger than 1024 bytes"):
            fetch(f"{loopback_url}/big.png")

    def test_remote_asset_under_max_bytes_is_served(self, loopback_url: str) -> None:
        """
        Cenário: o mesmo asset com max_bytes folgado
        Esperado: os bytes chegam inteiros, com o content type
        """
        policy = AssetPolicy(allow_remote=True, max_bytes=8192)
        response = build_url_fetcher(policy)(f"{loopback_url}/big.png")
        try:
            assert response.read() == b"\x89PNG" + b"\x00" * 4096
            assert response.content_type == "image/png"
        finally:
            response.close()
