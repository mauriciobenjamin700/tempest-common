"""Framework-free signed-link methods of :class:`LocalObjectStorageClient`.

Split from the SDK's ``_local_links.py``: ``verify_link`` (Starlette
``Request``) and ``signature_dependency`` (FastAPI ``Depends``) stay in
``tempest-fastapi-sdk``.
"""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlencode

from tempest_common.security import sign_path
from tempest_common.storage._local_base import (
    LOCAL_PRESIGN_MAX_EXPIRES,
    LOCAL_STORAGE_GET_PURPOSE,
    LOCAL_STORAGE_POST_PURPOSE,
    LOCAL_STORAGE_PUT_PURPOSE,
    _LocalClientSurface,
    bound_purpose,
)
from tempest_common.storage.presign import (
    MEDIA_TYPE_PATTERN,
    PresignedPost,
    check_post_limits,
)


class _LocalLinksMixin(_LocalClientSurface):
    """Sign download, upload and form-upload links for the local store."""

    def _signed_url(
        self,
        key: str,
        *,
        bucket: str | None,
        expires: timedelta,
        purpose: str,
        params: dict[str, str] | None = None,
    ) -> str:
        """Sign the route path of one object for ``purpose``.

        Args:
            key (str): Object key.
            bucket (str | None): Bucket; ``None`` for the default.
            expires (timedelta): Link lifetime.
            purpose (str): Base signing purpose.
            params (dict[str, str] | None): Extra query parameters bound
                into the signature through :func:`bound_purpose`.

        Returns:
            str: Absolute signed URL.

        Raises:
            ValueError: When the key is invalid or ``expires`` exceeds
                :data:`LOCAL_PRESIGN_MAX_EXPIRES`.
        """
        if expires > LOCAL_PRESIGN_MAX_EXPIRES:
            raise ValueError("expires must be at most 7 days")
        self.object_path(key, bucket=bucket)
        path = f"{self.route_prefix}/{self._bucket(bucket)}/{key}"
        extra = params or {}
        signed = sign_path(
            path,
            secret=self._secret,
            expires_in=expires,
            purpose=bound_purpose(purpose, extra),
        )
        if extra:
            signed = f"{signed}&{urlencode(extra)}"
        return f"{self.public_url}{signed}"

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
        """Build a temporary download link served by the app.

        Args:
            key (str): Object key.
            bucket (str | None): Source bucket.
            expires (timedelta): Link lifetime; at most 7 days.
            filename (str | None): Name presented to the client.
            media_type (str | None): Content type, a bare ``type/subtype``.
            as_attachment (bool | None): ``True`` forces a download;
                ``False`` asks for ``inline``.

        Returns:
            str: Signed URL with ``expires`` and ``signature`` parameters.

        Raises:
            ValueError: When the key is invalid, ``expires`` is out of
                range, or ``media_type`` is not a bare ``type/subtype``.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        params: dict[str, str] = {}
        if filename is not None:
            params["filename"] = filename
        if media_type is not None:
            if not MEDIA_TYPE_PATTERN.fullmatch(media_type):
                raise ValueError(f"media_type must be type/subtype, got {media_type!r}")
            params["media_type"] = media_type
        if as_attachment is not None:
            params["disposition"] = "attachment" if as_attachment else "inline"
        return self._signed_url(
            key,
            bucket=bucket,
            expires=expires,
            purpose=LOCAL_STORAGE_GET_PURPOSE,
            params=params,
        )

    async def presigned_put_url(
        self,
        key: str,
        *,
        bucket: str | None = None,
        expires: timedelta = timedelta(minutes=15),
    ) -> str:
        """Build a temporary upload link served by the app.

        Args:
            key (str): Destination object key.
            bucket (str | None): Target bucket.
            expires (timedelta): Link lifetime; at most 7 days.

        Returns:
            str: Signed URL accepting a ``PUT``.

        Raises:
            ValueError: When the key is invalid or ``expires`` is out of
                range.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        return self._signed_url(
            key, bucket=bucket, expires=expires, purpose=LOCAL_STORAGE_PUT_PURPOSE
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
        """Build a form upload the route caps at ``max_bytes``.

        Checks that ``python-multipart`` is installed because the SDK's
        upload route needs it to parse ``multipart/form-data``.

        Args:
            key (str): Destination object key.
            max_bytes (int): Largest accepted file; at most
                :attr:`max_upload_bytes`.
            content_type (str | None): Only accepted ``Content-Type``.
            min_bytes (int): Smallest accepted file. Default ``0``.
            bucket (str | None): Target bucket.
            expires (timedelta): Link lifetime; at most 7 days.

        Returns:
            PresignedPost: URL, form fields and cap.

        Raises:
            ValueError: When the size range is empty, inverted or above
                :attr:`max_upload_bytes`, the key is invalid, or
                ``content_type`` is not a bare ``type/subtype``.
            ImportError: When ``python-multipart`` is not installed.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        self._check_enabled()
        check_post_limits(min_bytes=min_bytes, max_bytes=max_bytes)
        if max_bytes > self.max_upload_bytes:
            raise ValueError(
                f"max_bytes must be at most max_upload_bytes ({self.max_upload_bytes})"
            )
        if content_type is not None and not MEDIA_TYPE_PATTERN.fullmatch(content_type):
            raise ValueError(f"content_type must be type/subtype, got {content_type!r}")
        try:
            import python_multipart  # noqa: F401
        except ImportError as exc:
            raise ImportError(
                "Form uploads to the local store need python-multipart. "
                'Install with: pip install "python-multipart>=0.0.32" '
                'or pip install "tempest-fastapi-sdk[upload]"'
            ) from exc
        params: dict[str, str] = {
            "max_bytes": str(max_bytes),
            "min_bytes": str(min_bytes),
        }
        fields: dict[str, str] = {"key": key}
        if content_type is not None:
            params["content_type"] = content_type
            fields["Content-Type"] = content_type
        url = self._signed_url(
            key,
            bucket=bucket,
            expires=expires,
            purpose=LOCAL_STORAGE_POST_PURPOSE,
            params=params,
        )
        return PresignedPost(url=url, max_bytes=max_bytes, fields=fields)


__all__: list[str] = ["_LocalLinksMixin"]
