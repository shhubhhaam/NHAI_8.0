import uuid

from pydantic import BaseModel, Field, field_validator, model_validator

PAVEMENT_LAYER_MAP: dict[str, str] = {
    "bc": "BITUMINOUS_CONCRETE",
    "bituminous concrete": "BITUMINOUS_CONCRETE",
    "dbm": "DENSE_BITUMINOUS_MACADAM",
    "dense bituminous macadam": "DENSE_BITUMINOUS_MACADAM",
    "wmm": "WET_MIX_MACADAM",
    "wet mix macadam": "WET_MIX_MACADAM",
    "gsb": "GRANULAR_SUB_BASE",
    "granular sub base": "GRANULAR_SUB_BASE",
    "granular sub-base": "GRANULAR_SUB_BASE",
    "subgrade": "SUBGRADE",
    "pqc": "PAVEMENT_QUALITY_CONCRETE",
    "dlc": "DRY_LEAN_CONCRETE",
}

VEHICLE_CATEGORY_MAP: dict[str, str] = {
    "car": "CAR",
    "jeep": "CAR",
    "lcv": "LCV",
    "bus": "BUS",
    "truck": "TRUCK",
    "2-axle": "TWO_AXLE_TRUCK",
    "3-axle": "THREE_AXLE_TRUCK",
    "mav": "MULTI_AXLE_VEHICLE",
    "multi axle": "MULTI_AXLE_VEHICLE",
    "two wheeler": "TWO_WHEELER",
    "2w": "TWO_WHEELER",
}


def map_pavement_layer(raw_name: str) -> str:
    key = " ".join(raw_name.strip().lower().split())
    if key in PAVEMENT_LAYER_MAP:
        return PAVEMENT_LAYER_MAP[key]
    raise ValueError(f"Unrecognized pavement layer category: '{raw_name}'")


def map_vehicle_category(raw_name: str) -> str:
    key = " ".join(raw_name.strip().lower().split())
    if key in VEHICLE_CATEGORY_MAP:
        return VEHICLE_CATEGORY_MAP[key]
    raise ValueError(f"Unrecognized vehicle category: '{raw_name}'")


class PavementCandidate(BaseModel):
    project_id: uuid.UUID
    submission_id: uuid.UUID
    document_id: uuid.UUID
    source_fact_id: uuid.UUID
    evidence_id: uuid.UUID
    parameter: str = "layer_thickness"
    layer_name: str
    value: float = Field(..., gt=0)
    unit: str = Field(..., pattern="^mm$")
    original_value: str
    source_page: int | None = None

    @field_validator("layer_name")
    @classmethod
    def validate_layer(cls, v: str) -> str:
        if v in PAVEMENT_LAYER_MAP.values():
            return v
        return map_pavement_layer(v)


class TrafficCandidate(BaseModel):
    project_id: uuid.UUID
    submission_id: uuid.UUID
    document_id: uuid.UUID
    source_fact_id: uuid.UUID
    evidence_id: uuid.UUID
    vehicle_category: str
    traffic_volume: float = Field(..., ge=0)
    unit: str
    original_value: str
    source_page: int | None = None

    @field_validator("vehicle_category")
    @classmethod
    def validate_vehicle(cls, v: str) -> str:
        if v in VEHICLE_CATEGORY_MAP.values():
            return v
        return map_vehicle_category(v)


class ChainageCandidate(BaseModel):
    project_id: uuid.UUID
    submission_id: uuid.UUID
    document_id: uuid.UUID
    source_fact_id: uuid.UUID
    evidence_id: uuid.UUID
    start_chainage_original: str
    start_chainage_m: int = Field(..., ge=0)
    end_chainage_original: str
    end_chainage_m: int = Field(..., ge=0)
    alignment_reference: str = Field(..., pattern="^(EXISTING|PROPOSED|UNKNOWN)$")
    source_page: int | None = None

    @model_validator(mode="after")
    def validate_chainage_order(self) -> "ChainageCandidate":
        if self.start_chainage_m > self.end_chainage_m:
            raise ValueError(
                f"Start chainage ({self.start_chainage_m} m) exceeds end chainage ({self.end_chainage_m} m)."
            )
        return self


class SpatialCandidate(BaseModel):
    project_id: uuid.UUID
    submission_id: uuid.UUID
    document_id: uuid.UUID
    source_geometry_id: uuid.UUID
    evidence_id: uuid.UUID
    feature_name: str | None = None
    geometry_type: str
    wkt: str = Field(..., min_length=5)
    srid: int = 4326
    properties: dict | None = None
