"""The time zone of each Brazilian federative unit.

Apart from :mod:`tempest_common.utils.local_time` because it needs
:mod:`tempest_common.br`, which ``tempest_common.utils`` loads only when
:func:`timezone_for_uf` is used.
"""

from typing import Final
from zoneinfo import ZoneInfo

from tempest_common.br import UFEnum, normalize_uf

_UF_TIMEZONES: Final[dict[UFEnum, str]] = {
    UFEnum.AC: "America/Rio_Branco",
    UFEnum.AL: "America/Maceio",
    UFEnum.AM: "America/Manaus",
    UFEnum.AP: "America/Belem",
    UFEnum.BA: "America/Bahia",
    UFEnum.CE: "America/Fortaleza",
    UFEnum.DF: "America/Sao_Paulo",
    UFEnum.ES: "America/Sao_Paulo",
    UFEnum.GO: "America/Sao_Paulo",
    UFEnum.MA: "America/Fortaleza",
    UFEnum.MG: "America/Sao_Paulo",
    UFEnum.MS: "America/Campo_Grande",
    UFEnum.MT: "America/Cuiaba",
    UFEnum.PA: "America/Belem",
    UFEnum.PB: "America/Fortaleza",
    UFEnum.PE: "America/Recife",
    UFEnum.PI: "America/Fortaleza",
    UFEnum.PR: "America/Sao_Paulo",
    UFEnum.RJ: "America/Sao_Paulo",
    UFEnum.RN: "America/Fortaleza",
    UFEnum.RO: "America/Porto_Velho",
    UFEnum.RR: "America/Boa_Vista",
    UFEnum.RS: "America/Sao_Paulo",
    UFEnum.SC: "America/Sao_Paulo",
    UFEnum.SE: "America/Maceio",
    UFEnum.SP: "America/Sao_Paulo",
    UFEnum.TO: "America/Araguaina",
}
"""IANA key of the zone of each unit's capital.

Read from the ``BR`` lines of the ``zone1970.tab`` of tzdata 2026f. Three units
have a second zone there: ``AM`` (``America/Eirunepe``, west), ``PA``
(``America/Santarem``, west) and ``PE`` (``America/Noronha``, islands).
"""


def timezone_for_uf(uf: str | UFEnum) -> ZoneInfo:
    """Return the time zone of a Brazilian federative unit's capital.

    Three units have more than one IANA zone, and the capital's is the one
    returned: ``AM`` answers Manaus (UTC-4), not the west of the state
    (``America/Eirunepe``, UTC-5); ``PE`` answers Recife (UTC-3), not Fernando
    de Noronha (``America/Noronha``, UTC-2); ``PA`` answers Belém, whose clock
    matches Santarém's today. For a place outside the capital's zone, pass its
    IANA key to the functions that take a zone.

    Args:
        uf (str | UFEnum): The acronym (any case) or :class:`UFEnum`.

    Returns:
        ZoneInfo: The zone.

    Raises:
        ValidationValueError: ``INVALID_UF`` when ``uf`` is not a known unit.

    Examples:
        >>> timezone_for_uf("mt").key
        'America/Cuiaba'
    """
    return ZoneInfo(_UF_TIMEZONES[normalize_uf(uf)])


__all__: list[str] = [
    "timezone_for_uf",
]
