"""Map the paths a database stores to the buckets the files live in.

A table keeps ``/images/<name>`` or ``/documents/<name>``; something has to
know which bucket that is, whether anyone may read it, and which URL to hand
out. :class:`StoredPathLayout` is that mapping, declared once.
"""

from __future__ import annotations

import mimetypes
import re
import uuid
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from itertools import combinations
from urllib.parse import quote, unquote

from tempest_common.media.media_types import _KNOWN_MEDIA_TYPES
from tempest_common.storage._local_base import LOCAL_META_SUFFIX, _segment_ok
from tempest_common.storage.client import ObjectStorageClient
from tempest_common.storage.object_upload import ObjectUploadStorage

_MAX_KEY_BYTES: int = 1024
"""Longest object key S3 accepts, in UTF-8 bytes."""

_MAX_SEGMENT_BYTES: int = 255 - len(LOCAL_META_SUFFIX)
"""Longest segment the local client can store: Linux file systems cap a file
name at 255 bytes, and the metadata file adds a suffix to it."""

_CONTROL_CHARACTER: re.Pattern[str] = re.compile(r"[\x00-\x1f\x7f]")


def _is_safe_segment(segment: str) -> bool:
    """Tell whether one segment stays a plain name however it is decoded.

    Whatever sits between the stored path and the object, such as a proxy or
    a hand-written URL, may percent-decode it once more than expected. So the
    rule is applied again after each decoding, until decoding changes nothing.

    Args:
        segment (str): What stands between two ``/``.

    Returns:
        bool: ``False`` when the segment, or anything it decodes to, is one
        the local client refuses or holds a ``/`` or a control character.
    """
    while (
        _segment_ok(segment)
        and "/" not in segment
        and _CONTROL_CHARACTER.search(segment) is None
    ):
        decoded = unquote(segment)
        if decoded == segment:
            return True
        segment = decoded
    return False


def check_object_key(key: str) -> str:
    """Refuse a key that is not safe for an S3 or a local object.

    ``/`` separates segments. Every segment must be non-empty, other than
    ``.`` and ``..`` and at most 245 bytes long, with no backslash and no
    ``.meta.json`` suffix, which the local client keeps for itself. Control
    characters and text that is not valid UTF-8 are refused, and the whole
    key takes at most 1024 bytes.

    A segment that breaks those rules once percent-decoded, one or more
    times, is refused too: ``%2e%2e%2fa`` and ``a%2fb``. One that decodes
    into a plain name, such as ``foto%20da%20mae.png``, is accepted.

    Args:
        key (str): The candidate, relative to the bucket.

    Returns:
        str: ``key`` unchanged.

    Raises:
        ValueError: When it is not safe.
    """
    if len(key.encode()) > _MAX_KEY_BYTES or not all(
        len(segment.encode()) <= _MAX_SEGMENT_BYTES and _is_safe_segment(segment)
        for segment in key.split("/")
    ):
        raise ValueError(f"unsafe object key {key!r}")
    return key


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredPathKind:
    """One kind of stored file: where its path points to.

    Attributes:
        path_prefix (str): What the stored path starts with, such as
            ``"/images/"``.
        bucket (str): The bucket that holds the objects.
        key_prefix (str): What the object key starts with inside the bucket.
            Empty (the default) when the bucket holds only this kind; set it
            to share one bucket between kinds.
        public_base_url (str | None): URL at which the bucket's root is
            reachable without a signature (a CDN, a public bucket, a route
            of the app). ``None``, the default, makes the kind private.
    """

    path_prefix: str
    bucket: str
    key_prefix: str = ""
    public_base_url: str | None = None

    def __post_init__(self) -> None:
        """Validate the declaration.

        Raises:
            ValueError: When ``path_prefix`` is not of the form ``/name/``,
                ``bucket`` is empty, ``key_prefix`` is neither empty nor a
                safe name followed by ``/``, or ``public_base_url`` is an
                empty string.
        """
        inner = self.path_prefix[1:-1]
        if self.path_prefix != f"/{inner}/":
            raise ValueError(
                f"path_prefix must start and end with '/', got {self.path_prefix!r}"
            )
        check_object_key(inner)
        if not self.bucket:
            raise ValueError("bucket must not be empty")
        if self.key_prefix:
            if not self.key_prefix.endswith("/"):
                raise ValueError(
                    f"key_prefix must end with '/', got {self.key_prefix!r}"
                )
            check_object_key(self.key_prefix[:-1])
        if self.public_base_url == "":
            raise ValueError("public_base_url must not be empty; None is private")

    @property
    def public(self) -> bool:
        """Whether the files are readable without a signature.

        Returns:
            bool: ``True`` when ``public_base_url`` is set.
        """
        return self.public_base_url is not None


