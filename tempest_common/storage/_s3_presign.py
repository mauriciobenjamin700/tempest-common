"""Presigned-URL and bounded batch methods of :class:`AsyncS3Client`.

:class:`AsyncS3Client` (in :mod:`tempest_common.storage.s3_client`)
inherits them from :class:`_S3PresignMixin`.
"""

from __future__ import annotations

import asyncio
import warnings
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import timedelta
from functools import partial
from typing import TYPE_CHECKING, TypeVar

from tempest_common.storage._errors import call_s3, run_s3
from tempest_common.storage._s3_surface import _S3ClientSurface

if TYPE_CHECKING:
    from tempest_common.storage.presign import PresignedPost
    from tempest_common.storage.s3_client import PutObjectItem

_T = TypeVar("_T")


class _S3PresignMixin(_S3ClientSurface):
    """Presigned GET/PUT/POST URLs and the bounded batch helpers."""

    async def presigned_get_url(
        self,
        key: str,
        *,
        bucket: str | None = None,
        expires: timedelta = timedelta(hours=1),
        filename: str | None = None,
        media_type: str | None = None,
        as_attachment: bool | None = None,
    ) -> str:
        """Generate a temporary download URL.

        With ``filename``, ``media_type`` or ``as_attachment`` the response
        headers are signed into the URL as S3 ``response-*`` overrides.
        With none of them the store answers with what it stored.

        Args:
            key (str): Object key.
            bucket (str | None): Override source bucket.
            expires (timedelta): URL lifetime. Maximum is 7 days.
            filename (str | None): Name presented to the client; signs a
                ``Content-Disposition``.
            media_type (str | None): ``Content-Type`` the store answers
                with, a bare ``type/subtype``.
            as_attachment (bool | None): ``True`` forces a download;
                ``False`` asks for ``inline``, granted only when
                ``media_type`` is inline-safe. ``None`` with a ``filename``
                means ``True``.

        Returns:
            str: Pre-signed URL that anyone with the link can ``GET`` until
            expiry.

        Raises:
            ValueError: When ``media_type`` is not a bare ``type/subtype``.
        """
        from tempest_common.storage.presign import download_overrides

        target = self._bucket(bucket)
        overrides = download_overrides(
            key,
            filename=filename,
            media_type=media_type,
            as_attachment=as_attachment,
        )
        if not overrides:
            return await run_s3(
                self._presign_client_for(target).presigned_get_object,
                target,
                key,
                expires,
            )
        response_headers: dict[str, str | list[str] | tuple[str]] = dict(overrides)
        return await run_s3(
            self._presign_client_for(target).presigned_get_object,
            target,
            key,
            expires,
            response_headers=response_headers,
        )

    async def presigned_put_url(
        self,
        key: str,
        *,
        bucket: str | None = None,
        expires: timedelta = timedelta(minutes=15),
    ) -> str:
        """Generate a temporary upload URL.

        Args:
            key (str): Destination object key.
            bucket (str | None): Override target bucket.
            expires (timedelta): URL lifetime. Maximum is 7 days.

        Returns:
            str: Pre-signed URL accepting a ``PUT`` with the object body
            until expiry.
        """
        target = self._bucket(bucket)
        return await run_s3(
            self._presign_client_for(target).presigned_put_object,
            target,
            key,
            expires,
        )

    async def presigned_post_policy(
        self,
        key: str,
        *,
        max_bytes: int,
        content_type: str | None = None,
        min_bytes: int = 0,
        bucket: str | None = None,
        expires: timedelta = timedelta(minutes=15),
    ) -> PresignedPost:
        """Generate a form upload the store caps at ``max_bytes``.

        ``minio`` 7.2.20 calls ``datetime.utcnow()`` while signing; that
        ``DeprecationWarning`` is silenced around the call so callers using
        ``filterwarnings = ["error"]`` do not fail on policy signing.

        Args:
            key (str): Destination object key.
            max_bytes (int): Largest accepted file, in bytes.
            content_type (str | None): The only ``Content-Type`` accepted;
                sent in the form fields. ``None`` leaves it free.
            min_bytes (int): Smallest accepted file. Default ``0``.
            bucket (str | None): Override target bucket.
            expires (timedelta): Policy lifetime. Maximum is 7 days.

        Returns:
            PresignedPost: The URL, the form fields to send before the file,
            and the cap.

        Raises:
            ValueError: When the size range is empty or inverted, or
                ``content_type`` is not a bare ``type/subtype``.
            IntegrationDisabledError: When the client was built with
                ``enabled=False``.
        """
        signer = self._presign_client_for(self._bucket(bucket))
        from minio.datatypes import PostPolicy

        from tempest_common.storage.presign import (
            MEDIA_TYPE_PATTERN,
            PresignedPost,
            check_post_limits,
        )
        from tempest_common.utils import utcnow

        check_post_limits(min_bytes=min_bytes, max_bytes=max_bytes)
        if content_type is not None and not MEDIA_TYPE_PATTERN.fullmatch(content_type):
            raise ValueError(f"content_type must be type/subtype, got {content_type!r}")
        target = self._bucket(bucket)
        policy = PostPolicy(target, utcnow() + expires)
        policy.add_equals_condition("key", key)
        if content_type is not None:
            policy.add_equals_condition("Content-Type", content_type)
        policy.add_content_length_range_condition(min_bytes, max_bytes)
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r"datetime\.datetime\.utcnow\(\) is deprecated",
                category=DeprecationWarning,
            )
            signed = call_s3(signer.presigned_post_policy, policy)
        fields: dict[str, str] = {"key": key}
        if content_type is not None:
            fields["Content-Type"] = content_type
        fields.update(signed)
        host = self.public_endpoint or self.endpoint
        scheme = "https" if self.public_secure else "http"
        return PresignedPost(
            url=f"{scheme}://{host}/{target}",
            max_bytes=max_bytes,
            fields=fields,
        )

    async def _gather_bounded(
        self,
        calls: Sequence[Callable[[], Awaitable[_T]]],
        max_concurrency: int,
    ) -> list[_T]:
        """Run ``calls`` concurrently under an in-flight ceiling.

        Args:
            calls (Sequence[Callable[[], Awaitable[_T]]]): Zero-argument
                factories, one per operation.
            max_concurrency (int): Maximum awaited at once; at least 1.

        Returns:
            list[_T]: Results in the same order as ``calls``.

        Raises:
            ValueError: If ``max_concurrency`` is less than 1.
        """
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        semaphore = asyncio.Semaphore(max_concurrency)

        async def _run(call: Callable[[], Awaitable[_T]]) -> _T:
            async with semaphore:
                return await call()

        return await asyncio.gather(*(_run(call) for call in calls))

    async def presigned_get_urls(
        self,
        keys: Iterable[str],
        *,
        bucket: str | None = None,
        expires: timedelta = timedelta(hours=1),
        max_concurrency: int = 16,
    ) -> dict[str, str]:
        """Generate presigned download URLs for many keys concurrently.

        Duplicate keys are collapsed; signing is fail-fast.

        Args:
            keys (Iterable[str]): Object keys to sign.
            bucket (str | None): Override source bucket for every key.
            expires (timedelta): URL lifetime for every key.
            max_concurrency (int): Maximum signings awaited at once.

        Returns:
            dict[str, str]: Mapping of each unique key to its presigned
            GET URL.

        Raises:
            ValueError: If ``max_concurrency`` is less than 1.
            StorageError: When signing a key fails.
        """
        unique = list(dict.fromkeys(keys))
        urls = await self._gather_bounded(
            [
                partial(self.presigned_get_url, key, bucket=bucket, expires=expires)
                for key in unique
            ],
            max_concurrency,
        )
        return dict(zip(unique, urls, strict=True))

    async def put_objects(
        self,
        items: Iterable[PutObjectItem],
        *,
        bucket: str | None = None,
        max_concurrency: int = 16,
    ) -> dict[str, str]:
        """Upload many objects concurrently.

        Uploads are fail-fast. When two items share a key the later one wins
        in the returned mapping.

        Args:
            items (Iterable[PutObjectItem]): The objects to upload.
            bucket (str | None): Override target bucket for every item.
            max_concurrency (int): Maximum uploads awaited at once.

        Returns:
            dict[str, str]: Mapping of each item's key to the uploaded
            object's ETag (quotes stripped).

        Raises:
            ValueError: If ``max_concurrency`` is less than 1, or an item
                with file-like data omits ``length``.
            StorageError: When the store refuses an upload (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
        """
        batch = list(items)
        etags = await self._gather_bounded(
            [
                partial(
                    self.put_object,
                    item.key,
                    item.data,
                    bucket=bucket,
                    content_type=item.content_type,
                    metadata=item.metadata,
                    length=item.length,
                    part_size=item.part_size,
                )
                for item in batch
            ],
            max_concurrency,
        )
        return dict(zip((item.key for item in batch), etags, strict=True))

    async def get_objects_bytes(
        self,
        keys: Iterable[str],
        *,
        bucket: str | None = None,
        max_concurrency: int = 16,
    ) -> dict[str, bytes]:
        """Download many objects as bytes concurrently.

        Duplicate keys are collapsed; downloads are fail-fast.

        Args:
            keys (Iterable[str]): Object keys to download.
            bucket (str | None): Override source bucket for every key.
            max_concurrency (int): Maximum downloads awaited at once.

        Returns:
            dict[str, bytes]: Mapping of each unique key to its payload.

        Raises:
            ValueError: If ``max_concurrency`` is less than 1.
            StorageObjectNotFoundError: When a key is missing.
            StorageError: When the store refuses the request (``502``) or
                cannot be reached (:class:`StorageUnavailableError`, ``503``).
        """
        unique = list(dict.fromkeys(keys))
        blobs = await self._gather_bounded(
            [partial(self.get_object_bytes, key, bucket=bucket) for key in unique],
            max_concurrency,
        )
        return dict(zip(unique, blobs, strict=True))


__all__: list[str] = ["_S3PresignMixin"]
