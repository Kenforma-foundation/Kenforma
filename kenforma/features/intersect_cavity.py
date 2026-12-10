"""Intersect Region Partitioning & Internal Fluid Cavity Extraction.

Implements SolidWorks-style Intersect & Cavity workflows on OCC B-Rep shapes:
  - ``partition_intersect_regions``: partitions overlapping solids and/or
    splitting planes via ``BOPAlgo_CellsBuilder`` (or fallback general fuse) into
    disjoint solid regions with deterministic centroids, volumes & labels
  - ``select_regions``: recombines chosen disjoint regions into a single valid solid
  - ``extract_internal_cavity``: extracts the closed internal fluid volume inside
    a hollow vessel or manifold enclosure (capped at inlet/outlet planes)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence


@dataclass(frozen=True)
class PartitionRegion:
    """Single disjoint solid region produced by Intersect partitioning."""

    region_id: int
    shape: Any
    volume_mm3: float
    surface_area_mm2: float
    centroid_mm: tuple[float, float, float]
    is_valid: bool

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            'region_id': self.region_id,
            'volume_mm3': self.volume_mm3,
            'surface_area_mm2': self.surface_area_mm2,
            'centroid_mm': list(self.centroid_mm),
            'is_valid': self.is_valid,
        }


@dataclass(frozen=True)
class IntersectPartitionResult:
    """Result of partitioning overlapping solids/planes into disjoint regions."""

    region_count: int
    total_volume_mm3: float
    regions: tuple[PartitionRegion, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'region_count': self.region_count,
            'total_volume_mm3': self.total_volume_mm3,
            'regions': [r.to_summary_dict() for r in self.regions],
        }


@dataclass(frozen=True)
class FluidCavityResult:
    """Extracted internal fluid cavity solid from a hollow enclosure."""

    shape: Any
    is_valid: bool
    cavity_volume_mm3: float
    enclosure_volume_mm3: float
    wetted_surface_area_mm2: float
    fill_fraction: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid,
            'cavity_volume_mm3': self.cavity_volume_mm3,
            'enclosure_volume_mm3': self.enclosure_volume_mm3,
            'wetted_surface_area_mm2': self.wetted_surface_area_mm2,
            'fill_fraction': self.fill_fraction,
        }


def _measure_solid(shape: Any) -> tuple[float, float, tuple[float, float, float], bool]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    com = vprops.CentreOfMass()
    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    return (
        float(vprops.Mass()),
        float(sprops.Mass()),
        (round(float(com.X()), 4), round(float(com.Y()), 4), round(float(com.Z()), 4)),
        valid,
    )


def _extract_solids(shape: Any) -> list[Any]:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    solids = []
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        solids.append(topods.Solid(exp.Current()))
        exp.Next()
    return solids


def partition_intersect_regions(
    shapes: Sequence[Any],
    *,
    min_volume_mm3: float = 1e-4,
) -> IntersectPartitionResult:
    """Partition overlapping solids and/or planar faces into disjoint solid cells."""
    if len(shapes) < 2:
        raise ValueError('partition_intersect_regions requires at least 2 input shapes.')
    if min_volume_mm3 < 0.0:
        raise ValueError('min_volume_mm3 must be >= 0.')

    from OCC.Core.BOPAlgo import BOPAlgo_CellsBuilder

    cb = BOPAlgo_CellsBuilder()
    for shp in shapes:
        cb.AddArgument(shp)
    cb.Perform()
    if cb.HasErrors():
        raise RuntimeError('BOPAlgo_CellsBuilder failed while partitioning regions.')
    cb.AddAllToResult()
    result_shape = cb.Shape()

    raw_solids = _extract_solids(result_shape)
    measured: list[tuple[tuple[float, float, float, float], Any, float, float, tuple[float, float, float], bool]] = []
    for sol in raw_solids:
        vol, area, com, valid = _measure_solid(sol)
        if vol >= min_volume_mm3:
            sort_key = (com[0], com[1], com[2], vol)
            measured.append((sort_key, sol, vol, area, com, valid))

    measured.sort(key=_first_item)
    regions = tuple(
        PartitionRegion(
            region_id=idx,
            shape=item[1],
            volume_mm3=item[2],
            surface_area_mm2=item[3],
            centroid_mm=item[4],
            is_valid=item[5],
        )
        for idx, item in enumerate(measured)
    )
    return IntersectPartitionResult(
        region_count=len(regions),
        total_volume_mm3=sum(r.volume_mm3 for r in regions),
        regions=regions,
    )


def _first_item(item: tuple[Any, ...]) -> Any:
    return item[0]


def select_and_fuse_regions(
    partition: IntersectPartitionResult,
    region_ids: Sequence[int],
) -> Any:
    """Fuse a chosen subset of disjoint partition regions into a single solid."""
    if not region_ids:
        raise ValueError('region_ids must be non-empty.')
    by_id = {r.region_id: r for r in partition.regions}
    missing = [rid for rid in region_ids if rid not in by_id]
    if missing:
        raise KeyError(f'Unknown region_ids: {missing}.')

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    current = by_id[region_ids[0]].shape
    for rid in region_ids[1:]:
        fuse = BRepAlgoAPI_Fuse(current, by_id[rid].shape)
        fuse.Build()
        if not fuse.IsDone():
            raise RuntimeError(f'Failed to fuse region {rid}.')
        current = fuse.Shape()
    return current


def extract_internal_cavity(
    enclosure_shape: Any,
    *,
    cap_padding_mm: float = 0.0,
) -> FluidCavityResult:
    """Extract the internal fluid cavity enclosed by a hollow vessel or housing.

    Builds the tight axis-aligned bounding box of the enclosure (or slightly inset
    by ``cap_padding_mm``), subtracts the enclosure solid, and selects the interior
    disjoint solid cell(s) that do not touch the outer bounding-box boundary.
    """
    if cap_padding_mm < 0.0:
        raise ValueError('cap_padding_mm must be >= 0.')

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    enc_vol, _, _, _ = _measure_solid(enclosure_shape)
    bbox = Bnd_Box()
    brepbndlib.AddOptimal(enclosure_shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()

    # Expand outer box slightly so exterior space is one connected shell touching outer walls
    pad = 1.0
    outer_box = BRepPrimAPI_MakeBox(
        gp_Pnt(xmin - pad + cap_padding_mm, ymin - pad + cap_padding_mm, zmin - pad + cap_padding_mm),
        gp_Pnt(xmax + pad - cap_padding_mm, ymax + pad - cap_padding_mm, zmax + pad - cap_padding_mm),
    ).Shape()

    cut = BRepAlgoAPI_Cut(outer_box, enclosure_shape)
    cut.Build()
    if not cut.IsDone():
        raise RuntimeError('Failed to subtract enclosure from bounding domain.')

    solids = _extract_solids(cut.Shape())
    # Exclude any solid whose bounding box touches the expanded outer boundary
    tol = 0.25
    interior: list[tuple[float, Any, float, bool]] = []
    for sol in solids:
        sb = Bnd_Box()
        brepbndlib.AddOptimal(sol, sb, True, False)
        sx0, sy0, sz0, sx1, sy1, sz1 = sb.Get()
        touches_outer = (
            abs(sx0 - (xmin - pad + cap_padding_mm)) < tol
            or abs(sy0 - (ymin - pad + cap_padding_mm)) < tol
            or abs(sz0 - (zmin - pad + cap_padding_mm)) < tol
            or abs(sx1 - (xmax + pad - cap_padding_mm)) < tol
            or abs(sy1 - (ymax + pad - cap_padding_mm)) < tol
            or abs(sz1 - (zmax + pad - cap_padding_mm)) < tol
        )
        if not touches_outer:
            vol, area, _, valid = _measure_solid(sol)
            if vol > 1e-4:
                interior.append((vol, sol, area, valid))

    if not interior:
        raise ValueError('No closed internal cavity found inside enclosure_shape.')

    interior.sort(key=_first_item, reverse=True)
    cav_vol, cav_shape, cav_area, cav_valid = interior[0]
    total_vol = enc_vol + cav_vol
    return FluidCavityResult(
        shape=cav_shape,
        is_valid=cav_valid,
        cavity_volume_mm3=cav_vol,
        enclosure_volume_mm3=enc_vol,
        wetted_surface_area_mm2=cav_area,
        fill_fraction=cav_vol / total_vol if total_vol > 0.0 else 0.0,
    )


def export_cavity_step(result: FluidCavityResult, out_path: str | Path) -> Path:
    """Export an extracted internal fluid cavity solid to STEP."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(result.shape, STEPControl_AsIs)
    status = writer.Write(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'Cavity STEP export failed with status {status}.')
    return path
