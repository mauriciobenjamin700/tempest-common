"""``AsyncS3Client`` translates ``minio`` and ``urllib3`` errors via ``make_error``."""

from __future__ import annotations

import inspect
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import timedelta
from pathlib import Path
from typing import NoReturn

import pytest
from minio.error import InvalidResponseError, S3Error, ServerError
from urllib3.exceptions import MaxRetryError, NewConnectionError, ProtocolError

from tempest_common.errors import register_error_class
from tempest_common.storage import (
    AsyncS3Client,
    PutObjectItem,
    StorageError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
)
from tempest_common.storage._errors import translate_storage_error

BUCKET: str = "secret-bucket-name"
KEY: str = "users/42/avatar.png"
ENDPOINT: str = "minio.internal.example:9000"


def s3_error(code: str) -> S3Error:
    return S3Error(
        None,  # type: ignore[arg-type]
        code,
        f"{code} message from the store",
        f"/{BUCKET}/{KEY}",
        "REQ-123",
        "HOST-456",
        bucket_name=BUCKET,
        object_name=KEY,
    )


class RaisingMinio:
    def __init__(self, error: Exception) -> None:
        self.error: Exception = error

    def __getattr__(self, name: str) -> Callable[..., NoReturn]:
        def _raise(*args: object, **kwargs: object) -> NoReturn:
            raise self.error

        return _raise


def client_raising(error: Exception, monkeypatch: pytest.MonkeyPatch) -> AsyncS3Client:
    monkeypatch.setattr("minio.Minio", lambda *args, **kwargs: RaisingMinio(error))
    return AsyncS3Client(
        endpoint=ENDPOINT,
        access_key="ak",
        secret_key="sk",
        default_bucket=BUCKET,
    )


Call = Callable[[AsyncS3Client, Path], Awaitable[object]]


async def _stream(client: AsyncS3Client, tmp: Path) -> object:
    del tmp
    return await client.stream_object(KEY)


async def _fput(client: AsyncS3Client, tmp: Path) -> object:
    source = tmp / "f.bin"
    source.write_bytes(b"x")
    return await client.fput_object(KEY, source)


async def _write_stream(client: AsyncS3Client, tmp_path: Path) -> object:
    async def chunks() -> AsyncIterator[bytes]:
        yield b"x"

    return await client.write_stream(KEY, chunks())


CALLS: dict[str, Call] = {
    "bucket_exists": lambda c, t: c.bucket_exists(),
    "copy_object": lambda c, t: c.copy_object(KEY, "other.png"),
    "ensure_bucket": lambda c, t: c.ensure_bucket(),
    "fget_object": lambda c, t: c.fget_object(KEY, t / "out.bin"),
    "fput_object": _fput,
    "get_object_bytes": lambda c, t: c.get_object_bytes(KEY),
    "get_objects_bytes": lambda c, t: c.get_objects_bytes([KEY]),
    "list_buckets": lambda c, t: c.list_buckets(),
    "list_objects": lambda c, t: c.list_objects("users/"),
    "presigned_get_url": lambda c, t: c.presigned_get_url(KEY),
    "presigned_get_urls": lambda c, t: c.presigned_get_urls([KEY]),
    "presigned_post_policy": lambda c, t: c.presigned_post_policy(
        KEY, max_bytes=10, expires=timedelta(minutes=5)
    ),
    "presigned_put_url": lambda c, t: c.presigned_put_url(KEY),
    "put_object": lambda c, t: c.put_object(KEY, b"x"),
    "put_objects": lambda c, t: c.put_objects([PutObjectItem(key=KEY, data=b"x")]),
    "remove_bucket": lambda c, t: c.remove_bucket(),
    "remove_object": lambda c, t: c.remove_object(KEY),
    "remove_objects": lambda c, t: c.remove_objects([KEY]),
    "stat_object": lambda c, t: c.stat_object(KEY),
    "stream_object": _stream,
    "write_stream": _write_stream,
}


