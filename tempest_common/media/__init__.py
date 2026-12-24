"""Media types and magic-byte sniffing, independent of the host and framework.

:func:`sniff_mime` tells what a file actually is from its first bytes (JPEG,
PNG, GIF, BMP, WebP, HEIC, PDF); :func:`sniff_audio` does it for audio (WAV,
Ogg, WebM, MP4/M4A, MP3, AAC, AMR); :func:`guess_media_type` answers from the
file name without depending on ``/etc/mime.types``; :class:`ImageMediaTypeEnum`
is a Pydantic-ready enum of the image types whose bytes can be verified.
:class:`InvalidFileTypeError` is what code that refuses a file for its type
raises.
"""

from tempest_common.media.errors import InvalidFileTypeError as InvalidFileTypeError
from tempest_common.media.media_types import DOCX_MEDIA_TYPE as DOCX_MEDIA_TYPE
from tempest_common.media.media_types import PPTX_MEDIA_TYPE as PPTX_MEDIA_TYPE
from tempest_common.media.media_types import XLSX_MEDIA_TYPE as XLSX_MEDIA_TYPE
from tempest_common.media.media_types import (
    ImageMediaTypeEnum as ImageMediaTypeEnum,
)
from tempest_common.media.media_types import guess_media_type as guess_media_type
from tempest_common.media.sniff import HEIC_BRANDS as HEIC_BRANDS
from tempest_common.media.sniff import (
    HEIF_STRUCTURAL_BRANDS as HEIF_STRUCTURAL_BRANDS,
)
from tempest_common.media.sniff import SNIFFABLE_MIMETYPES as SNIFFABLE_MIMETYPES
from tempest_common.media.sniff import sniff_mime as sniff_mime
from tempest_common.media.sniff_audio import (
    SNIFFABLE_AUDIO_MIMETYPES as SNIFFABLE_AUDIO_MIMETYPES,
)
from tempest_common.media.sniff_audio import (
    canonical_audio_mime as canonical_audio_mime,
)
from tempest_common.media.sniff_audio import sniff_audio as sniff_audio

__all__: list[str] = [
    "DOCX_MEDIA_TYPE",
    "HEIC_BRANDS",
    "HEIF_STRUCTURAL_BRANDS",
    "PPTX_MEDIA_TYPE",
    "SNIFFABLE_AUDIO_MIMETYPES",
    "SNIFFABLE_MIMETYPES",
    "XLSX_MEDIA_TYPE",
    "ImageMediaTypeEnum",
    "InvalidFileTypeError",
    "canonical_audio_mime",
    "guess_media_type",
    "sniff_audio",
    "sniff_mime",
]
