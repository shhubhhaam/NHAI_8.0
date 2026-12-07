import io

from PIL import Image
import pymupdf
import pytesseract

from app.ingestion.extractors.base import RawTextBlock, RawWarning


def extract_pdf_pages_ocr(
    data: bytes,
    page_numbers: list[int],
    min_confidence: float = 0.60,
    dpi: int = 200,
) -> tuple[list[RawTextBlock], list[RawWarning]]:
    """Run Tesseract OCR only on specified 1-based PDF pages that lacked digital text."""
    if not page_numbers:
        return [], []

    blocks: list[RawTextBlock] = []
    warnings: list[RawWarning] = []

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        return blocks, warnings

    try:
        for page_num in page_numbers:
            if page_num < 1 or page_num > len(doc):
                continue
            page = doc[page_num - 1]
            pix = page.get_pixmap(dpi=dpi)
            img = Image.open(io.BytesIO(pix.tobytes("png")))

            try:
                ocr_data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            except pytesseract.TesseractNotFoundError:
                warnings.append(
                    RawWarning(
                        check_name="OCR_ENGINE_UNAVAILABLE",
                        severity="WARNING",
                        message="Tesseract binary not found on PATH; OCR skipped for scanned pages.",
                        page_number=page_num,
                        details={"skipped_pages": page_numbers},
                    )
                )
                break
            except Exception as exc:
                warnings.append(
                    RawWarning(
                        check_name="OCR_FAILURE",
                        severity="WARNING",
                        message=f"OCR failed on page {page_num}: {exc}",
                        page_number=page_num,
                    )
                )
                continue

            words: list[str] = []
            confs: list[float] = []
            for txt, conf in zip(ocr_data.get("text", []), ocr_data.get("conf", [])):
                cleaned = (txt or "").strip()
                try:
                    conf_val = float(conf)
                except (TypeError, ValueError):
                    conf_val = -1.0
                if cleaned and conf_val >= 0:
                    words.append(cleaned)
                    confs.append(conf_val / 100.0)

            if not words:
                continue

            mean_conf = round(sum(confs) / len(confs), 3) if confs else 0.0
            full_text = " ".join(words)
            blocks.append(
                RawTextBlock(
                    page_number=page_num,
                    block_index=1,
                    text=full_text,
                    bounding_box=[0.0, 0.0, float(page.rect.width), float(page.rect.height)],
                    extraction_method="PDF_OCR_TESSERACT",
                    confidence=mean_conf,
                )
            )

            if mean_conf < min_confidence:
                warnings.append(
                    RawWarning(
                        check_name="OCR_CONFIDENCE",
                        severity="WARNING",
                        message=f"Page {page_num} OCR confidence is low ({mean_conf:.2f} < {min_confidence:.2f}).",
                        page_number=page_num,
                        details={"confidence": mean_conf, "threshold": min_confidence},
                    )
                )
    finally:
        doc.close()

    return blocks, warnings
