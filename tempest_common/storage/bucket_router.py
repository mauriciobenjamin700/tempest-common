"""One S3 credential per bucket behind a single storage client.

Some S3-compatible stores bind every access key to one bucket: the key made
for public images cannot read private documents.
:class:`BucketRoutedS3Client` is an :class:`AsyncS3Client` whose every
bucket-scoped call is signed with the credential of the bucket it names,
falling back on the primary credential for any bucket without one.

The settings model ``StorageBucketCredential`` stays in
``tempest-fastapi-sdk``; this module declares the minimal
:class:`BucketCredentialLike` protocol that it satisfies structurally.
"""

from __future__ import annotations

import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from pydantic import SecretStr

from tempest_common.storage.s3_client import AsyncS3Client

if TYPE_CHECKING:
    from minio import Minio


class BucketCredentialLike(Protocol):
    """Minimal credential shape :class:`BucketRoutedS3Client` reads.

    ``tempest_fastapi_sdk.settings.storage_credential.StorageBucketCredential``
    satisfies this protocol without inheriting from it.
    """

    @property
    def access_key(self) -> str:
        """Return the S3 access key for the bucket.

        Returns:
            str: Non-empty access key.
        """
        ...

    @property
    def secret_key(self) -> SecretStr:
        """Return the S3 secret key wrapped in :class:`pydantic.SecretStr`.

        Returns:
            SecretStr: Non-empty secret key.
        """
        ...


class BucketRoutedS3Client(AsyncS3Client):
    """An :class:`AsyncS3Client` that signs each bucket with its own key.

    The constructor arguments describe the primary credential, which answers
    every bucket missing from ``bucket_credentials``; each listed bucket
    gets a client with only its keys swapped.

    :meth:`copy_object` uses server-side copy when both buckets share the
    same credential, and streams through a temporary file across different
    credentials.
    """

    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        *,
        bucket_credentials: Mapping[str, BucketCredentialLike],
        default_bucket: str = "uploads",
        secure: bool = False,
        region: str = "us-east-1",
        session_token: str | None = None,
        public_endpoint: str | None = None,
        public_secure: bool | None = None,
        accel_redirect: bool = False,
        accel_prefix: str = "/_bucket/",
        enabled: bool = True,
    ) -> None:
        """Initialize the primary client and one client per listed bucket.

        Args:
            endpoint (str): ``host[:port]`` without scheme.
            access_key (str): Primary access key.
            secret_key (str): Primary secret key.
            bucket_credentials (Mapping[str, BucketCredentialLike]): Bucket
                name to the credential that reaches it.
            default_bucket (str): Bucket of a call that names none.
            secure (bool): Use HTTPS when ``True``.
            region (str): S3 region.
            session_token (str | None): STS session token of the primary
                credential only.
            public_endpoint (str | None): Split-endpoint host presigned URLs
                are signed against.
            public_secure (bool | None): HTTPS for ``public_endpoint``.
            accel_redirect (bool): Delivery mode read by the SDK's
                ``serve_object``.
            accel_prefix (str): Internal nginx location of
                ``X-Accel-Redirect``.
            enabled (bool): ``False`` skips building per-bucket clients.

        Raises:
            ValueError: When a bucket name in ``bucket_credentials`` is
                empty, or ``accel_prefix`` does not start with ``/``.
            ImportError: When ``minio`` is not installed and ``enabled`` is
                ``True``.
        """
        super().__init__(
            endpoint,
            access_key,
            secret_key,
            default_bucket=default_bucket,
            secure=secure,
            region=region,
            session_token=session_token,
            public_endpoint=public_endpoint,
            public_secure=public_secure,
            accel_redirect=accel_redirect,
            accel_prefix=accel_prefix,
            enabled=enabled,
        )
        if any(not bucket for bucket in bucket_credentials):
            raise ValueError("bucket_credentials has an empty bucket name")
        self._routes: dict[str, AsyncS3Client] = {}
        if not enabled:
            return
        for bucket, credential in bucket_credentials.items():
            self._routes[bucket] = AsyncS3Client(
                endpoint,
                credential.access_key,
                credential.secret_key.get_secret_value(),
                default_bucket=bucket,
                secure=secure,
                region=region,
                public_endpoint=public_endpoint,
                public_secure=public_secure,
                accel_redirect=accel_redirect,
                accel_prefix=accel_prefix,
            )

    @property
    def routed_buckets(self) -> frozenset[str]:
        """Return the buckets that have a credential of their own.

        Returns:
            frozenset[str]: Bucket names; empty when ``enabled=False``.
        """
        return frozenset(self._routes)

    def _client_for(self, bucket: str) -> Minio:
        """Return the client of ``bucket``'s credential, or the primary one.

        Args:
            bucket (str): Resolved bucket name.

        Returns:
            Minio: The client signed for ``bucket``.
        """
        route = self._routes.get(bucket)
        if route is None:
            return super()._client_for(bucket)
        return route.client

    def _presign_client_for(self, bucket: str) -> Minio:
        """Return the signer of ``bucket``'s credential, or the primary one.

        Args:
            bucket (str): Resolved bucket name.

        Returns:
            Minio: The signing client for ``bucket``.
        """
        route = self._routes.get(bucket)
        if route is None:
            return super()._presign_client_for(bucket)
        return route._presign_client_for(bucket)

    async def copy_object(
        self,
        source_key: str,
        dest_key: str,
        *,
        source_bucket: str | None = None,
        dest_bucket: str | None = None,
    ) -> str:
        """Copy an object, across credentials when the buckets need it.

        Both buckets on the same credential use server-side copy; different
        credentials download to a temporary file and re-upload carrying
        ``Content-Type`` and user metadata.

        Args:
            source_key (str): Source object key.
            dest_key (str): Destination object key.
            source_bucket (str | None): Source bucket; defaults to
                ``default_bucket``.
            dest_bucket (str | None): Destination bucket; defaults to
                ``default_bucket``.

        Returns:
            str: ETag of the copied object (quotes stripped).

        Raises:
            StorageObjectNotFoundError: When the source is missing.
            StorageError: When either side refuses or cannot be reached.
            IntegrationDisabledError: When built with ``enabled=False``.
        """
        source = self._bucket(source_bucket)
        dest = self._bucket(dest_bucket)
        if self._client_for(source) is self._client_for(dest):
            return await super().copy_object(
                source_key,
                dest_key,
                source_bucket=source,
                dest_bucket=dest,
            )
        stat = await self.stat_object(source_key, bucket=source)
        with tempfile.TemporaryDirectory(prefix="tempest-copy-") as workdir:
            path = Path(workdir) / "object"
            await self.fget_object(source_key, path, bucket=source)
            return await self.fput_object(
                dest_key,
                path,
                bucket=dest,
                content_type=stat.content_type or "application/octet-stream",
                metadata=stat.metadata or None,
            )


__all__: list[str] = ["BucketCredentialLike", "BucketRoutedS3Client"]
