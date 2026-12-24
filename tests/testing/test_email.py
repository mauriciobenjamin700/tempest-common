"""``FakeEmailUtils``: an outbox in place of an SMTP connection."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from tempest_common.email import EmailUtils
from tempest_common.testing import FakeEmailUtils


class TestOutbox:
    async def test_messages_land_in_the_outbox(self) -> None:
        mailer = FakeEmailUtils()

        await mailer.send("ana@example.test", "Ativação", "Seu link")

        assert mailer.outbox[0].subject == "Ativação"
        assert mailer.outbox[0].to == ("ana@example.test",)

    async def test_a_single_recipient_and_a_list_are_both_normalized(self) -> None:
        mailer = FakeEmailUtils()

        await mailer.send(["a@example.test", "b@example.test"], "S", "B")

        assert mailer.outbox[0].to == ("a@example.test", "b@example.test")

    async def test_sent_to_searches_cc_and_bcc_too(self) -> None:
        mailer = FakeEmailUtils()

        await mailer.send("a@example.test", "S", "B", bcc=["auditor@example.test"])

        assert len(mailer.sent_to("auditor@example.test")) == 1

    async def test_fail_next_exercises_the_send_failure_branch(self) -> None:
        mailer = FakeEmailUtils()
        mailer.fail_next(RuntimeError("smtp down"))

        with pytest.raises(RuntimeError, match="smtp down"):
            await mailer.send("a@example.test", "S", "B")

        assert mailer.outbox == []


class TestSeam:
    def test_it_is_an_email_utils(self) -> None:
        assert isinstance(FakeEmailUtils(), EmailUtils)

    def test_send_has_the_signature_it_replaces(self) -> None:
        assert inspect.signature(FakeEmailUtils.send) == inspect.signature(
            EmailUtils.send
        )

    def test_templates_render_as_in_production(self, tmp_path: Path) -> None:
        (tmp_path / "hi.html").write_text("<p>{{ name }}</p>", encoding="utf-8")

        rendered = FakeEmailUtils(template_dir=tmp_path).render_template(
            "hi.html", {"name": "<b>"}
        )

        assert rendered == "<p>&lt;b&gt;</p>"
