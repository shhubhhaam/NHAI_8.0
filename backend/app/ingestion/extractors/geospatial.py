import io
import xml.etree.ElementTree as ET
import zipfile

from shapely.geometry import LineString, Point, Polygon

from app.ingestion.extractors.base import CorruptedDocumentError, RawGeometry, RawWarning


def _parse_coord_tuples(coord_text: str) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for token in (coord_text or "").strip().split():
        parts = token.split(",")
        if len(parts) >= 2:
            try:
                lon = float(parts[0])
                lat = float(parts[1])
                pts.append((lon, lat))
            except ValueError:
                continue
    return pts


def _extract_kml_bytes(data: bytes, extension: str) -> bytes:
    ext = extension.lower().lstrip(".")
    if ext == "kml":
        return data
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            kml_names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
            if not kml_names:
                raise CorruptedDocumentError("KMZ archive does not contain a .kml file.")
            preferred = "doc.kml" if "doc.kml" in kml_names else kml_names[0]
            return zf.read(preferred)
    except CorruptedDocumentError:
        raise
    except Exception as exc:
        raise CorruptedDocumentError(f"Failed to open KMZ archive: {exc}") from exc


def extract_kmz_or_kml(
    data: bytes, extension: str = "kmz"
) -> tuple[list[RawGeometry], list[RawWarning]]:
    """Extract spatial features from KMZ/KML into WKT geometries (WGS84 / SRID 4326)."""
    kml_bytes = _extract_kml_bytes(data, extension)
    try:
        root = ET.fromstring(kml_bytes)
    except Exception as exc:
        raise CorruptedDocumentError(f"Failed to parse KML XML: {exc}") from exc

    geometries: list[RawGeometry] = []
    warnings: list[RawWarning] = []

    for elem in root.iter():
        if not elem.tag.endswith("Placemark"):
            continue

        name = None
        description = None
        geom_obj = None

        for child in elem:
            tag = child.tag.split("}")[-1]
            if tag == "name" and child.text:
                name = child.text.strip()
            elif tag == "description" and child.text:
                description = child.text.strip()

        for sub in elem.iter():
            stag = sub.tag.split("}")[-1]
            if stag == "Point":
                coord_el = next((c for c in sub.iter() if c.tag.endswith("coordinates")), None)
                pts = _parse_coord_tuples(coord_el.text if coord_el is not None else "")
                if pts:
                    geom_obj = Point(pts[0])
                    break
            elif stag == "LineString":
                coord_el = next((c for c in sub.iter() if c.tag.endswith("coordinates")), None)
                pts = _parse_coord_tuples(coord_el.text if coord_el is not None else "")
                if len(pts) >= 2:
                    geom_obj = LineString(pts)
                    break
            elif stag == "Polygon":
                coord_el = next((c for c in sub.iter() if c.tag.endswith("coordinates")), None)
                pts = _parse_coord_tuples(coord_el.text if coord_el is not None else "")
                if len(pts) >= 3:
                    geom_obj = Polygon(pts)
                    break

        if geom_obj is not None:
            geometries.append(
                RawGeometry(
                    feature_name=name,
                    geometry_type=geom_obj.geom_type,
                    wkt=geom_obj.wkt,
                    srid=4326,
                    properties={"description": description} if description else {},
                    extraction_method="KMZ_KML_SHAPELY",
                    confidence=0.98,
                )
            )

    if not geometries:
        warnings.append(
            RawWarning(
                check_name="SPATIAL_COMPLETENESS",
                severity="WARNING",
                message="No Point, LineString, or Polygon placemarks found in KMZ/KML.",
            )
        )

    return geometries, warnings
