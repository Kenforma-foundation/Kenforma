"""Live OCC B-Rep CAM Feature Recognizer -> 3-Axis / 5-Axis Setup Plan.

Recognizes machinable features directly from OCC ``TopoDS_Shape`` topology:
  - Planar stock faces & recessed horizontal pocket floors
  - Protruding islands / bosses above the base datum
  - Cylindrical holes (diameter, depth, axis orientation -> drill / bore ops)
  - Automatic setup-direction clustering (3-axis single setup vs 3+2 / 5-axis)
  - Estimated machining cycle time & recommended cutting tool list
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class RecognizedCAMFeature:
    """Single machinable feature recognized from live B-Rep faces."""

    feature_id: str
    kind: str
    access_axis: tuple[float, float, float]
    depth_mm: float
    area_mm2: float
    diameter_mm: float | None = None
    recommended_op: str = 'face_mill'

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['access_axis'] = list(self.access_axis)
        return data


@dataclass(frozen=True)
class CAMSetupPlan:
    """Complete 3-axis / 5-axis machining setup plan derived from live B-Rep."""

    part_name: str
    stock_bbox_mm: tuple[float, float, float]
    part_volume_mm3: float
    stock_volume_mm3: float
    removal_volume_mm3: float
    buy_to_fly_ratio: float
    setup_axes: tuple[tuple[float, float, float], ...]
    machine_class: str
    hole_count: int
    pocket_count: int
    boss_count: int
    estimated_cycle_time_min: float
    features: tuple[RecognizedCAMFeature, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['stock_bbox_mm'] = list(self.stock_bbox_mm)
        data['setup_axes'] = [list(a) for a in self.setup_axes]
        data['features'] = [f.to_dict() for f in self.features]
        return data


def _quantize_axis(nx: float, ny: float, nz: float) -> tuple[float, float, float]:
    n = math.hypot(nx, ny, nz)
    if n < 1e-9:
        return (0.0, 0.0, 1.0)
    return (round(nx / n, 2), round(ny / n, 2), round(nz / n, 2))


def recognize_brep_cam_features(
    shape: Any,
    *,
    part_name: str = 'MachinedPart',
    stock_allowance_mm: float = 2.0,
    mrr_cm3_per_min: float = 18.0,
) -> CAMSetupPlan:
    """Recognize pockets, bosses, planar faces & holes from OCC B-Rep -> setup plan."""
    if stock_allowance_mm < 0.0:
        raise ValueError('stock_allowance_mm must be >= 0.')
    if mrr_cm3_per_min <= 0.0:
        raise ValueError('mrr_cm3_per_min must be > 0.')

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    part_vol = float(vp.Mass())

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    sx = max(xmax - xmin, 0.0) + 2.0 * stock_allowance_mm
    sy = max(ymax - ymin, 0.0) + 2.0 * stock_allowance_mm
    sz = max(zmax - zmin, 0.0) + 2.0 * stock_allowance_mm
    stock_vol = sx * sy * sz
    removal_vol = max(stock_vol - part_vol, 0.0)

    features: list[RecognizedCAMFeature] = []
    setup_axes_set: set[tuple[float, float, float]] = set()
    hole_centers: set[tuple[float, float, float, float]] = set()
    fid = 1
    hole_count = 0
    pocket_count = 0
    boss_count = 0

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        stype = surf.GetType()
        sp = GProp_GProps()
        brepgprop.SurfaceProperties(face, sp)
        area = float(sp.Mass())
        com = sp.CentreOfMass()

        if stype == GeomAbs_Plane:
            d = surf.Plane().Axis().Direction()
            nz = float(d.Z())
            if face.Orientation() == TopAbs_REVERSED:
                nz = -nz
            # Upward-facing horizontal planes (+Z)
            if nz > 0.98:
                fz = float(com.Z())
                setup_axes_set.add((0.0, 0.0, 1.0))
                if abs(fz - zmax) < 1e-2:
                    features.append(
                        RecognizedCAMFeature(
                            feature_id=f'F{fid:02d}',
                            kind='top_planar_face',
                            access_axis=(0.0, 0.0, 1.0),
                            depth_mm=stock_allowance_mm,
                            area_mm2=round(area, 2),
                            recommended_op='face_mill',
                        )
                    )
                    fid += 1
                elif zmin + 0.5 < fz < zmax - 0.5:
                    # Intermediate horizontal floor -> recessed pocket floor or step around a boss
                    depth = zmax - fz
                    if area < 0.65 * (xmax - xmin) * (ymax - ymin):
                        pocket_count += 1
                        features.append(
                            RecognizedCAMFeature(
                                feature_id=f'F{fid:02d}',
                                kind='pocket_floor',
                                access_axis=(0.0, 0.0, 1.0),
                                depth_mm=round(depth, 3),
                                area_mm2=round(area, 2),
                                recommended_op='adaptive_pocket_mill',
                            )
                        )
                    else:
                        boss_count += 1
                        features.append(
                            RecognizedCAMFeature(
                                feature_id=f'F{fid:02d}',
                                kind='boss_shoulder',
                                access_axis=(0.0, 0.0, 1.0),
                                depth_mm=round(depth, 3),
                                area_mm2=round(area, 2),
                                recommended_op='contour_boss_mill',
                            )
                        )
                    fid += 1
        elif stype == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            r = float(cyl.Radius())
            umin, umax, vmin, vmax = breptools.UVBounds(face)
            u_span = abs(umax - umin)
            depth = abs(vmax - vmin)
            ax_d = cyl.Axis().Direction()
            ax_q = _quantize_axis(abs(float(ax_d.X())), abs(float(ax_d.Y())), abs(float(ax_d.Z())))
            is_concave = face.Orientation() == TopAbs_REVERSED
            if is_concave and u_span >= 1.8 * math.pi:
                loc = cyl.Location()
                key = (round(float(loc.X()), 2), round(float(loc.Y()), 2), round(float(loc.Z()), 2), round(r, 2))
                if key not in hole_centers:
                    hole_centers.add(key)
                    hole_count += 1
                    setup_axes_set.add(ax_q)
                    op = 'peck_drill' if (depth / max(2.0 * r, 1e-6)) > 3.0 else 'twist_drill'
                    features.append(
                        RecognizedCAMFeature(
                            feature_id=f'F{fid:02d}',
                            kind='cylindrical_hole',
                            access_axis=ax_q,
                            depth_mm=round(depth, 3),
                            area_mm2=round(area, 2),
                            diameter_mm=round(2.0 * r, 3),
                            recommended_op=op,
                        )
                    )
                    fid += 1
        exp.Next()

    if not setup_axes_set:
        setup_axes_set.add((0.0, 0.0, 1.0))
    setup_axes = tuple(sorted(setup_axes_set))
    if len(setup_axes) == 1:
        machine_class = '3_axis_vmc'
    elif len(setup_axes) == 2:
        machine_class = '3_plus_2_indexed'
    else:
        machine_class = '5_axis_simultaneous'

    cycle_min = (removal_vol * 1e-3) / mrr_cm3_per_min + 0.35 * hole_count + 1.5 * len(setup_axes)
    buy_to_fly = stock_vol / max(part_vol, 1e-6)

    return CAMSetupPlan(
        part_name=part_name,
        stock_bbox_mm=(round(sx, 3), round(sy, 3), round(sz, 3)),
        part_volume_mm3=round(part_vol, 3),
        stock_volume_mm3=round(stock_vol, 3),
        removal_volume_mm3=round(removal_vol, 3),
        buy_to_fly_ratio=round(buy_to_fly, 3),
        setup_axes=setup_axes,
        machine_class=machine_class,
        hole_count=hole_count,
        pocket_count=pocket_count,
        boss_count=boss_count,
        estimated_cycle_time_min=round(cycle_min, 3),
        features=tuple(features),
    )
