from dataclasses import dataclass
import re

_PLUS_CHAINAGE_RE = re.compile(r"^\s*(?:km\s*)?(\d{1,4})\s*\+\s*(\d{1,3}(?:\.\d+)?)\s*$", re.I)


@dataclass(frozen=True)
class NormalizedChainage:
    original: str
    chainage_m: int
    alignment_reference: str  # EXISTING | PROPOSED | UNKNOWN


def parse_chainage(raw: str, alignment_reference: str = "PROPOSED") -> NormalizedChainage:
    """Convert NHAI chainage strings like '118+745' into integer metres (118745 m)
    while retaining the original string and alignment reference.
    """
    cleaned = raw.strip()
    match = _PLUS_CHAINAGE_RE.match(cleaned)
    if not match:
        raise ValueError(f"Invalid chainage format: '{raw}'")
    km_part = int(match.group(1))
    m_part = float(match.group(2))
    total_m = int(round(km_part * 1000 + m_part))
    return NormalizedChainage(
        original=cleaned,
        chainage_m=total_m,
        alignment_reference=alignment_reference.upper(),
    )
