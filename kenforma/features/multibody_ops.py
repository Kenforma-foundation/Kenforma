"""Multi-Body Solid Container & Combine Operations (SolidWorks Multi-Body Parity).

Implements explicit multi-body solid management:
  - ``add_body(..., merge=False)`` to hold disjoint or overlapping named solids
  - ``combine(op='add'|'subtract'|'common', main_body, tool_bodies, new_name=...)``
  - ``copy_body(source_name, new_name, translate_mm=(dx, dy, dz))``
  - ``keep_bodies(names)`` / ``delete_bodies(names)``
  - Compound OCC export & STEP AP214/AP242 writer
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

VALID_COMBINE_OPS = ('add', 'subtract', 'common')


@dataclass(frozen=True)
class BodyRecord:
    """Metadata & OCC TopoDS_Shape handle for a single named solid body."""

    name: str
    shape: Any
    volume_mm3: float
    surface_area_mm2: float
    is_valid: bool
    material: str = 'aluminum_6061'

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'volume_mm3': self.volume_mm3,
            'surface_area_mm2': self.surface_area_mm2,
            'is_valid': self.is_valid,
            'material': self.material,
        }


@dataclass(frozen=True)
class MultiBodySnapshot:
    """Deterministic JSON-serializable summary of all bodies in the container."""

    body_count: int
    total_volume_mm3: float
    body_names: tuple[str, ...]
    bodies: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _measure_body(shape: Any) -> tuple[float, float, bool]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    return float(vprops.Mass()), float(sprops.Mass()), valid


def _translate_shape(shape: Any, dx: float, dy: float, dz: float) -> Any:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy, BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf, gp_Vec

    if dx == 0.0 and dy == 0.0 and dz == 0.0:
        return BRepBuilderAPI_Copy(shape).Shape()
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(float(dx), float(dy), float(dz)))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _boolean_op(op: str, base: Any, tool: Any) -> Any:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse

    algo_cls = {
        'add': BRepAlgoAPI_Fuse,
        'subtract': BRepAlgoAPI_Cut,
        'common': BRepAlgoAPI_Common,
    }[op]
    algo = algo_cls(base, tool)
    algo.Build()
    if not algo.IsDone():
        raise RuntimeError(f'MultiBody combine {op!r} failed in OCC.')
    return algo.Shape()


class MultiBodyContainer:
    """Ordered container of named OCC solid bodies supporting multi-body workflows."""

    def __init__(self) -> None:
        self._bodies: dict[str, BodyRecord] = {}

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._bodies.keys())

    def __len__(self) -> int:
        return len(self._bodies)

    def get(self, name: str) -> BodyRecord:
        if name not in self._bodies:
            raise KeyError(f'Body {name!r} not found; available: {sorted(self._bodies)}.')
        return self._bodies[name]

    def add_body(
        self,
        name: str,
        shape: Any,
        *,
        merge: bool = False,
        merge_target: str | None = None,
        material: str = 'aluminum_6061',
    ) -> BodyRecord:
        """Add a new solid body (merge=False) or fuse into an existing body (merge=True)."""
        if not name or not name.strip():
            raise ValueError('Body name must be non-empty.')
        if not merge:
            if name in self._bodies:
                raise ValueError(f'Body {name!r} already exists; use merge=True or a unique name.')
            vol, area, valid = _measure_body(shape)
            rec = BodyRecord(name=name, shape=shape, volume_mm3=vol, surface_area_mm2=area, is_valid=valid, material=material)
            self._bodies[name] = rec
            return rec

        target_name = merge_target or (next(iter(self._bodies)) if self._bodies else name)
        if target_name not in self._bodies:
            vol, area, valid = _measure_body(shape)
            rec = BodyRecord(name=target_name, shape=shape, volume_mm3=vol, surface_area_mm2=area, is_valid=valid, material=material)
            self._bodies[target_name] = rec
            return rec

        merged = _boolean_op('add', self._bodies[target_name].shape, shape)
        vol, area, valid = _measure_body(merged)
        rec = BodyRecord(
            name=target_name,
            shape=merged,
            volume_mm3=vol,
            surface_area_mm2=area,
            is_valid=valid,
            material=self._bodies[target_name].material,
        )
        self._bodies[target_name] = rec
        return rec

    def copy_body(
        self,
        source_name: str,
        new_name: str,
        *,
        translate_mm: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> BodyRecord:
        """Duplicate an existing body with an optional rigid translation."""
        if new_name in self._bodies:
            raise ValueError(f'Destination body {new_name!r} already exists.')
        src = self.get(source_name)
        dx, dy, dz = translate_mm
        copied = _translate_shape(src.shape, dx, dy, dz)
        vol, area, valid = _measure_body(copied)
        rec = BodyRecord(
            name=new_name,
            shape=copied,
            volume_mm3=vol,
            surface_area_mm2=area,
            is_valid=valid,
            material=src.material,
        )
        self._bodies[new_name] = rec
        return rec

    def combine(
        self,
        op: str,
        main_body: str,
        tool_bodies: Sequence[str],
        *,
        new_name: str | None = None,
        keep_tools: bool = False,
    ) -> BodyRecord:
        """Combine main_body with one or more tool_bodies using add, subtract, or common."""
        if op not in VALID_COMBINE_OPS:
            raise ValueError(f'op must be one of {VALID_COMBINE_OPS}, got {op!r}.')
        if not tool_bodies:
            raise ValueError('tool_bodies must contain at least one body name.')
        main_rec = self.get(main_body)
        for tname in tool_bodies:
            if tname == main_body:
                raise ValueError('main_body cannot also be listed in tool_bodies.')
            self.get(tname)

        current = main_rec.shape
        for tname in tool_bodies:
            current = _boolean_op(op, current, self._bodies[tname].shape)

        out_name = new_name or main_body
        vol, area, valid = _measure_body(current)
        if not keep_tools:
            for tname in tool_bodies:
                self._bodies.pop(tname, None)
        if out_name != main_body:
            self._bodies.pop(main_body, None)
        rec = BodyRecord(
            name=out_name,
            shape=current,
            volume_mm3=vol,
            surface_area_mm2=area,
            is_valid=valid,
            material=main_rec.material,
        )
        self._bodies[out_name] = rec
        return rec

    def delete_bodies(self, names: Sequence[str]) -> tuple[str, ...]:
        """Remove named bodies from the container and return removed names."""
        removed: list[str] = []
        for name in names:
            if name not in self._bodies:
                raise KeyError(f'Cannot delete unknown body {name!r}.')
            del self._bodies[name]
            removed.append(name)
        return tuple(removed)

    def keep_bodies(self, names: Sequence[str]) -> tuple[str, ...]:
        """Keep only the specified body names and delete all others."""
        keep_set = set(names)
        missing = [n for n in keep_set if n not in self._bodies]
        if missing:
            raise KeyError(f'Cannot keep unknown bodies: {sorted(missing)}.')
        to_delete = [n for n in self._bodies if n not in keep_set]
        return self.delete_bodies(to_delete)

    def to_compound(self) -> Any:
        """Assemble all active bodies into an OCC TopoDS_Compound."""
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopoDS import TopoDS_Compound

        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        for rec in self._bodies.values():
            builder.Add(compound, rec.shape)
        return compound

    def export_step(self, out_path: str | Path) -> Path:
        """Export the active multi-body compound to STEP."""
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        if not self._bodies:
            raise ValueError('Cannot export STEP from an empty MultiBodyContainer.')
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(self.to_compound(), STEPControl_AsIs)
        status = writer.Write(str(path))
        if status != IFSelect_RetDone:
            raise RuntimeError(f'MultiBody STEP export failed with status {status}.')
        return path

    def snapshot(self) -> MultiBodySnapshot:
        """Return a deterministic JSON-serializable snapshot of all active bodies."""
        recs = tuple(self._bodies.values())
        return MultiBodySnapshot(
            body_count=len(recs),
            total_volume_mm3=sum(r.volume_mm3 for r in recs),
            body_names=tuple(r.name for r in recs),
            bodies=tuple(r.to_summary_dict() for r in recs),
        )
