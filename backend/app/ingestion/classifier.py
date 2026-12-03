from dataclasses import dataclass, field
import re
from typing import Callable

from app.schemas.core import DocumentType


@dataclass(frozen=True)
class ClassificationResult:
    """Result of hybrid document classification."""

    document_type: DocumentType
    confidence: float
    method: str  # FILENAME_RULE | CONTENT_PATTERN | HYBRID | LLM_FALLBACK | MANUAL | UNCLASSIFIED
    matched_signals: list[str] = field(default_factory=list)


# Ordered deterministic rules: (DocumentType, compiled filename regex, base confidence)
_FILENAME_RULES: list[tuple[DocumentType, re.Pattern[str], float]] = [
    (DocumentType.SCHEDULE_A, re.compile(r"\bschedule[\s_-]*a\b", re.I), 0.96),
    (DocumentType.SCHEDULE_B, re.compile(r"\bschedule[\s_-]*b\b", re.I), 0.96),
    (DocumentType.SCHEDULE_C, re.compile(r"\bschedule[\s_-]*c\b", re.I), 0.96),
    (DocumentType.SCHEDULE_D, re.compile(r"\bschedule[\s_-]*d\b", re.I), 0.96),
    (DocumentType.PAVEMENT_REPORT, re.compile(r"\bpavement\b", re.I), 0.95),
    (DocumentType.TRAFFIC_REPORT, re.compile(r"\btraffic\b", re.I), 0.95),
    (DocumentType.CURVE_REPORT, re.compile(r"\bcurve[\s_-]*report", re.I), 0.95),
    (DocumentType.BOQ_ESTIMATE, re.compile(r"\b(boq|cost[\s_-]*estimate|bill[\s_-]*of[\s_-]*quantit)", re.I), 0.94),
    (DocumentType.TYPICAL_CROSS_SECTION, re.compile(r"\b(tcs|typical[\s_-]*cross[\s_-]*section)\b", re.I), 0.94),
    (DocumentType.PATSC_PRESENTATION, re.compile(r"\bpatsc\b", re.I), 0.94),
    (DocumentType.MAIN_DPR, re.compile(r"\b(main[\s_-]*dpr|draft[\s_-]*dpr|main[\s_-]*report|dpr[\s_-]*report)\b", re.I), 0.93),
    (DocumentType.ALIGNMENT, re.compile(r"\balignment\b", re.I), 0.92),
    (DocumentType.ENGINEERING_DRAWING, re.compile(r"\b(plan[\s&_ -]*profile|road[\s_-]*furniture|gad|drawing)\b", re.I), 0.92),
    (DocumentType.GEOTECH_INVESTIGATION, re.compile(r"\b(geotech|soil|subgrade|cbr)\b", re.I), 0.90),
    (DocumentType.HYDROLOGY_DRAINAGE, re.compile(r"\b(hydrology|drainage|culvert|bridge)\b", re.I), 0.88),
    (DocumentType.ROAD_SAFETY_AUDIT, re.compile(r"\b(rsa|road[\s_-]*safety)\b", re.I), 0.90),
    (DocumentType.ENVIRONMENT_FOREST, re.compile(r"\b(eia|environment|forest[\s_-]*clearance)\b", re.I), 0.88),
]

_CONTENT_RULES: list[tuple[DocumentType, re.Pattern[str], float]] = [
    (DocumentType.SCHEDULE_A, re.compile(r"schedule[\s_-]*a\b.*site\s+of\s+the\s+project", re.I | re.S), 0.90),
    (DocumentType.SCHEDULE_B, re.compile(r"schedule[\s_-]*b\b.*development\s+of\s+the\s+project", re.I | re.S), 0.90),
    (DocumentType.PAVEMENT_REPORT, re.compile(r"\b(msa|design\s+traffic|bituminous\s+concrete|irc[:\s-]*37)\b", re.I), 0.86),
    (DocumentType.TRAFFIC_REPORT, re.compile(r"\b(aadt|pcu|traffic\s+survey|classified\s+volume\s+count)\b", re.I), 0.86),
    (DocumentType.MAIN_DPR, re.compile(r"\b(detailed\s+project\s+report|executive\s+summary|salient\s+features)\b", re.I), 0.82),
    (DocumentType.BOQ_ESTIMATE, re.compile(r"\b(bill\s+of\s+quantities|abstract\s+of\s+cost|item\s+no)\b", re.I), 0.85),
]


def classify_document(
    filename: str,
    extension: str,
    content_preview: str | None = None,
    llm_fallback: Callable[[str, str, str | None], ClassificationResult | None] | None = None,
) -> ClassificationResult:
    """Hybrid document classification:
    1. Extension & filename rules
    2. Optional first-page/sheet content patterns
    3. Optional LLM fallback only when deterministic rules are inconclusive
    """
    ext = extension.lower().lstrip(".")
    signals: list[str] = []

    # 1. Strong extension-based rules
    if ext in {"kmz", "kml", "shp", "geojson"}:
        return ClassificationResult(
            document_type=DocumentType.ALIGNMENT,
            confidence=0.97,
            method="FILENAME_RULE",
            matched_signals=[f"extension:{ext}"],
        )

    # 2. Filename pattern matching
    for doc_type, pattern, base_conf in _FILENAME_RULES:
        if pattern.search(filename):
            signals.append(f"filename:{pattern.pattern}")
            return ClassificationResult(
                document_type=doc_type,
                confidence=base_conf,
                method="FILENAME_RULE",
                matched_signals=signals,
            )

    if ext in {"ppt", "pptx"}:
        return ClassificationResult(
            document_type=DocumentType.PATSC_PRESENTATION,
            confidence=0.85,
            method="FILENAME_RULE",
            matched_signals=[f"extension:{ext}"],
        )

    # 3. Content pattern matching (first-page text / sheet names)
    if content_preview:
        for doc_type, pattern, base_conf in _CONTENT_RULES:
            if pattern.search(content_preview):
                signals.append(f"content:{pattern.pattern}")
                return ClassificationResult(
                    document_type=doc_type,
                    confidence=base_conf,
                    method="CONTENT_PATTERN",
                    matched_signals=signals,
                )

    # 4. LLM fallback only when deterministic classification is inconclusive
    if llm_fallback is not None:
        llm_result = llm_fallback(filename, ext, content_preview)
        if llm_result is not None:
            return llm_result

    return ClassificationResult(
        document_type=DocumentType.UNCLASSIFIED,
        confidence=0.0,
        method="UNCLASSIFIED",
        matched_signals=signals,
    )
