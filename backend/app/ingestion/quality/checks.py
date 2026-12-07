from collections import Counter
import re

from app.ingestion.extractors.base import RawFact, RawGeometry, RawTable, RawTextBlock, RawWarning
from app.ingestion.extractors.excel import parse_numeric_and_unit

_CROSS_REF_RE = re.compile(
    r"\b(Schedule[\s_-]*[A-D]|Plan\s*&\s*Profile|TCS|GAD|IRC[:\s-]*\d+|MoRTH)\b",
    re.I,
)


def extract_table_candidate_facts(tables: list[RawTable]) -> list[RawFact]:
    """Extract candidate numeric/unit facts from PDF tables (Excel cells are already extracted)."""
    facts: list[RawFact] = []
    for tbl in tables:
        if tbl.extraction_method == "EXCEL_OPENPYXL":
            continue
        for r_idx, row in enumerate(tbl.rows, start=1):
            row_label = next(
                (cell for cell in row if cell and parse_numeric_and_unit(cell)[0] is None),
                None,
            )
            for c_idx, val in enumerate(row, start=1):
                if not val:
                    continue
                num_val, unit = parse_numeric_and_unit(val)
                if num_val is not None:
                    col_name = tbl.headers[c_idx - 1] if c_idx - 1 < len(tbl.headers) else f"col_{c_idx}"
                    facts.append(
                        RawFact(
                            fact_type="PDF_TABLE_CELL",
                            parameter_name=col_name[:128],
                            raw_value=val,
                            numeric_value=num_val,
                            unit=unit,
                            page_number=tbl.page_number,
                            table_number=tbl.table_number,
                            row_index=r_idx,
                            column_index=c_idx,
                            bounding_box=tbl.bounding_box,
                            context={"headers": tbl.headers, "row_index": r_idx, "row_label": row_label},
                            extraction_method=tbl.extraction_method,
                            confidence=tbl.confidence,
                        )
                    )
    return facts


def run_quality_checks(
    text_blocks: list[RawTextBlock],
    tables: list[RawTable],
    facts: list[RawFact],
    existing_warnings: list[RawWarning],
    geometries: list[RawGeometry] | None = None,
) -> list[RawWarning]:
    """Run Stage 1 extraction-quality checks (completeness, traceability, duplicates, cross-refs)."""
    warnings = list(existing_warnings)

    # 1. Traceability check
    missing_trace = 0
    for blk in text_blocks:
        if blk.page_number is None:
            missing_trace += 1
    for tbl in tables:
        if tbl.page_number is None and not tbl.sheet_name:
            missing_trace += 1
    for fct in facts:
        if fct.page_number is None and not fct.sheet_name:
            missing_trace += 1
    for geom in geometries or []:
        if geom.page_number is None and not geom.wkt:
            missing_trace += 1

    if missing_trace > 0:
        warnings.append(
            RawWarning(
                check_name="PAGE_TRACEABILITY",
                severity="ERROR",
                message=f"{missing_trace} extracted items are missing page, worksheet, or spatial provenance.",
                details={"missing_count": missing_trace},
            )
        )

    # 2. Unit detection check on numeric facts without detected units
    unitless_count = sum(1 for f in facts if f.numeric_value is not None and not f.unit)
    if facts and unitless_count > 0:
        warnings.append(
            RawWarning(
                check_name="UNIT_DETECTION",
                severity="INFO",
                message=f"{unitless_count} of {len(facts)} numeric facts have no explicit unit suffix.",
                details={"unitless_count": unitless_count, "total_facts": len(facts)},
            )
        )

    # 3. Duplicate text block detection (ignore short headers/footers < 40 chars)
    long_texts = [
        " ".join(b.text.split()) for b in text_blocks if len(b.text.strip()) >= 40
    ]
    dup_counts = {txt: cnt for txt, cnt in Counter(long_texts).items() if cnt > 1}
    if dup_counts:
        warnings.append(
            RawWarning(
                check_name="DUPLICATE_CONTENT",
                severity="INFO",
                message=f"Detected {len(dup_counts)} repeated text block(s) across pages/slides.",
                details={"duplicate_blocks": len(dup_counts)},
            )
        )

    # 4. Cross-reference detection (mentions of Schedules, Drawings, IRC/MoRTH)
    refs_found: set[str] = set()
    for blk in text_blocks:
        for match in _CROSS_REF_RE.finditer(blk.text):
            refs_found.add(match.group(1).strip())
    if refs_found:
        warnings.append(
            RawWarning(
                check_name="CROSS_REFERENCE_DETECTED",
                severity="INFO",
                message=f"Detected {len(refs_found)} cross-reference(s) to schedules, drawings, or codes.",
                details={"references": sorted(refs_found)[:20]},
            )
        )

    return warnings
