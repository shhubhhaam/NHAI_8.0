import io
from pathlib import Path
from unittest.mock import patch
import zipfile

from fastapi.testclient import TestClient
import pymupdf
from pptx import Presentation
import pytesseract
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database.session import Base, get_db
from app.ingestion.extractors.ocr import extract_pdf_pages_ocr
from app.main import app as fastapi_app
from app.storage.local import LocalStorageBackend, get_storage_backend


def _build_sample_pptx_bytes() -> bytes:
    prs = Presentation()
    slide1 = prs.slides.add_slide(prs.slide_layouts[1])
    slide1.shapes.title.text = "NH-753B PATSC Overview"
    slide1.placeholders[1].text = (
        "Refer to Schedule B and IRC:37 for pavement design thickness details across the corridor."
    )
    tbl_shape = slide1.shapes.add_table(2, 2, 100000, 3000000, 4000000, 1000000)
    tbl_shape.table.cell(0, 0).text = "Layer"
    tbl_shape.table.cell(0, 1).text = "Thickness"
    tbl_shape.table.cell(1, 0).text = "BC"
    tbl_shape.table.cell(1, 1).text = "40 mm"

    slide2 = prs.slides.add_slide(prs.slide_layouts[1])
    slide2.shapes.title.text = "Repeated Note"
    slide2.placeholders[1].text = (
        "Refer to Schedule B and IRC:37 for pavement design thickness details across the corridor."
    )

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _build_sample_kmz_bytes() -> bytes:
    kml = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <Placemark>
      <name>NH-753B Alignment</name>
      <LineString>
        <coordinates>73.350,21.630,0 73.400,21.650,0</coordinates>
      </LineString>
    </Placemark>
    <Placemark>
      <name>Start Chainage 118+745</name>
      <Point>
        <coordinates>73.350,21.630,0</coordinates>
      </Point>
    </Placemark>
  </Document>
</kml>"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml.encode("utf-8"))
    return buf.getvalue()


def _build_sample_drawing_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=842, height=595)
    page.draw_line((40, 200), (800, 200))
    page.draw_rect(pymupdf.Rect(100, 150, 300, 250))
    page.insert_text((110, 180), "Proposed Alignment Ch. 118+745 to 120+000", fontsize=12)
    out = doc.tobytes()
    doc.close()
    return out


def test_phase4_pptx_kmz_and_drawing_extraction(tmp_path: Path) -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": {"core": None, "staging": None, "engineering": None, "knowledge": None, "verification": None}},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    storage = LocalStorageBackend(tmp_path)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    fastapi_app.dependency_overrides[get_storage_backend] = lambda: storage

    try:
        client = TestClient(fastapi_app)
        prj = client.post("/api/projects", json={"project_code": "PRJ_0001", "name": "NH-753B"}).json()
        sub = client.post(
            "/api/submissions",
            json={"project_id": prj["id"], "submission_code": "SUB_0001", "submission_revision": "R1"},
        ).json()

        up = client.post(
            "/api/documents/upload",
            data={"submission_id": sub["id"]},
            files=[
                ("files", ("PATSC PPT (NH-753B).pptx", _build_sample_pptx_bytes(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")),
                ("files", ("NH-753B Alignment R11.kmz", _build_sample_kmz_bytes(), "application/vnd.google-earth.kmz")),
                ("files", ("NH 753B - Plan & Profile.pdf", _build_sample_drawing_pdf_bytes(), "application/pdf")),
            ],
        ).json()
        pptx_doc, kmz_doc, drw_doc = up["documents"]

        # 1. PowerPoint extraction + duplicate/cross-ref checks
        assert client.post(f"/api/extraction/{pptx_doc['id']}/start").json()["status"] == "COMPLETED"
        ppt_res = client.get(f"/api/extraction/{pptx_doc['id']}/results").json()
        assert len(ppt_res["text_blocks"]) >= 2
        assert len(ppt_res["tables"]) == 1
        assert any(f["numeric_value"] == 40.0 and f["unit"] == "mm" for f in ppt_res["facts"])
        assert any(w["check_name"] == "CROSS_REFERENCE_DETECTED" for w in ppt_res["warnings"])
        assert any(w["check_name"] == "DUPLICATE_CONTENT" for w in ppt_res["warnings"])

        # 2. KMZ geospatial extraction
        assert client.post(f"/api/extraction/{kmz_doc['id']}/start").json()["status"] == "COMPLETED"
        kmz_res = client.get(f"/api/extraction/{kmz_doc['id']}/results").json()
        assert len(kmz_res["geometries"]) == 2
        geom_types = {g["geometry_type"] for g in kmz_res["geometries"]}
        assert geom_types == {"LineString", "Point"}

        # 3. Engineering drawing vector + chainage annotation extraction
        assert client.post(f"/api/extraction/{drw_doc['id']}/start").json()["status"] == "COMPLETED"
        drw_res = client.get(f"/api/extraction/{drw_doc['id']}/results").json()
        assert any(g["geometry_type"] == "VECTOR_SUMMARY" for g in drw_res["geometries"])
        chainages = {f["raw_value"] for f in drw_res["facts"] if f["fact_type"] == "DRAWING_CHAINAGE_ANNOTATION"}
        assert {"118+745", "120+000"}.issubset(chainages)
    finally:
        fastapi_app.dependency_overrides.clear()


def test_ocr_low_confidence_and_missing_binary_handling() -> None:
    doc = pymupdf.open()
    doc.new_page(width=200, height=200)
    pdf_bytes = doc.tobytes()
    doc.close()

    with patch(
        "app.ingestion.extractors.ocr.pytesseract.image_to_data",
        return_value={"text": ["400", "mm"], "conf": ["45", "50"]},
    ):
        blocks, warnings = extract_pdf_pages_ocr(pdf_bytes, [1], min_confidence=0.60)
        assert len(blocks) == 1
        assert blocks[0].text == "400 mm"
        assert any(w.check_name == "OCR_CONFIDENCE" for w in warnings)

    with patch(
        "app.ingestion.extractors.ocr.pytesseract.image_to_data",
        side_effect=pytesseract.TesseractNotFoundError(),
    ):
        blocks2, warnings2 = extract_pdf_pages_ocr(pdf_bytes, [1])
        assert blocks2 == []
        assert any(w.check_name == "OCR_ENGINE_UNAVAILABLE" for w in warnings2)