class StoredPathLayout:
    """The kinds of stored files a project has, and what to do with a path.

    Works over any :class:`~tempest_common.storage.ObjectStorageClient`: the
    local one in development and the S3 one in production, with the same
    paths in the database.

    Example:
        >>> layout = StoredPathLayout(
        ...     client,
        ...     {
        ...         "images": StoredPathKind(
        ...             path_prefix="/images/",
        ...             bucket="images",
        ...             public_base_url="https://cdn.example.com/images",
        ...         ),
        ...         "documents": StoredPathKind(
        ...             path_prefix="/documents/", bucket="documents"
        ...         ),
        ...     },
        ... )
        >>> layout.bucket_of("/documents/rg.pdf")
        'documents'

    Attributes:
        kinds (dict[str, StoredPathKind]): The declared kinds, by name.
    """

    def __init__(
        self,
        client: ObjectStorageClient | Callable[[], ObjectStorageClient],
        kinds: Mapping[str, StoredPathKind],
    ) -> None:
        """Declare the layout.

        Args:
            client (ObjectStorageClient | Callable[[], ObjectStorageClient]):
                The object-storage client, or a function that returns it,
                called on every operation.
            kinds (Mapping[str, StoredPathKind]): The kinds, by name.

        Raises:
            ValueError: When there is no kind, or two kinds overlap: one's
                ``path_prefix`` starts with the other's, or both write to
                the same keys of the same bucket. Also when a private kind
                shares its bucket with a public one, whose URL reaches the
                whole bucket.
        """
        if not kinds:
            raise ValueError("declare at least one kind")
        for (name_a, a), (name_b, b) in combinations(kinds.items(), 2):
            if _nested(a.path_prefix, b.path_prefix):
                raise ValueError(
                    f"kinds {name_a!r} and {name_b!r} overlap: "
                    f"{a.path_prefix!r} and {b.path_prefix!r}"
                )
            if a.bucket == b.bucket and _nested(a.key_prefix, b.key_prefix):
                raise ValueError(
                    f"kinds {name_a!r} and {name_b!r} share the bucket "
                    f"{a.bucket!r}: give each its own key_prefix"
                )
            if a.bucket == b.bucket and a.public != b.public:
                raise ValueError(
                    f"kinds {name_a!r} and {name_b!r} share the bucket "
                    f"{a.bucket!r}, but only one is public: use two buckets"
                )
        self.kinds: dict[str, StoredPathKind] = dict(kinds)
        self._uploads: dict[str, ObjectUploadStorage] = {
            name: ObjectUploadStorage(client, bucket=kind.bucket)
            for name, kind in kinds.items()
        }

    @property
    def client(self) -> ObjectStorageClient:
        """The object-storage client the next operation uses.

        Returns:
            ObjectStorageClient: The client.
        """
        return next(iter(self._uploads.values())).client

    async def ensure_buckets(self) -> list[str]:
        """Create the buckets of the declared kinds that do not exist yet.

        :meth:`save` does not create them, and S3 refuses a write to a bucket
        that does not exist. Call this when the service starts; several
        processes may call it at once. It sets no access policy: opening the
        bucket behind a ``public_base_url`` is up to whoever runs the store.

        Returns:
            list[str]: The buckets this call created, in the order of the
            kinds. Empty when all of them existed.

        Raises:
            StorageError: When the store refuses to create a bucket or cannot
                be reached (:class:`StorageUnavailableError`).
        """
        client = self.client
        buckets = dict.fromkeys(kind.bucket for kind in self.kinds.values())
        return [bucket for bucket in buckets if await client.ensure_bucket(bucket)]

    def _kind_named(self, name: str) -> StoredPathKind:
        """Return a declared kind.

        Args:
            name (str): The kind's name.

        Returns:
            StoredPathKind: The kind.

        Raises:
            ValueError: When no kind has that name.
        """
        kind = self.kinds.get(name)
        if kind is None:
            raise ValueError(f"unknown kind {name!r}, declared: {sorted(self.kinds)}")
        return kind

    def find_kind(self, path: str) -> StoredPathKind | None:
        """Return the kind a stored path belongs to, or ``None``.

        For a column that also holds values from outside the layout, such as
        the photo URL of a login provider.

        Args:
            path (str): The stored value.

        Returns:
            StoredPathKind | None: The kind whose ``path_prefix`` starts it,
            or ``None`` when it belongs to none.
        """
        for kind in self.kinds.values():
            if path.startswith(kind.path_prefix):
                return kind
        return None

    def kind_of(self, path: str) -> StoredPathKind:
        """Return the kind a stored path belongs to.

        Args:
            path (str): The stored path.

        Returns:
            StoredPathKind: The kind whose ``path_prefix`` starts it.

        Raises:
            ValueError: When it belongs to none (:meth:`find_kind` returns
                ``None`` instead).
        """
        kind = self.find_kind(path)
        if kind is None:
            raise ValueError(f"stored path matches no declared kind: {path!r}")
        return kind

    def bucket_of(self, path: str) -> str:
        """Return the bucket a stored path lives in.

        Args:
            path (str): The stored path.

        Returns:
            str: The bucket name.

        Raises:
            ValueError: When the path belongs to no kind.
        """
        return self.kind_of(path).bucket

    def key_of(self, path: str) -> str:
        """Return the object key of a stored path, inside its bucket.

        Args:
            path (str): The stored path.

        Returns:
            str: The object key.

        Raises:
            ValueError: When the path belongs to no kind, or the key is not
                safe (:func:`check_object_key`).
        """
        kind = self.kind_of(path)
        return check_object_key(kind.key_prefix + path.removeprefix(kind.path_prefix))

    def path_for(self, kind: str, name: str) -> str:
        """Return the path to store for a file, without writing it.

        For a file that arrives some other way, such as a direct upload to a
        presigned URL.

        Args:
            kind (str): The kind's name.
            name (str): The file's name, relative to the kind.

        Returns:
            str: ``path_prefix`` followed by ``name``.

        Raises:
            ValueError: When the kind is not declared or the name is not
                safe.
        """
        path = f"{self._kind_named(kind).path_prefix}{name}"
        self.key_of(path)
        return path

    def public_url(self, path: str) -> str:
        """Return the permanent URL of a file of a public kind.

        Args:
            path (str): The stored path.

        Returns:
            str: ``public_base_url`` followed by the percent-encoded key.

        Raises:
            ValueError: When the kind is private, or the path is not valid.
        """
        base = self.kind_of(path).public_base_url
        if base is None:
            raise ValueError(f"stored path is private, use link(): {path!r}")
        return f"{base.rstrip('/')}/{quote(self.key_of(path))}"

    async def link(self, path: str, ttl: timedelta = timedelta(hours=1)) -> str:
        """Return a signed URL that opens the file until ``ttl`` runs out.

        Args:
            path (str): The stored path.
            ttl (timedelta): How long the link works; at most 7 days.

        Returns:
            str: The presigned download URL.

        Raises:
            ValueError: When the path is not valid.
        """
        return await self.client.presigned_get_url(
            self.key_of(path), bucket=self.bucket_of(path), expires=ttl
        )

    async def save(
        self,
        kind: str,
        data: bytes,
        content_type: str,
        *,
        name: str | None = None,
    ) -> str:
        """Store a file and return the path to keep in the database.

        Args:
            kind (str): The kind's name.
            data (bytes): The file.
            content_type (str): MIME type stored with the object.
            name (str | None): The file's name, relative to the kind; an
                existing file under it is replaced. ``None`` generates a
                random one, with the extension of ``content_type`` when it
                is a known one.

        Returns:
            str: The stored path, ``path_prefix`` followed by the name.

        Raises:
            ValueError: When the kind is not declared or the name is not
                safe.
            StorageError: When S3 refuses the upload, which includes a bucket
                that does not exist (:meth:`ensure_buckets`).
        """
        path = self.path_for(
            kind, name if name is not None else _random_name(content_type)
        )

        async def _single() -> AsyncIterator[bytes]:
            yield data

        await self._uploads[kind].write_stream(
            self.key_of(path), _single(), content_type=content_type
        )
        return path

    async def find_missing(
        self, paths: Iterable[str], *, skip_unmatched: bool = False
    ) -> list[str]:
        """Return the stored paths whose object is not in its bucket.

        Lists each bucket involved once, whatever the number of paths, and
        compares in memory.

        Args:
            paths (Iterable[str]): The stored paths; duplicates collapse.
            skip_unmatched (bool): Leave out a path that belongs to no kind,
                instead of raising. A path of a declared kind whose key is
                not safe still raises.

        Returns:
            list[str]: The paths with no object, in the order given.

        Raises:
            ValueError: When a path belongs to no kind and
                ``skip_unmatched`` is off, or is not valid.
            StorageError: When S3 refuses the listing, which includes a
                bucket that does not exist. On disk, a bucket that does not
                exist lists nothing, so all of its paths are missing.
        """
        wanted = {
            path: (self.bucket_of(path), self.key_of(path))
            for path in paths
            if not skip_unmatched or self.find_kind(path) is not None
        }
        client = self.client
        present: set[tuple[str, str]] = set()
        for bucket in dict.fromkeys(bucket for bucket, _ in wanted.values()):
            prefixes = [k.key_prefix for k in self.kinds.values() if k.bucket == bucket]
            prefix = prefixes[0] if len(prefixes) == 1 else ""
            keys = await client.list_objects(prefix, bucket=bucket)
            present.update((bucket, key) for key in keys)
        return [path for path, location in wanted.items() if location not in present]


def _nested(first: str, second: str) -> bool:
    """Tell whether one prefix starts with the other.

    Args:
        first (str): A prefix.
        second (str): Another prefix.

    Returns:
        bool: ``True`` when they are equal or one contains the other.
    """
    return first.startswith(second) or second.startswith(first)


def _random_name(content_type: str) -> str:
    """Generate a file name for a MIME type.

    Args:
        content_type (str): The MIME type; parameters are ignored.

    Returns:
        str: 32 hex characters and the extension, when there is one. The
        extension comes from this package's table and the one compiled into
        Python, not from the host's ``/etc/mime.types``.
    """
    bare = content_type.partition(";")[0].strip().lower()
    known = {media_type: suffix for suffix, media_type in _KNOWN_MEDIA_TYPES.items()}
    extension = known.get(bare) or mimetypes.MimeTypes().guess_extension(bare)
    return f"{uuid.uuid4().hex}{extension or ''}"


__all__: list[str] = [
    "StoredPathKind",
    "StoredPathLayout",
    "check_object_key",
]
