"""Routing Library Manager & Component Wizard for pipes, tubes, fittings & connectors."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from typing import Any

# ASME B36.10M / ISO 4200 standard pipe dimensions:
# nps_in -> (dn_mm, od_mm, sch40_wall_mm, sch80_wall_mm)
NPS_SCHEDULE_TABLE: dict[float, tuple[int, float, float, float]] = {
    0.5: (15, 21.3, 2.77, 3.73),
    0.75: (20, 26.7, 2.87, 3.91),
    1.0: (25, 33.4, 3.38, 4.55),
    1.5: (40, 48.3, 3.68, 5.08),
    2.0: (50, 60.3, 3.91, 5.54),
    3.0: (80, 88.9, 5.49, 7.62),
    4.0: (100, 114.3, 6.02, 8.56),
    6.0: (150, 168.3, 7.11, 10.97),
    8.0: (200, 219.1, 8.18, 12.70),
    10.0: (250, 273.0, 9.27, 15.09),
    12.0: (300, 323.9, 10.31, 17.48),
}

_MATERIAL_DENSITY_KG_M3: dict[str, float] = {
    "carbon_steel": 7850.0,
    "ss_316l": 8000.0,
    "copper": 8960.0,
    "aluminum_6061": 2700.0,
    "pvc_sch80": 1400.0,
    "nylon_pa12": 1020.0,
}

_VALID_KINDS = frozenset({
    "pipe",
    "tube",
    "elbow_90",
    "elbow_45",
    "tee",
    "reducer",
    "flange",
    "connector",
})


@dataclass(frozen=True)
class RoutingCatalogItem:
    """Validated routing library component record."""

    part_number: str
    kind: str
    standard: str
    nps_in: float
    dn_mm: int
    schedule: str
    od_mm: float
    wall_mm: float
    id_mm: float
    bend_radius_mm: float
    pressure_class_psi: int
    material: str
    port_count: int
    unit_weight_kg: float
    pin_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_number": self.part_number,
            "kind": self.kind,
            "standard": self.standard,
            "nps_in": float(self.nps_in),
            "dn_mm": int(self.dn_mm),
            "schedule": self.schedule,
            "od_mm": float(self.od_mm),
            "wall_mm": float(self.wall_mm),
            "id_mm": float(self.id_mm),
            "bend_radius_mm": float(self.bend_radius_mm),
            "pressure_class_psi": int(self.pressure_class_psi),
            "material": self.material,
            "port_count": int(self.port_count),
            "unit_weight_kg": float(self.unit_weight_kg),
            "pin_count": int(self.pin_count),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RoutingCatalogItem:
        return cls(
            part_number=str(data["part_number"]),
            kind=str(data["kind"]),
            standard=str(data["standard"]),
            nps_in=float(data["nps_in"]),
            dn_mm=int(data["dn_mm"]),
            schedule=str(data["schedule"]),
            od_mm=float(data["od_mm"]),
            wall_mm=float(data["wall_mm"]),
            id_mm=float(data["id_mm"]),
            bend_radius_mm=float(data["bend_radius_mm"]),
            pressure_class_psi=int(data["pressure_class_psi"]),
            material=str(data["material"]),
            port_count=int(data["port_count"]),
            unit_weight_kg=float(data["unit_weight_kg"]),
            pin_count=int(data.get("pin_count", 0)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class CatalogValidationReport:
    """Validation report for a routing catalog item."""

    part_number: str
    valid: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_number": self.part_number,
            "valid": bool(self.valid),
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


def lookup_nps_dimensions(nps_in: float, schedule: str = "SCH40") -> tuple[int, float, float]:
    """Return (dn_mm, od_mm, wall_mm) from ASME B36.10M / ISO 4200 schedule table."""
    if nps_in not in NPS_SCHEDULE_TABLE:
        raise ValueError(f"Unsupported NPS {nps_in}; valid: {sorted(NPS_SCHEDULE_TABLE)}")
    dn, od, w40, w80 = NPS_SCHEDULE_TABLE[nps_in]
    sch = schedule.upper()
    if sch == "SCH40":
        return dn, od, w40
    if sch == "SCH80":
        return dn, od, w80
    raise ValueError(f"Unsupported schedule {schedule!r}; expected 'SCH40' or 'SCH80'")


def validate_catalog_item(item: RoutingCatalogItem) -> CatalogValidationReport:
    """Validate geometry, schedule, pressure class & port rules for a routing component."""
    errors: list[str] = []
    warnings: list[str] = []

    if not item.part_number.strip():
        errors.append("part_number must be non-empty")
    if item.kind not in _VALID_KINDS:
        errors.append(f"Unsupported kind {item.kind!r}")
    if item.kind != "connector":
        if item.od_mm <= 0.0 or item.wall_mm <= 0.0:
            errors.append("od_mm and wall_mm must be > 0")
        if item.id_mm <= 0.0 or abs((item.od_mm - 2.0 * item.wall_mm) - item.id_mm) > 0.15:
            errors.append("id_mm must equal od_mm - 2*wall_mm within 0.15 mm")
    if item.kind in ("elbow_90", "elbow_45") and item.bend_radius_mm < item.od_mm:
        errors.append("Elbow bend_radius_mm must be >= od_mm")
    if item.kind == "tee" and item.port_count != 3:
        errors.append("Tee must have exactly 3 ports")
    if item.kind == "connector" and item.pin_count < 1:
        errors.append("Electrical connector must have pin_count >= 1")
    if item.unit_weight_kg <= 0.0:
        errors.append("unit_weight_kg must be > 0")
    if item.material not in _MATERIAL_DENSITY_KG_M3:
        warnings.append(f"Custom material {item.material!r} not in standard density table")

    return CatalogValidationReport(
        part_number=item.part_number,
        valid=len(errors) == 0,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def _pipe_mass_per_meter_kg(od_mm: float, wall_mm: float, material: str) -> float:
    rho = _MATERIAL_DENSITY_KG_M3.get(material, 7850.0)
    id_mm = max(0.0, od_mm - 2.0 * wall_mm)
    area_m2 = math.pi * 0.25 * (od_mm ** 2 - id_mm ** 2) * 1e-6
    return area_m2 * rho


class RoutingLibraryWizard:
    """Wizard for authoring, validating, querying & persisting routing component libraries."""

    def __init__(self, library_name: str = "Kenforma Standard Routing") -> None:
        self.library_name = library_name
        self._items: dict[str, RoutingCatalogItem] = {}

    def register(self, item: RoutingCatalogItem) -> CatalogValidationReport:
        report = validate_catalog_item(item)
        if not report.valid:
            raise ValueError(f"Invalid catalog item {item.part_number}: {'; '.join(report.errors)}")
        self._items[item.part_number] = item
        return report

    def create_pipe(
        self,
        nps_in: float,
        schedule: str = "SCH40",
        material: str = "ss_316l",
        pressure_class_psi: int = 300,
    ) -> RoutingCatalogItem:
        dn, od, wall = lookup_nps_dimensions(nps_in, schedule)
        pn = f"PIPE-DN{dn}-{schedule.upper()}-{material.upper()}"
        item = RoutingCatalogItem(
            part_number=pn,
            kind="pipe",
            standard="ASME B36.10M",
            nps_in=nps_in,
            dn_mm=dn,
            schedule=schedule.upper(),
            od_mm=od,
            wall_mm=wall,
            id_mm=round(od - 2.0 * wall, 3),
            bend_radius_mm=round(1.5 * od, 2),
            pressure_class_psi=pressure_class_psi,
            material=material,
            port_count=2,
            unit_weight_kg=round(_pipe_mass_per_meter_kg(od, wall, material), 4),
        )
        self.register(item)
        return item

    def create_elbow(
        self,
        nps_in: float,
        angle_deg: int = 90,
        schedule: str = "SCH40",
        radius_multiplier: float = 1.5,
        material: str = "ss_316l",
        pressure_class_psi: int = 300,
    ) -> RoutingCatalogItem:
        if angle_deg not in (45, 90):
            raise ValueError("angle_deg must be 45 or 90")
        dn, od, wall = lookup_nps_dimensions(nps_in, schedule)
        bend_r = round(radius_multiplier * nps_in * 25.4, 2)
        bend_r = max(bend_r, round(od * 1.1, 2))
        arc_len_m = bend_r * math.radians(angle_deg) * 1e-3
        weight = max(0.05, _pipe_mass_per_meter_kg(od, wall, material) * arc_len_m * 1.15)
        pn = f"ELB{angle_deg}-DN{dn}-{schedule.upper()}-{material.upper()}"
        item = RoutingCatalogItem(
            part_number=pn,
            kind=f"elbow_{angle_deg}",
            standard="ASME B16.9",
            nps_in=nps_in,
            dn_mm=dn,
            schedule=schedule.upper(),
            od_mm=od,
            wall_mm=wall,
            id_mm=round(od - 2.0 * wall, 3),
            bend_radius_mm=bend_r,
            pressure_class_psi=pressure_class_psi,
            material=material,
            port_count=2,
            unit_weight_kg=round(weight, 4),
        )
        self.register(item)
        return item

    def create_tee(
        self,
        nps_in: float,
        schedule: str = "SCH40",
        material: str = "ss_316l",
        pressure_class_psi: int = 300,
    ) -> RoutingCatalogItem:
        dn, od, wall = lookup_nps_dimensions(nps_in, schedule)
        run_len_m = 3.2 * od * 1e-3
        weight = max(0.08, _pipe_mass_per_meter_kg(od, wall, material) * run_len_m * 1.35)
        pn = f"TEE-DN{dn}-{schedule.upper()}-{material.upper()}"
        item = RoutingCatalogItem(
            part_number=pn,
            kind="tee",
            standard="ASME B16.9",
            nps_in=nps_in,
            dn_mm=dn,
            schedule=schedule.upper(),
            od_mm=od,
            wall_mm=wall,
            id_mm=round(od - 2.0 * wall, 3),
            bend_radius_mm=0.0,
            pressure_class_psi=pressure_class_psi,
            material=material,
            port_count=3,
            unit_weight_kg=round(weight, 4),
        )
        self.register(item)
        return item

    def create_flange(
        self,
        nps_in: float,
        pressure_class_psi: int = 300,
        schedule: str = "SCH40",
        material: str = "ss_316l",
    ) -> RoutingCatalogItem:
        dn, od, wall = lookup_nps_dimensions(nps_in, schedule)
        flange_od = od * 2.15
        flange_t = max(14.0, od * 0.28)
        rho = _MATERIAL_DENSITY_KG_M3.get(material, 7850.0)
        vol_m3 = math.pi * 0.25 * (flange_od ** 2 - (od - 2.0 * wall) ** 2) * flange_t * 1e-9
        pn = f"FLG-WN-DN{dn}-CL{pressure_class_psi}-{material.upper()}"
        item = RoutingCatalogItem(
            part_number=pn,
            kind="flange",
            standard="ASME B16.5",
            nps_in=nps_in,
            dn_mm=dn,
            schedule=schedule.upper(),
            od_mm=od,
            wall_mm=wall,
            id_mm=round(od - 2.0 * wall, 3),
            bend_radius_mm=0.0,
            pressure_class_psi=pressure_class_psi,
            material=material,
            port_count=2,
            unit_weight_kg=round(max(0.2, vol_m3 * rho), 4),
            metadata={"flange_od_mm": round(flange_od, 1), "flange_thickness_mm": round(flange_t, 1)},
        )
        self.register(item)
        return item

    def create_connector(
        self,
        part_number: str,
        pin_count: int,
        shell_od_mm: float = 24.0,
        standard: str = "MIL-DTL-38999",
        material: str = "aluminum_6061",
    ) -> RoutingCatalogItem:
        item = RoutingCatalogItem(
            part_number=part_number,
            kind="connector",
            standard=standard,
            nps_in=0.0,
            dn_mm=0,
            schedule="ELEC",
            od_mm=shell_od_mm,
            wall_mm=2.0,
            id_mm=max(1.0, shell_od_mm - 4.0),
            bend_radius_mm=0.0,
            pressure_class_psi=0,
            material=material,
            port_count=2,
            unit_weight_kg=round(0.03 + 0.004 * pin_count, 4),
            pin_count=pin_count,
        )
        self.register(item)
        return item

    def query(
        self,
        *,
        kind: str | None = None,
        nps_in: float | None = None,
        material: str | None = None,
    ) -> list[RoutingCatalogItem]:
        out: list[RoutingCatalogItem] = []
        for item in self._items.values():
            if kind is not None and item.kind != kind:
                continue
            if nps_in is not None and abs(item.nps_in - nps_in) > 1e-6:
                continue
            if material is not None and item.material != material:
                continue
            out.append(item)
        return sorted(out, key=self._sort_key)

    @staticmethod
    def _sort_key(item: RoutingCatalogItem) -> tuple[str, float, str]:
        return (item.kind, item.nps_in, item.part_number)

    def save_json(self, path: str | Path) -> Path:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "library_name": self.library_name,
            "item_count": len(self._items),
            "items": [item.to_dict() for item in self.query()],
        }
        out_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        return out_path

    @classmethod
    def load_json(cls, path: str | Path) -> RoutingLibraryWizard:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        wiz = cls(library_name=str(raw.get("library_name", "Loaded Routing Library")))
        for entry in raw.get("items", []):
            wiz.register(RoutingCatalogItem.from_dict(entry))
        return wiz


def create_default_routing_library() -> RoutingLibraryWizard:
    """Create a pre-seeded industrial pipe/fitting/connector routing catalog."""
    wiz = RoutingLibraryWizard("Kenforma Industrial Routing v1")
    for nps in (1.0, 2.0, 4.0):
        wiz.create_pipe(nps, "SCH40", "ss_316l")
        wiz.create_elbow(nps, 90, "SCH40", 1.5, "ss_316l")
        wiz.create_elbow(nps, 45, "SCH40", 1.5, "ss_316l")
        wiz.create_tee(nps, "SCH40", "ss_316l")
        wiz.create_flange(nps, 300, "SCH40", "ss_316l")
    wiz.create_connector("D38999-26WD35PN", pin_count=37, shell_od_mm=31.0)
    wiz.create_connector("DT04-6P-CE02", pin_count=6, shell_od_mm=18.5, standard="Deutsch-DT", material="nylon_pa12")
    return wiz
