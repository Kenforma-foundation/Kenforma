"""Canonical JSON IR serializer/deserializer for Kenforma Part feature trees.

Serializes feature nodes, normalized Pint Quantity parameters, configurations,
display states, units, material, and classification into a deterministic,
SHA-256-sealed JSON Intermediate Representation (IR) with structural diffing.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping

SCHEMA_VERSION = "2.0"


def normalize_param_value(val: Any) -> Any:
    """Recursively convert Part feature parameters into canonical JSON types."""
    if val is None or isinstance(val, (bool, int, str)):
        return val
    if isinstance(val, float):
        return round(val, 12)
    if isinstance(val, Enum):
        return val.value
    # Pint Quantity duck-typing (avoids hard Pint import dependency at top level)
    if hasattr(val, "magnitude") and hasattr(val, "units"):
        mag = val.magnitude
        if isinstance(mag, float):
            mag = round(mag, 12)
        return {"__qty__": mag, "unit": str(val.units)}
    # NamedFace / Sketch / callable references
    if hasattr(val, "identifier") and isinstance(val.identifier, str):
        return {"__ref__": val.identifier}
    if callable(val) and hasattr(val, "__name__"):
        return {"__callable__": str(val.__name__)}
    if isinstance(val, (list, tuple)):
        return [normalize_param_value(item) for item in val]
    if isinstance(val, Mapping):
        return {
            str(k): normalize_param_value(v)
            for k, v in sorted(val.items(), key=lambda kv: str(kv[0]))
        }
    return repr(val)


@dataclass(frozen=True)
class IrFeatureRecord:
    """Canonical serialized record for a single feature in a Part tree."""

    name: str
    kind: str
    order_index: int
    suppressed: bool = False
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "order_index": self.order_index,
            "suppressed": self.suppressed,
            "params": self.params,
        }


@dataclass(frozen=True)
class IrConfigRecord:
    """Canonical serialized record for a Part configuration table row."""

    name: str
    overrides: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "overrides": self.overrides}


@dataclass(frozen=True)
class IrDisplayStateRecord:
    """Canonical serialized record for a Part display state."""

    name: str
    hidden_features: tuple[str, ...] = ()
    color_overrides: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "hidden_features": list(self.hidden_features),
            "color_overrides": dict(sorted(self.color_overrides.items())),
        }


@dataclass(frozen=True)
class PartIrDocument:
    """SHA-256-sealed canonical IR snapshot of a Kenforma Part."""

    schema_version: str
    part_name: str
    unit_length: str
    unit_angle: str
    material_name: str
    classification: str
    features: tuple[IrFeatureRecord, ...]
    configurations: tuple[IrConfigRecord, ...]
    display_states: tuple[IrDisplayStateRecord, ...]
    sha256: str

    def payload_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "part_name": self.part_name,
            "unit_length": self.unit_length,
            "unit_angle": self.unit_angle,
            "material_name": self.material_name,
            "classification": self.classification,
            "features": [f.to_dict() for f in self.features],
            "configurations": [c.to_dict() for c in self.configurations],
            "display_states": [d.to_dict() for d in self.display_states],
        }

    def to_dict(self) -> dict[str, Any]:
        out = self.payload_dict()
        out["sha256"] = self.sha256
        return out


def compute_ir_sha256(payload: Mapping[str, Any]) -> str:
    """Compute deterministic SHA-256 hex digest of a canonical JSON payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def serialize_part_to_ir(
    part: Any,
    *,
    classification: str = "UNCONTROLLED",
) -> PartIrDocument:
    """Serialize a Kenforma Part (or duck-typed part) to a canonical PartIrDocument."""
    part_name = str(getattr(part, "name", "unnamed_part"))
    units = getattr(part, "units", None)
    unit_length = str(getattr(units, "length_unit", getattr(units, "length", "mm")))
    unit_angle = str(getattr(units, "angle_unit", getattr(units, "angle", "degree")))
    material = getattr(part, "material", None)
    material_name = str(getattr(material, "name", "default"))

    raw_features = getattr(part, "features", ())
    feat_records: list[IrFeatureRecord] = []
    for idx, feat in enumerate(raw_features):
        fname = str(getattr(feat, "name", f"feature_{idx}"))
        fkind = str(getattr(feat, "kind", getattr(feat, "feature_type", "unknown")))
        suppressed = bool(getattr(feat, "suppressed", False))
        raw_params = getattr(feat, "params", {}) or {}
        norm_params = normalize_param_value(raw_params)
        feat_records.append(
            IrFeatureRecord(
                name=fname,
                kind=fkind,
                order_index=idx,
                suppressed=suppressed,
                params=norm_params if isinstance(norm_params, dict) else {},
            )
        )

    raw_configs = getattr(part, "configurations", None) or getattr(part, "_configurations", None) or {}
    cfg_records: list[IrConfigRecord] = []
    if isinstance(raw_configs, Mapping):
        for cname in sorted(raw_configs):
            cfg_records.append(
                IrConfigRecord(
                    name=str(cname),
                    overrides=normalize_param_value(raw_configs[cname]),
                )
            )

    raw_ds = getattr(part, "display_states", None) or getattr(part, "_display_states", None) or {}
    ds_records: list[IrDisplayStateRecord] = []
    if isinstance(raw_ds, Mapping):
        for dname in sorted(raw_ds):
            ds_obj = raw_ds[dname]
            hidden = tuple(sorted(str(x) for x in getattr(ds_obj, "hidden_features", getattr(ds_obj, "hidden", ()))))
            raw_colors = getattr(ds_obj, "color_overrides", getattr(ds_obj, "colors", {})) or {}
            colors = {str(k): str(v) for k, v in sorted(raw_colors.items())}
            ds_records.append(
                IrDisplayStateRecord(
                    name=str(dname),
                    hidden_features=hidden,
                    color_overrides=colors,
                )
            )

    base_payload = {
        "schema_version": SCHEMA_VERSION,
        "part_name": part_name,
        "unit_length": unit_length,
        "unit_angle": unit_angle,
        "material_name": material_name,
        "classification": classification,
        "features": [f.to_dict() for f in feat_records],
        "configurations": [c.to_dict() for c in cfg_records],
        "display_states": [d.to_dict() for d in ds_records],
    }
    digest = compute_ir_sha256(base_payload)
    return PartIrDocument(
        schema_version=SCHEMA_VERSION,
        part_name=part_name,
        unit_length=unit_length,
        unit_angle=unit_angle,
        material_name=material_name,
        classification=classification,
        features=tuple(feat_records),
        configurations=tuple(cfg_records),
        display_states=tuple(ds_records),
        sha256=digest,
    )


