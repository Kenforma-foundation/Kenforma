"""OpenCASCADE B-Rep mold tooling split: core & cavity solid halves.

Constructs watertight lower (core) and upper (cavity) mold insert blocks around
a part ``TopoDS_Shape`` split along a planar parting elevation ``parting_z``,
boolean-cuts the part out of both halves, validates both resulting solids with
``BRepCheck_Analyzer``, and checks exact volume conservation:

    V_core + V_cavity + V_part == V_mold_block

All ``OCC.Core`` imports are deferred inside :func:`_load_occ` so importing
this module in plain-tier / headless environments pulls zero OCC, PyQt6, or
OpenGL dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace
from typing import Any

from pint import Quantity

from kenforma.units import mm

__all__ = [
    'MoldSplitBRepResult',
    'build_core_cavity_solids',
]


def _require_length_mm(val: Any, name: str, *, positive: bool = False) -> float:
    """Validate a Pint length Quantity and return its value in millimeters."""
    if not isinstance(val, Quantity):
        raise TypeError(
            f'{name} must be a length Quantity (e.g. 15.0 * mm), got {type(val).__name__}.'
        )
    if not val.check('[length]'):
        raise TypeError(
            f'{name} must have [length] dimensionality, got {val.dimensionality}.'
        )
    mm_val = float(val.to('mm').magnitude)
    if not math.isfinite(mm_val):
        raise ValueError(f'{name} must be finite, got {mm_val!r}.')
    if positive and mm_val <= 0.0:
        raise ValueError(f'{name} must be strictly positive, got {mm_val} mm.')
    return mm_val


def _load_occ() -> SimpleNamespace:
    """Lazily import required OpenCASCADE symbols."""
    try:
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from OCC.Core.GProp import GProp_GProps
    except ImportError as exc:
        raise RuntimeError(
            'pythonocc-core is required for B-Rep mold core/cavity splitting.'
        ) from exc

    return SimpleNamespace(
        Bnd_Box=Bnd_Box,
        BRepAlgoAPI_Cut=BRepAlgoAPI_Cut,
        brepbndlib=brepbndlib,
        BRepCheck_Analyzer=BRepCheck_Analyzer,
        brepgprop=brepgprop,
        BRepPrimAPI_MakeBox=BRepPrimAPI_MakeBox,
        gp_Pnt=gp_Pnt,
        GProp_GProps=GProp_GProps,
    )


def _solid_volume_mm3(occ: SimpleNamespace, shape: Any) -> float:
    """Compute exact B-Rep volume in mm^3 using GProp_GProps."""
    props = occ.GProp_GProps()
    occ.brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


@dataclass(frozen=True)
class MoldSplitBRepResult:
    """Result of splitting a mold insert block into core and cavity B-Rep solids."""

    core_shape: Any
    cavity_shape: Any
    mold_block_volume_mm3: float
    part_volume_mm3: float
    core_volume_mm3: float
    cavity_volume_mm3: float
    volume_conservation_error_mm3: float
    core_valid: bool
    cavity_valid: bool
    parting_z_mm: float

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable summary dictionary (excluding raw OCC handles)."""
        return {
            'mold_block_volume_mm3': self.mold_block_volume_mm3,
            'part_volume_mm3': self.part_volume_mm3,
            'core_volume_mm3': self.core_volume_mm3,
            'cavity_volume_mm3': self.cavity_volume_mm3,
            'volume_conservation_error_mm3': self.volume_conservation_error_mm3,
            'core_valid': self.core_valid,
            'cavity_valid': self.cavity_valid,
            'parting_z_mm': self.parting_z_mm,
        }


