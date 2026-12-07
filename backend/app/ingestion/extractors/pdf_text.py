import fitz  # PyMuPDF

from app.ingestion.extractors.base import CorruptedDocumentError, RawTextBlock, RawWarning


def extract_pdf_text(
    data: bytes, min_chars_per_page: int = 20
) -> tuple[list[RawTextBlock], list[RawWarning], int]:
    """Extract digital text blocks and bounding boxes from a PDF using PyMuPDF.

    Returns (text_blocks, warnings, page_count).
    """
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise CorruptedDocumentError(f"Failed to open PDF with PyMuPDF: {exc}") from exc

    blocks: list[RawTextBlock] = []
    warnings: list[RawWarning] = []
    page_count = len(doc)

    try:
        if page_count == 0:
            warnings.append(
                RawWarning(
                    check_name="TEXT_COMPLETENESS",
                    severity="ERROR",
                    message="PDF has 0 pages.",
                )
            )
            return blocks, warnings, 0

        for page_idx in range(page_count):
            page = doc[page_idx]
            page_num = page_idx + 1
            raw_blocks = page.get_text("blocks")
            page_chars = 0
            block_seq = 0

            for blk in raw_blocks:
                # blk: (x0, y0, x1, y1, text, block_no, block_type)
                if len(blk) < 7 or blk[6] != 0:  # skip image blocks
                    continue
                text = (blk[4] or "").strip()
                if not text:
                    continue
                block_seq += 1
                page_chars += len(text)
                bbox = [round(float(blk[0]), 2), round(float(blk[1]), 2), round(float(blk[2]), 2), round(float(blk[3]), 2)]
                blocks.append(
                    RawTextBlock(
                        page_number=page_num,
                        block_index=block_seq,
                        text=text,
                        bounding_box=bbox,
                        extraction_method="PDF_TEXT_PYMUPDF",
                        confidence=0.98,
                    )
                )

            if page_chars < min_chars_per_page:
                warnings.append(
                    RawWarning(
                        check_name="EMPTY_OR_SCANNED_PAGE",
                        severity="WARNING",
                        message=f"Page {page_num} has only {page_chars} digital characters; OCR may be required.",
                        page_number=page_num,
                        details={"char_count": page_chars},
                    )
                )
    finally:
        doc.close()

    return blocks, warnings, page_count
