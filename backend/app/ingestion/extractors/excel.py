import io
import re

import openpyxl
from openpyxl.utils import get_column_letter

from app.ingestion.extractors.base import CorruptedDocumentError, RawFact, RawTable, RawWarning

_NUM_UNIT_RE = re.compile(
    r"^\s*([-+]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(mm|cm|m|km|km/h|kmph|m2|m3|ha|kg|tonnes|t|inr|rs|%|pcu|msa|vpd)?\s*$",
    re.I,
)


def parse_numeric_and_unit(raw: str) -> tuple[float | None, str | None]:
    """Parse simple numeric value and optional unit from a cell string."""
    match = _NUM_UNIT_RE.match(raw)
    if not match:
        return None, None
    num_str = match.group(1).replace(",", "")
    unit = match.group(2)
    try:
        return float(num_str), unit.lower() if unit else None
    except ValueError:
        return None, None


def extract_excel(data: bytes) -> tuple[list[RawTable], list[RawFact], list[RawWarning]]:
    """Extract worksheets, headers, rows, and candidate cell facts from an Excel workbook."""
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=False)
    except Exception as exc:
        raise CorruptedDocumentError(f"Failed to open Excel workbook: {exc}") from exc

    tables: list[RawTable] = []
    facts: list[RawFact] = []
    warnings: list[RawWarning] = []

    try:
        if not wb.sheetnames:
            warnings.append(
                RawWarning(
                    check_name="TEXT_COMPLETENESS",
                    severity="ERROR",
                    message="Excel workbook contains no worksheets.",
                )
            )
            return tables, facts, warnings

        for sheet_idx, sheet_name in enumerate(wb.sheetnames, start=1):
            ws = wb[sheet_name]
            all_rows: list[list[str | None]] = []
            for row in ws.iter_rows(values_only=True):
                cleaned = [str(c).strip() if c is not None and str(c).strip() != "" else None for c in row]
                if any(c is not None for c in cleaned):
                    all_rows.append(cleaned)

            if not all_rows:
                warnings.append(
                    RawWarning(
                        check_name="EMPTY_WORKSHEET",
                        severity="INFO",
                        message=f"Worksheet '{sheet_name}' is empty.",
                        sheet_name=sheet_name,
                    )
                )
                continue

            headers = [c or f"col_{i + 1}" for i, c in enumerate(all_rows[0])]
            body_rows = all_rows[1:]
            tables.append(
                RawTable(
                    table_number=sheet_idx,
                    sheet_name=sheet_name,
                    headers=headers,
                    rows=body_rows,
                    extraction_method="EXCEL_OPENPYXL",
                    confidence=0.99,
                )
            )

            # Extract candidate numeric/unit facts with exact cell coordinates
            for r_offset, row in enumerate(body_rows, start=2):
                row_label = next(
                    (cell for cell in row if cell and parse_numeric_and_unit(cell)[0] is None),
                    None,
                )
                for c_idx, val in enumerate(row, start=1):
                    if val is None:
                        continue
                    num_val, unit = parse_numeric_and_unit(val)
                    if num_val is not None:
                        col_name = headers[c_idx - 1] if c_idx - 1 < len(headers) else f"col_{c_idx}"
                        cell_ref = f"{get_column_letter(c_idx)}{r_offset}"
                        facts.append(
                            RawFact(
                                fact_type="EXCEL_CELL",
                                parameter_name=col_name[:128],
                                raw_value=val,
                                numeric_value=num_val,
                                unit=unit,
                                sheet_name=sheet_name,
                                table_number=sheet_idx,
                                row_index=r_offset,
                                column_index=c_idx,
                                cell_ref=cell_ref,
                                context={"sheet": sheet_name, "header": col_name, "row_label": row_label},
                                extraction_method="EXCEL_OPENPYXL",
                                confidence=0.99,
                            )
                        )
    finally:
        wb.close()

    return tables, facts, warnings
