from dataclasses import dataclass
from datetime import date, datetime
import re

NORMALIZATION_VERSION = "norm-v1"

# Conversion factors to canonical unit per category
_LENGTH_TO_MM: dict[str, float] = {
    "mm": 1.0,
    "millimetre": 1.0,
    "millimetres": 1.0,
    "millimeter": 1.0,
    "millimeters": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "metre": 1000.0,
    "metres": 1000.0,
    "meter": 1000.0,
    "meters": 1000.0,
    "km": 1_000_000.0,
}

_LENGTH_TO_M: dict[str, float] = {k: v / 1000.0 for k, v in _LENGTH_TO_MM.items()}

_AREA_TO_M2: dict[str, float] = {
    "m2": 1.0,
    "sqm": 1.0,
    "sq.m": 1.0,
    "ha": 10_000.0,
    "hectare": 10_000.0,
    "hectares": 10_000.0,
}

_VOLUME_TO_M3: dict[str, float] = {
    "m3": 1.0,
    "cum": 1.0,
}

_WEIGHT_TO_KG: dict[str, float] = {
    "kg": 1.0,
    "t": 1000.0,
    "tonne": 1000.0,
    "tonnes": 1000.0,
}

_CURRENCY_TO_INR: dict[str, float] = {
    "inr": 1.0,
    "rs": 1.0,
    "lakh": 100_000.0,
    "lakhs": 100_000.0,
    "crore": 10_000_000.0,
    "crores": 10_000_000.0,
}

_SPEED_UNITS = {"km/h": "km/h", "kmph": "km/h"}
_TRAFFIC_UNITS = {"vpd": "vehicles_per_day", "vehicles_per_day": "vehicles_per_day", "pcu": "pcu"}


@dataclass(frozen=True)
class NormalizedMeasurement:
    original_value: str
    normalized_value: float
    normalized_unit: str
    data_type: str = "DECIMAL"
    normalization_version: str = NORMALIZATION_VERSION


def normalize_measurement(
    value: float,
    unit: str | None,
    category: str = "length_mm",
    original_value: str | None = None,
) -> NormalizedMeasurement:
    """Normalize an engineering quantity into a canonical unit for its category."""
    u = (unit or "").strip().lower()
    orig = original_value if original_value is not None else f"{value} {unit or ''}".strip()

    if category == "length_mm":
        if u not in _LENGTH_TO_MM:
            raise ValueError(f"Unsupported length unit for mm normalization: '{unit}'")
        return NormalizedMeasurement(orig, round(value * _LENGTH_TO_MM[u], 4), "mm")

    if category == "length_m":
        if u not in _LENGTH_TO_M:
            raise ValueError(f"Unsupported length unit for m normalization: '{unit}'")
        return NormalizedMeasurement(orig, round(value * _LENGTH_TO_M[u], 4), "m")

    if category == "area":
        if u not in _AREA_TO_M2:
            raise ValueError(f"Unsupported area unit: '{unit}'")
        return NormalizedMeasurement(orig, round(value * _AREA_TO_M2[u], 4), "m2")

    if category == "volume":
        if u not in _VOLUME_TO_M3:
            raise ValueError(f"Unsupported volume unit: '{unit}'")
        return NormalizedMeasurement(orig, round(value * _VOLUME_TO_M3[u], 4), "m3")

    if category == "weight":
        if u not in _WEIGHT_TO_KG:
            raise ValueError(f"Unsupported weight unit: '{unit}'")
        return NormalizedMeasurement(orig, round(value * _WEIGHT_TO_KG[u], 4), "kg")

    if category == "speed":
        if u not in _SPEED_UNITS:
            raise ValueError(f"Unsupported speed unit: '{unit}'")
        return NormalizedMeasurement(orig, float(value), _SPEED_UNITS[u])

    if category == "traffic":
        norm_u = _TRAFFIC_UNITS.get(u, "vehicles_per_day" if not u else "")
        if not norm_u:
            raise ValueError(f"Unsupported traffic unit: '{unit}'")
        return NormalizedMeasurement(orig, float(value), norm_u, data_type="INTEGER" if float(value).is_integer() else "DECIMAL")

    if category == "currency":
        norm_factor = _CURRENCY_TO_INR.get(u, 1.0 if not u else None)
        if norm_factor is None:
            raise ValueError(f"Unsupported currency unit: '{unit}'")
        return NormalizedMeasurement(orig, round(value * norm_factor, 2), "INR")

    raise ValueError(f"Unknown normalization category: '{category}'")


def normalize_date_iso(raw_date: str) -> str:
    """Parse common DPR date formats into ISO 8601 (YYYY-MM-DD)."""
    cleaned = raw_date.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return date.fromisoformat(cleaned).isoformat()
