from app.ingestion.extractors.base import RawFact, RawTable, RawTextBlock, RawWarning
from app.ingestion.extractors.excel import parse_numeric_and_unit


def extract_table_candidate_facts(tables: list[RawTable]) -> list[RawFact]:
    """Extract candidate numeric/unit facts from PDF tables (Excel cells are already extracted)."""
    facts: list[RawFact] = []
    for tbl in tables:
        if tbl.extraction_method == "EXCEL_OPENPYXL":
            continue
        for r_idx, row in enumerate(tbl.rows, start=1):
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
                            context={"headers": tbl.headers, "row_index": r_idx},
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
) -> list[RawWarning]:
    """Run Stage 1 extraction-quality checks (completeness, traceability, unit ambiguity)."""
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

    if missing_trace > 0:
        warnings.append(
            RawWarning(
                check_name="PAGE_TRACEABILITY",
                severity="ERROR",
                message=f"{missing_trace} extracted items are missing page or worksheet provenance.",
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

    return warnings
