import io

import pdfplumber

from app.ingestion.extractors.base import CorruptedDocumentError, RawTable, RawWarning


def _clean_cell(val: object) -> str | None:
    if val is None:
        return None
    text = str(val).strip()
    return text if text != "" else None


def extract_pdf_tables(data: bytes) -> tuple[list[RawTable], list[RawWarning]]:
    """Extract structured tables from a PDF using pdfplumber."""
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:
        raise CorruptedDocumentError(f"Failed to open PDF with pdfplumber: {exc}") from exc

    tables: list[RawTable] = []
    warnings: list[RawWarning] = []

    try:
        for page_idx, page in enumerate(pdf.pages):
            page_num = page_idx + 1
            found_tables = page.find_tables()
            for t_idx, table_obj in enumerate(found_tables, start=1):
                raw_rows = table_obj.extract() or []
                if not raw_rows:
                    continue

                cleaned_rows = [[_clean_cell(c) for c in row] for row in raw_rows]
                headers = [c or f"col_{i + 1}" for i, c in enumerate(cleaned_rows[0])]
                body_rows = cleaned_rows[1:] if len(cleaned_rows) > 1 else []
                expected_cols = len(headers)

                # Check for ragged rows (table integrity)
                ragged = [
                    r_idx + 2
                    for r_idx, row in enumerate(body_rows)
                    if len(row) != expected_cols
                ]
                if ragged:
                    warnings.append(
                        RawWarning(
                            check_name="TABLE_INTEGRITY",
                            severity="WARNING",
                            message=f"Page {page_num} table {t_idx} has ragged row lengths on rows {ragged}.",
                            page_number=page_num,
                            details={"table_number": t_idx, "ragged_rows": ragged},
                        )
                    )

                bbox = [round(float(v), 2) for v in table_obj.bbox] if table_obj.bbox else None
                tables.append(
                    RawTable(
                        page_number=page_num,
                        table_number=t_idx,
                        headers=headers,
                        rows=body_rows,
                        bounding_box=bbox,
                        extraction_method="PDF_TABLE_PDFPLUMBER",
                        confidence=0.95 if not ragged else 0.78,
                    )
                )
    finally:
        pdf.close()

    return tables, warnings