def build_core_cavity_solids(
    part_shape: Any,
    parting_z: Any,
    core_margin: Any = 15.0 * mm,
    cavity_margin: Any = 15.0 * mm,
    xy_margin: Any = 15.0 * mm,
) -> MoldSplitBRepResult:
    """Split an enclosing mold insert block into validated core and cavity B-Rep solids.

    Parameters
    ----------
    part_shape:
        Valid OpenCASCADE ``TopoDS_Shape`` representing the molded part (mm units).
    parting_z:
        Pint length Quantity giving the Z elevation of the planar parting surface.
    core_margin:
        Pint length Quantity specifying lower (core) steel thickness below ``zmin``.
    cavity_margin:
        Pint length Quantity specifying upper (cavity) steel thickness above ``zmax``.
    xy_margin:
        Pint length Quantity specifying lateral steel margin around ``[xmin, xmax]``
        and ``[ymin, ymax]``.
    """
    # Validate all Pint dimensional inputs before importing OCC so plain-tier
    # argument-refusal tests work without OpenCASCADE installed.
    parting_z_mm = _require_length_mm(parting_z, 'parting_z', positive=False)
    core_margin_mm = _require_length_mm(core_margin, 'core_margin', positive=True)
    cavity_margin_mm = _require_length_mm(cavity_margin, 'cavity_margin', positive=True)
    xy_margin_mm = _require_length_mm(xy_margin, 'xy_margin', positive=True)

    if part_shape is None:
        raise ValueError('part_shape must not be None.')

    occ = _load_occ()

    if hasattr(part_shape, 'IsNull') and part_shape.IsNull():
        raise ValueError('part_shape is null.')

    bbox = occ.Bnd_Box()
    bbox.SetGap(0.0)
    occ.brepbndlib.AddOptimal(part_shape, bbox, False, False)
    if bbox.IsVoid():
        raise ValueError('part_shape has an empty bounding box.')

    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    x0 = xmin - xy_margin_mm
    x1 = xmax + xy_margin_mm
    y0 = ymin - xy_margin_mm
    y1 = ymax + xy_margin_mm
    z_bot = zmin - core_margin_mm
    z_top = zmax + cavity_margin_mm

    if not (z_bot < parting_z_mm < z_top):
        raise ValueError(
            f'parting_z ({parting_z_mm:.3f} mm) must lie strictly inside mold Z bounds '
            f'({z_bot:.3f} mm, {z_top:.3f} mm).'
        )

    core_block = occ.BRepPrimAPI_MakeBox(
        occ.gp_Pnt(x0, y0, z_bot),
        occ.gp_Pnt(x1, y1, parting_z_mm),
    ).Shape()
    cavity_block = occ.BRepPrimAPI_MakeBox(
        occ.gp_Pnt(x0, y0, parting_z_mm),
        occ.gp_Pnt(x1, y1, z_top),
    ).Shape()

    core_cut = occ.BRepAlgoAPI_Cut(core_block, part_shape)
    core_cut.Build()
    if not core_cut.IsDone():
        raise RuntimeError('Boolean cut failed while building mold core solid.')
    core_shape = core_cut.Shape()
    if core_shape.IsNull():
        raise RuntimeError('Mold core boolean cut produced a null shape.')

    cavity_cut = occ.BRepAlgoAPI_Cut(cavity_block, part_shape)
    cavity_cut.Build()
    if not cavity_cut.IsDone():
        raise RuntimeError('Boolean cut failed while building mold cavity solid.')
    cavity_shape = cavity_cut.Shape()
    if cavity_shape.IsNull():
        raise RuntimeError('Mold cavity boolean cut produced a null shape.')

    core_valid = bool(occ.BRepCheck_Analyzer(core_shape).IsValid())
    cavity_valid = bool(occ.BRepCheck_Analyzer(cavity_shape).IsValid())

    part_vol = _solid_volume_mm3(occ, part_shape)
    core_vol = _solid_volume_mm3(occ, core_shape)
    cavity_vol = _solid_volume_mm3(occ, cavity_shape)
    mold_block_vol = float((x1 - x0) * (y1 - y0) * (z_top - z_bot))
    vol_err = (core_vol + cavity_vol + part_vol) - mold_block_vol

    return MoldSplitBRepResult(
        core_shape=core_shape,
        cavity_shape=cavity_shape,
        mold_block_volume_mm3=mold_block_vol,
        part_volume_mm3=part_vol,
        core_volume_mm3=core_vol,
        cavity_volume_mm3=cavity_vol,
        volume_conservation_error_mm3=vol_err,
        core_valid=core_valid,
        cavity_valid=cavity_valid,
        parting_z_mm=parting_z_mm,
    )
