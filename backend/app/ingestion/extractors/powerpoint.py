import io

from pptx import Presentation

from app.ingestion.extractors.base import CorruptedDocumentError, RawTable, RawTextBlock, RawWarning


def extract_pptx(data: bytes) -> tuple[list[RawTextBlock], list[RawTable], list[RawWarning]]:
    """Extract slide text, speaker notes, and tables from a PowerPoint (.pptx) file."""
    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise CorruptedDocumentError(f"Failed to open PowerPoint presentation: {exc}") from exc

    blocks: list[RawTextBlock] = []
    tables: list[RawTable] = []
    warnings: list[RawWarning] = []
    table_seq = 0

    for slide_idx, slide in enumerate(prs.slides, start=1):
        slide_title: str | None = None
        if slide.shapes.title and slide.shapes.title.text:
            slide_title = slide.shapes.title.text.strip()

        block_seq = 0
        for shape in slide.shapes:
            if shape.has_text_frame:
                text = "\n".join(
                    p.text.strip() for p in shape.text_frame.paragraphs if p.text and p.text.strip()
                ).strip()
                if text:
                    block_seq += 1
                    blocks.append(
                        RawTextBlock(
                            page_number=slide_idx,
                            block_index=block_seq,
                            section_heading=slide_title,
                            text=text,
                            extraction_method="PPTX_PYTHON_PPTX",
                            confidence=0.98,
                        )
                    )

            if shape.has_table:
                tbl = shape.table
                raw_rows = [
                    [cell.text.strip() or None for cell in row.cells]
                    for row in tbl.rows
                ]
                if raw_rows:
                    table_seq += 1
                    headers = [c or f"col_{i + 1}" for i, c in enumerate(raw_rows[0])]
                    body_rows = raw_rows[1:]
                    tables.append(
                        RawTable(
                            page_number=slide_idx,
                            table_number=table_seq,
                            headers=headers,
                            rows=body_rows,
                            extraction_method="PPTX_PYTHON_PPTX",
                            confidence=0.96,
                        )
                    )

        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = (slide.notes_slide.notes_text_frame.text or "").strip()
            if notes:
                block_seq += 1
                blocks.append(
                    RawTextBlock(
                        page_number=slide_idx,
                        block_index=block_seq,
                        section_heading=f"{slide_title or 'Slide'} (Notes)",
                        text=notes,
                        extraction_method="PPTX_SPEAKER_NOTES",
                        confidence=0.95,
                    )
                )

    if not prs.slides:
        warnings.append(
            RawWarning(
                check_name="TEXT_COMPLETENESS",
                severity="WARNING",
                message="PowerPoint presentation contains 0 slides.",
            )
        )

    return blocks, tables, warnings
