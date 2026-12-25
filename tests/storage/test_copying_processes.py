"""``copy_storage`` against what only a real process shows.

A memory limit imposed by the operating system, and a ``SIGKILL`` halfway
through an object. ``test_object_storage_live.py`` repeats both against a
real S3 server.
"""

from __future__ import annotations

import json
import signal
import sys
from pathlib import Path

import pytest

from tempest_common.storage import copy_storage
from tests.storage._copy_child import open_store, run_child

OBJECT_MEBIBYTES: int = 160
HEADROOM_MEBIBYTES: int = 64


@pytest.mark.skipif(sys.platform != "linux", reason="needs RLIMIT_AS and /proc")
@pytest.mark.parametrize(
    ("source", "target"), [("local", "encrypted"), ("encrypted", "local")]
)
def test_copies_an_object_bigger_than_the_memory_it_may_take(
    source: str, target: str, tmp_path: Path
) -> None:
    child = run_child(
        "bounded", source, target, tmp_path, OBJECT_MEBIBYTES, HEADROOM_MEBIBYTES
    )
    assert child.returncode == 0, child.stderr
    assert json.loads(child.stdout) == {
        "copied": ["large"],
        "size": OBJECT_MEBIBYTES * 1024 * 1024,
        "content_type": "application/x-onnx",
        "fits_in_memory": False,
    }


async def test_a_killed_run_is_resumed_where_it_stopped(tmp_path: Path) -> None:
    source = open_store("local", tmp_path)
    keys = [f"images/{index}.bin" for index in range(5)]
    for index, key in enumerate(keys):
        await source.put_object(key, bytes([index]) * 200_000, content_type="image/png")
    child = run_child("killed", "local", "encrypted", tmp_path, keys[2])
    assert child.returncode == -signal.SIGKILL, child.stderr
    target = open_store("encrypted", tmp_path)
    assert await target.list_objects() == keys[:2]
    report = await copy_storage(source, target)
    assert (report.skipped, report.copied) == (tuple(keys[:2]), tuple(keys[2:]))
    audit = await copy_storage(source, target, dry_run=True, compare_content=True)
    assert (audit.skipped, audit.copied) == (tuple(keys), ())
    assert (await target.stat_object(keys[4])).content_type == "image/png"
