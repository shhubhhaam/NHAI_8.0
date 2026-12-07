import re

import pymupdf

from app.ingestion.extractors.base import CorruptedDocumentError, RawFact, RawGeometry, RawWarning

_CHAINAGE_RE = re.compile(r"\b(\d{1,4}\+\d{3}(?:\.\d+)?)\b")


def extract_drawing_vectors(
    data: bytes, max_pages: int = 50
) -> tuple[list[RawGeometry], list[RawFact], list[RawWarning]]:
    """Extract vector path summaries and chainage annotations from engineering drawing PDFs."""
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise CorruptedDocumentError(f"Failed to open drawing PDF: {exc}") from exc

    geometries: list[RawGeometry] = []
    facts: list[RawFact] = []
    warnings: list[RawWarning] = []

    try:
        total_pages = len(doc)
        pages_to_scan = min(total_pages, max_pages)
        if total_pages > max_pages:
            warnings.append(
                RawWarning(
                    check_name="DRAWING_PAGE_LIMIT",
                    severity="INFO",
                    message=f"Drawing has {total_pages} pages; vector summary scanned first {max_pages} pages.",
                    details={"total_pages": total_pages, "scanned_pages": pages_to_scan},
                )
            )

        for idx in range(pages_to_scan):
            page = doc[idx]
            page_num = idx + 1
            drawings = page.get_drawings()
            if drawings:
                geometries.append(
                    RawGeometry(
                        feature_name=f"Page {page_num} Vector Layer",
                        geometry_type="VECTOR_SUMMARY",
                        page_number=page_num,
                        bounding_box=[0.0, 0.0, float(page.rect.width), float(page.rect.height)],
                        properties={"vector_path_count": len(drawings), "page_number": page_num},
                        extraction_method="PDF_VECTOR_PYMUPDF",
                        confidence=0.92,
                    )
                )

            # Scan drawing text annotations for chainage markers (e.g. 118+745)
            page_text = page.get_text("text") or ""
            for match in _CHAINAGE_RE.finditer(page_text):
                ch_str = match.group(1)
                facts.append(
                    RawFact(
                        fact_type="DRAWING_CHAINAGE_ANNOTATION",
                        parameter_name="chainage",
                        raw_value=ch_str,
                        page_number=page_num,
                        context={"page_number": page_num},
                        extraction_method="PDF_DRAWING_ANNOTATION",
                        confidence=0.90,
                    )
                )
    finally:
        doc.close()

    return geometries, facts, warnings