class TestEveryMethodTranslates:
    def test_the_table_lists_every_public_coroutine(self) -> None:
        public = {
            name
            for name, member in inspect.getmembers(AsyncS3Client)
            if not name.startswith("_") and inspect.iscoroutinefunction(member)
        }
        assert public == set(CALLS)

    @pytest.mark.parametrize("name", sorted(CALLS))
    async def test_a_rejected_credential_is_a_502(
        self, name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        upstream = s3_error("InvalidAccessKeyId")
        client = client_raising(upstream, monkeypatch)
        with pytest.raises(StorageError) as caught:
            await CALLS[name](client, tmp_path)
        assert type(caught.value) is StorageError
        assert caught.value.status_code == 502
        assert caught.value.s3_code == "InvalidAccessKeyId"
        assert caught.value.details == {}
        assert caught.value.__cause__ is upstream

    @pytest.mark.parametrize("name", sorted(CALLS))
    async def test_an_unreachable_store_is_a_503(
        self, name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        upstream = MaxRetryError(None, "/", reason=None)  # type: ignore[arg-type]
        client = client_raising(upstream, monkeypatch)
        with pytest.raises(StorageUnavailableError) as caught:
            await CALLS[name](client, tmp_path)
        assert caught.value.status_code == 503
        assert caught.value.s3_code is None
        assert caught.value.details == {}
        assert caught.value.__cause__ is upstream

    async def test_a_read_that_breaks_mid_stream_is_translated(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class BrokenBody:
            released: bool = False

            def read(self, amount: int) -> bytes:
                raise ProtocolError("Connection broken")

            def close(self) -> None:
                return None

            def release_conn(self) -> None:
                BrokenBody.released = True

        class StreamingMinio:
            def get_object(self, *args: object, **kwargs: object) -> BrokenBody:
                return BrokenBody()

        monkeypatch.setattr("minio.Minio", lambda *args, **kwargs: StreamingMinio())
        client = AsyncS3Client(endpoint=ENDPOINT, access_key="ak", secret_key="sk")
        stream = await client.stream_object(KEY)
        with pytest.raises(StorageUnavailableError):
            async for _ in stream:
                pass
        assert BrokenBody.released is True


class TestTranslationTable:
    @pytest.mark.parametrize(
        ("code", "expected", "status"),
        [
            ("InvalidAccessKeyId", StorageError, 502),
            ("SignatureDoesNotMatch", StorageError, 502),
            ("AccessDenied", StorageError, 502),
            ("NoSuchBucket", StorageError, 502),
            ("EntityTooLarge", StorageError, 502),
            ("NoSuchKey", StorageObjectNotFoundError, 404),
            ("NoSuchObject", StorageObjectNotFoundError, 404),
            ("NoSuchVersion", StorageObjectNotFoundError, 404),
            ("ServiceUnavailable", StorageUnavailableError, 503),
            ("SlowDown", StorageUnavailableError, 503),
            ("InternalError", StorageUnavailableError, 503),
            ("RequestTimeout", StorageUnavailableError, 503),
            ("XMinioServerNotInitialized", StorageUnavailableError, 503),
        ],
    )
    def test_s3_codes(
        self, code: str, expected: type[StorageError], status: int
    ) -> None:
        translated = translate_storage_error(s3_error(code))
        assert type(translated) is expected
        assert translated.status_code == status
        assert translated.s3_code == code
        assert translated.details == {}

    @pytest.mark.parametrize(
        ("error", "status"),
        [
            (ServerError("server failed with HTTP status code 503", 503), 503),
            (ServerError("server failed with HTTP status code 304", 304), 502),
            (InvalidResponseError(502, "text/html", "<html>Bad Gateway</html>"), 503),
            (InvalidResponseError(504, "text/html", None), 503),
            (InvalidResponseError(403, "text/html", "<html>Forbidden</html>"), 502),
            (NewConnectionError(None, "Connection refused"), 503),  # type: ignore[arg-type]
            (ProtocolError("Connection aborted"), 503),
        ],
    )
    def test_answers_that_are_not_s3_documents(
        self, error: Exception, status: int
    ) -> None:
        translated = translate_storage_error(error)
        assert translated is not None
        assert translated.status_code == status
        assert translated.s3_code is None

    @pytest.mark.parametrize(
        "error",
        [
            ValueError("offset must be zero or positive"),
            StorageError(),
            KeyError("x"),
        ],
    )
    def test_other_errors_pass_through(self, error: Exception) -> None:
        assert translate_storage_error(error) is None

    def test_registered_subclass_keeps_s3_code_out_of_details(self) -> None:
        class CustomNotFoundError(StorageObjectNotFoundError):
            pass

        register_error_class(StorageObjectNotFoundError, CustomNotFoundError)
        translated = translate_storage_error(s3_error("NoSuchKey"))
        assert type(translated) is CustomNotFoundError
        assert translated.s3_code == "NoSuchKey"
        assert translated.details == {}
        assert isinstance(translated, FileNotFoundError)
