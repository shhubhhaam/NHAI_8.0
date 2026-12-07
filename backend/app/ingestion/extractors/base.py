from dataclasses import dataclass, field
from typing import Any


class CorruptedDocumentError(Exception):
    """Raised when a document cannot be opened or parsed."""


@dataclass
class RawTextBlock:
    page_number: int
    block_index: int
    text: str
    bounding_box: list[float] | None = None
    section_heading: str | None = None
    extraction_method: str = "PDF_TEXT"
    confidence: float = 0.98


@dataclass
class RawTable:
    table_number: int
    headers: list[str]
    rows: list[list[str | None]]
    page_number: int | None = None
    sheet_name: str | None = None
    bounding_box: list[float] | None = None
    extraction_method: str = "TABLE_EXTRACTION"
    confidence: float = 0.95


@dataclass
class RawFact:
    fact_type: str
    parameter_name: str
    raw_value: str
    numeric_value: float | None = None
    unit: str | None = None
    page_number: int | None = None
    sheet_name: str | None = None
    table_number: int | None = None
    row_index: int | None = None
    column_index: int | None = None
    cell_ref: str | None = None
    bounding_box: list[float] | None = None
    context: dict[str, Any] = field(default_factory=dict)
    extraction_method: str = "CELL_EXTRACTION"
    confidence: float = 0.95


@dataclass
class RawGeometry:
    geometry_type: str
    feature_name: str | None = None
    wkt: str | None = None
    srid: int = 4326
    page_number: int | None = None
    bounding_box: list[float] | None = None
    properties: dict[str, Any] = field(default_factory=dict)
    extraction_method: str = "GEOSPATIAL"
    confidence: float = 0.95


@dataclass
class RawWarning:
    check_name: str
    severity: str  # INFO | WARNING | ERROR
    message: str
    page_number: int | None = None
    sheet_name: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