def dumps_part_ir(doc: PartIrDocument, *, indent: int | None = 2) -> str:
    """Dump a PartIrDocument to deterministic canonical JSON text."""
    return json.dumps(doc.to_dict(), sort_keys=True, indent=indent)


def loads_part_ir(text: str, *, verify_hash: bool = True) -> PartIrDocument:
    """Deserialize a PartIrDocument from JSON and optionally verify its SHA-256 seal."""
    raw = json.loads(text)
    recorded_hash = str(raw.get("sha256", ""))
    payload = {k: v for k, v in raw.items() if k != "sha256"}
    expected_hash = compute_ir_sha256(payload)
    if verify_hash and recorded_hash != expected_hash:
        raise ValueError(
            f"Part IR SHA-256 mismatch: recorded={recorded_hash!r}, computed={expected_hash!r}"
        )

    features = tuple(
        IrFeatureRecord(
            name=str(f["name"]),
            kind=str(f["kind"]),
            order_index=int(f["order_index"]),
            suppressed=bool(f.get("suppressed", False)),
            params=dict(f.get("params", {})),
        )
        for f in payload.get("features", [])
    )
    configs = tuple(
        IrConfigRecord(
            name=str(c["name"]),
            overrides=dict(c.get("overrides", {})),
        )
        for c in payload.get("configurations", [])
    )
    display_states = tuple(
        IrDisplayStateRecord(
            name=str(d["name"]),
            hidden_features=tuple(str(x) for x in d.get("hidden_features", [])),
            color_overrides={str(k): str(v) for k, v in d.get("color_overrides", {}).items()},
        )
        for d in payload.get("display_states", [])
    )
    return PartIrDocument(
        schema_version=str(payload["schema_version"]),
        part_name=str(payload["part_name"]),
        unit_length=str(payload["unit_length"]),
        unit_angle=str(payload["unit_angle"]),
        material_name=str(payload["material_name"]),
        classification=str(payload.get("classification", "UNCONTROLLED")),
        features=features,
        configurations=configs,
        display_states=display_states,
        sha256=recorded_hash,
    )


def diff_part_ir(doc_a: PartIrDocument, doc_b: PartIrDocument) -> dict[str, Any]:
    """Compute a deterministic structural diff between two PartIrDocument snapshots."""
    map_a = {f.name: f.to_dict() for f in doc_a.features}
    map_b = {f.name: f.to_dict() for f in doc_b.features}

    added = sorted(set(map_b) - set(map_a))
    removed = sorted(set(map_a) - set(map_b))
    modified = sorted(
        name for name in (set(map_a) & set(map_b)) if map_a[name] != map_b[name]
    )
    return {
        "identical": doc_a.sha256 == doc_b.sha256,
        "sha256_a": doc_a.sha256,
        "sha256_b": doc_b.sha256,
        "added_features": added,
        "removed_features": removed,
        "modified_features": modified,
    }


__all__ = [
    "IrConfigRecord",
    "IrDisplayStateRecord",
    "IrFeatureRecord",
    "PartIrDocument",
    "SCHEMA_VERSION",
    "compute_ir_sha256",
    "diff_part_ir",
    "dumps_part_ir",
    "loads_part_ir",
    "normalize_param_value",
    "serialize_part_to_ir",
]
