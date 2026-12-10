"""Parametric part-family catalog generator from CSV/JSON configuration tables.

Expands tabular configuration families into deterministic catalog members with
rule-driven part numbers, analytical volumes, masses, envelopes, and CSV/JSON
export with SHA-256 verification.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class FamilyTemplateSpec:
    """Template rules for generating a parametric part family catalog."""

    base_part_number: str
    pn_pattern: str = "{base}-{code}"
    geometry_kind: str = "box"
    material_name: str = "Al-6061-T6"
    density_kg_m3: float = 2700.0

    def __post_init__(self) -> None:
        if not self.base_part_number:
            raise ValueError("base_part_number must be non-empty.")
        if self.geometry_kind not in ("box", "cylinder", "hollow_tube"):
            raise ValueError(f"Unsupported geometry_kind: {self.geometry_kind!r}")
        if self.density_kg_m3 <= 0.0:
            raise ValueError("density_kg_m3 must be strictly positive.")


@dataclass(frozen=True)
class FamilyCatalogMember:
    """Single generated configuration row in a part family catalog."""

    code: str
    part_number: str
    params: dict[str, float]
    volume_mm3: float
    mass_kg: float
    envelope_mm: tuple[float, float, float]


@dataclass(frozen=True)
class FamilyCatalogResult:
    """Complete generated part-family catalog and deterministic digest."""

    base_part_number: str
    geometry_kind: str
    material_name: str
    members: tuple[FamilyCatalogMember, ...]
    min_mass_kg: float
    max_mass_kg: float
    sha256: str

    def to_csv(self) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["code", "part_number", "volume_mm3", "mass_kg", "env_x_mm", "env_y_mm", "env_z_mm"])
        for m in self.members:
            writer.writerow([
                m.code,
                m.part_number,
                f"{m.volume_mm3:.3f}",
                f"{m.mass_kg:.5f}",
                f"{m.envelope_mm[0]:.2f}",
                f"{m.envelope_mm[1]:.2f}",
                f"{m.envelope_mm[2]:.2f}",
            ])
        return buf.getvalue()

    def to_json(self) -> str:
        data = {
            "base_part_number": self.base_part_number,
            "geometry_kind": self.geometry_kind,
            "material_name": self.material_name,
            "sha256": self.sha256,
            "members": [
                {
                    "code": m.code,
                    "part_number": m.part_number,
                    "params": m.params,
                    "volume_mm3": round(m.volume_mm3, 4),
                    "mass_kg": round(m.mass_kg, 6),
                    "envelope_mm": list(m.envelope_mm),
                }
                for m in self.members
            ],
        }
        return json.dumps(data, sort_keys=True, indent=2)


def _eval_geometry(
    kind: str,
    params: Mapping[str, float],
) -> tuple[float, tuple[float, float, float]]:
    if kind == "box":
        lx = params["length_mm"]
        ly = params["width_mm"]
        lz = params["height_mm"]
        if min(lx, ly, lz) <= 0.0:
            raise ValueError("Box dimensions must be strictly positive.")
        return lx * ly * lz, (lx, ly, lz)
    if kind == "cylinder":
        od = params["outer_dia_mm"]
        ln = params["length_mm"]
        if od <= 0.0 or ln <= 0.0:
            raise ValueError("Cylinder outer_dia_mm and length_mm must be > 0.")
        vol = math.pi * (0.5 * od) ** 2 * ln
        return vol, (od, od, ln)
    # hollow_tube
    od = params["outer_dia_mm"]
    id_mm = params["inner_dia_mm"]
    ln = params["length_mm"]
    if od <= 0.0 or id_mm < 0.0 or id_mm >= od or ln <= 0.0:
        raise ValueError("Tube requires outer_dia_mm > inner_dia_mm >= 0 and length_mm > 0.")
    vol = math.pi * ((0.5 * od) ** 2 - (0.5 * id_mm) ** 2) * ln
    return vol, (od, od, ln)


def generate_family_catalog(
    template: FamilyTemplateSpec,
    rows: Sequence[Mapping[str, Any]],
) -> FamilyCatalogResult:
    """Generate a deterministic part-family catalog from row dictionaries."""
    if not rows:
        raise ValueError("At least one configuration row is required.")

    seen_codes: set[str] = set()
    members: list[FamilyCatalogMember] = []
    for row in rows:
        code = str(row["code"]).strip()
        if not code:
            raise ValueError("Every row requires a non-empty 'code'.")
        if code in seen_codes:
            raise ValueError(f"Duplicate configuration code: {code!r}")
        seen_codes.add(code)

        params = {k: float(v) for k, v in row.items() if k != "code"}
        vol_mm3, env = _eval_geometry(template.geometry_kind, params)
        mass_kg = vol_mm3 * 1e-9 * template.density_kg_m3
        fmt_ctx: dict[str, Any] = {"base": template.base_part_number, "code": code, **params}
        pn = template.pn_pattern.format(**fmt_ctx)
        members.append(
            FamilyCatalogMember(
                code=code,
                part_number=pn,
                params=params,
                volume_mm3=vol_mm3,
                mass_kg=mass_kg,
                envelope_mm=env,
            )
        )

    members.sort(key=lambda m: m.code)
    masses = [m.mass_kg for m in members]
    payload = {
        "base": template.base_part_number,
        "kind": template.geometry_kind,
        "members": [(m.code, m.part_number, round(m.mass_kg, 6)) for m in members],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return FamilyCatalogResult(
        base_part_number=template.base_part_number,
        geometry_kind=template.geometry_kind,
        material_name=template.material_name,
        members=tuple(members),
        min_mass_kg=min(masses),
        max_mass_kg=max(masses),
        sha256=digest,
    )


def generate_family_catalog_from_csv(
    template: FamilyTemplateSpec,
    csv_text: str,
) -> FamilyCatalogResult:
    """Parse a CSV family table string and generate the part-family catalog."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    rows = [dict(r) for r in reader]
    return generate_family_catalog(template, rows)
