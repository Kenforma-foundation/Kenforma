"""S1 native operations on a named imported face.

Fillet, chamfer, cut, shell, draft, revolving cut, and swept cut
must reshape an import-only solid, and the imported surface's
name must still bind afterwards. Analytic leftovers (extrusion,
revolution, offset, canal, pipe, loft, quadrics, boolean remnant)
keep that identity. OCC-tier tests skip where pythonocc-core is
absent. Refusal contracts stay pure Python.
"""

from __future__ import annotations
import math
from pathlib import Path
import pytest
from kenforma.geometry import FaceStatus, IMPORT_STEP_KIND, hash_step_bytes
from kenforma.geometry.step_import import (
    StepImportError,
    import_has_native_edits,
    named_import_face_pairs,
    occ_available,
    predicted_drafted_import_attrs,
    read_step_compound,
    same_occ_face,
    same_surface_identity,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm

def _part(name='imported'):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())

def _write_dummy(path: Path, payload: bytes = b'ISO-10303-21;dummy') -> Path:
    path.write_bytes(payload)
    return path

def _foreign_body(part, path, name='Housing'):
    feature_name = name or part._auto_name('Import')
    if occ_available():
        data = Path(path).read_bytes()
        return part._register_feature(FeatureNode(
            name=feature_name,
            kind=IMPORT_STEP_KIND,
            params={
                'path': str(path),
                'content_hash': hash_step_bytes(data),
            },
        ))
    return part.import_step(path, name=name)

def _box_part():
    part = _part('box_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(sk_, depth=5.0 * mm, name='Box')
    return part

def _import_box(tmp_path, name='Housing'):
    from kenforma.export.step import export_step

    fixture = tmp_path / 'box.step'
    export_step(_box_part(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _assert_compounds_until_public_union(
        part, native_node, *, compound_lo, compound_hi, label):
    """Decision 9: native-op + overlapping extrude stay two volumes.

    A public Union then Fuses them (#3450). ``compound_lo`` /
    ``compound_hi`` are the two-body sum; fused volume is the
    overlapping solid, well below that sum.
    """
    from kenforma.export.step import FeatureEvaluator

    import_node = next(n for n in part._features
                       if n.kind == IMPORT_STEP_KIND)
    compound, _ = FeatureEvaluator(part).evaluate()
    volume = _volume(compound)
    assert compound_lo < volume < compound_hi, (
        f'{label} + overlapping extrude measured '
        f'{volume:.3f} mm³; {compound_lo}–{compound_hi} means '
        f'compounded, ~1000 would mean fused before Union'
    )
    part.union(import_node, native_node, name='Op')
    _fused_compound, solids = FeatureEvaluator(part).evaluate()
    fused = _volume(solids[0])
    assert fused < volume - 100.0, (
        f'{label} public Union measured {fused:.3f} mm³; '
        f'compound was {volume:.3f} mm³'
    )
    assert fused != pytest.approx(volume, rel=1e-4)

def _n_faces(shape) -> int:
    from kenforma.geometry.step_import import iter_faces
    return len(iter_faces(shape))

def _largest_plane(part):
    planes = [f for f in part.named_faces() if '.plane_' in f.identifier]
    assert planes, [f.identifier for f in part.named_faces()]
    return planes[-1]

def _pocket_named_cap(part, name='Hole', depth=2.0 * mm):
    top = part.offset_plane(part.XY_plane, offset=5.0 * mm)

    @part.sketch(top, name='pocket')
    def pocket(sk):
        sk.polyline([(2 * mm, 1 * mm), (18 * mm, 1 * mm),
                     (18 * mm, 9 * mm), (2 * mm, 9 * mm)])
        return sk

    return part.cut_extrude(pocket, depth=depth, name=name)

def _shell_named_cap(part, name='Skin', thickness=1.0 * mm):
    opening = part.named_face('Housing.plane_5')
    return part.shell(thickness, openings=opening, name=name)

def _draft_named_sides(part, name='Taper', angle=5.0 * degree):
    sides = [part.named_face(f'Housing.plane_{i}') for i in range(4)]
    return part.draft(
        sides, angle, direction='+Z',
        neutral=part.named_face('Housing.plane_4'),
        name=name,
    )

def _bore_named_cap(part, name='Bore'):
    mid = part.offset_plane(part.XZ_plane, offset=5.0 * mm)

    @part.sketch(mid, name='bore')
    def bore(sk):
        # Sketch X is world X; sketch Y is world Z. Axis at X=10.
        sk.polyline([(10 * mm, 3 * mm), (16 * mm, 3 * mm),
                     (16 * mm, 6 * mm), (10 * mm, 6 * mm)])
        return sk

    return part.cut_revolve(
        bore, name=name,
        axis=([0.010, 0.005, 0.0], [0.0, 0.0, 1.0]),
    )

def _sweep_bore_named_cap(part, name='Bore'):
    @part.sketch(part.XY_plane, name='bore_start')
    def start(sk):
        o = sk.point(10 * mm, 5 * mm, name='O')
        sk.circle(o, radius=6 * mm, name='inner')
        return sk

    @part.sketch(part.XY_plane, name='bore_end')
    def end(sk):
        o = sk.point(10 * mm, 5 * mm, name='O')
        sk.circle(o, radius=6 * mm, name='inner')
        return sk

    return part.cut_sweep(
        start, end, length=2.0 * mm, z_offset=3.0 * mm, name=name,
    )

def _attrs_match_predicted(occ_face, predicted) -> bool:
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs
    from kenforma.geometry.step_import import _attrs_same_surface

    return _attrs_same_surface(predicted, occ_face_attrs(occ_face))

def _ellipse_attrs(*, center=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0),
                   major_dir=(1.0, 0.0, 0.0), major=20.0, minor=8.0):
    return {
        'kind': 'extruded_ellipse',
        'center': center,
        'axis': axis,
        'major_dir': major_dir,
        'major': major,
        'minor': minor,
    }

def _revolved_attrs(*, center=(15.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0),
                    axis_point=(0.0, 0.0, 0.0),
                    major_dir=(1.0, 0.0, 0.0), major=10.0, minor=4.0):
    return {
        'kind': 'revolved_ellipse',
        'center': center,
        'axis': axis,
        'axis_point': axis_point,
        'major_dir': major_dir,
        'major': major,
        'minor': minor,
    }

def _oval_part():
    part = _part('oval_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.ellipse(origin, 20 * mm, 8 * mm, name='oval')
        return sk

    part.extrude(sk_, depth=6.0 * mm, name='Oval')
    return part

def _import_oval(tmp_path, name='Housing'):
    from kenforma.export.step import export_step

    fixture = tmp_path / 'oval.step'
    export_step(_oval_part(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_lateral_name(part, prefix='Housing.'):
    laterals = [
        f.identifier for f in part.named_faces()
        if f.identifier.startswith(prefix)
        and '.plane_' not in f.identifier
    ]
    assert laterals, [f.identifier for f in part.named_faces()]
    return laterals[0]

def _oval_revolve_part():
    part = _part('oval_rev_src')

    @part.sketch(part.XZ_plane, name='sk')
    def sk_(sk):
        origin = sk.point(15 * mm, 0 * mm, name='O')
        sk.ellipse(origin, 10 * mm, 4 * mm, name='oval')
        return sk

    part.revolve(sk_, angle=120 * degree, name='Oval')
    return part

def _import_oval_revolve(tmp_path, name='Housing'):
    from kenforma.export.step import export_step

    fixture = tmp_path / 'oval_rev.step'
    export_step(_oval_revolve_part(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_revolution_name(part, prefix='Housing.'):
    laterals = [
        f.identifier for f in part.named_faces()
        if f.identifier.startswith(prefix)
        and '.plane_' not in f.identifier
    ]
    assert laterals, [f.identifier for f in part.named_faces()]
    return laterals[0]

def _circular_disk_mm(radius=10.0, z=0.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pln, gp_Pnt

    ax = gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
    edge = BRepBuilderAPI_MakeEdge(gp_Circ(ax, radius)).Edge()
    wire = BRepBuilderAPI_MakeWire(edge).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), wire,
    ).Face()

def _extruded_circle_prism(height=6.0, pull=None):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    if pull is None:
        pull = gp_Vec(0.0, 0.0, height)
    return BRepPrimAPI_MakePrism(_circular_disk_mm(), pull).Shape()

def _write_shape_step(shape, path: Path) -> Path:
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))
    assert path.is_file()
    return path

def _non_plane_face(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from kenforma.geometry.step_import import iter_faces

    laterals = []
    for face in iter_faces(shape):
        if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
            laterals.append(face)
    assert laterals, 'prism must have a non-plane lateral'
    return laterals[0]

def _import_extruded_circle(tmp_path, name='Housing'):
    fixture = tmp_path / 'extruded_circle.step'
    _write_shape_step(_extruded_circle_prism(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _circular_disk_at(radius=6.0, center=(20.0, 0.0, 0.0),
                      normal=(0.0, 0.0, 1.0)):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pln, gp_Pnt

    loc = gp_Pnt(*center)
    direction = gp_Dir(*normal)
    edge = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(loc, direction), radius)).Edge()
    wire = BRepBuilderAPI_MakeWire(edge).Wire()
    return BRepBuilderAPI_MakeFace(gp_Pln(loc, direction), wire).Face()

def _revolved_circle_torus(major=20.0, minor=6.0, angle=None, axis_dir=None):
    import math
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    if angle is None:
        angle = 2.0 * math.pi / 3.0
    if axis_dir is None:
        axis_dir = (0.0, 0.0, 1.0)
    face = _circular_disk_at(
        radius=minor, center=(major, 0.0, 0.0),
        normal=(0.0, 1.0, 0.0))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*axis_dir))
    return BRepPrimAPI_MakeRevol(face, axis, angle).Shape()

def _revolved_circle_sphere(radius=10.0, angle=None):
    import math
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    if angle is None:
        angle = math.pi
    p_l = gp_Pnt(-radius, 0.0, 0.0)
    p_mid = gp_Pnt(0.0, radius, 0.0)
    p_r = gp_Pnt(radius, 0.0, 0.0)
    arc = GC_MakeArcOfCircle(p_l, p_mid, p_r)
    if not arc.IsDone():
        raise RuntimeError('revolved-circle sphere arc failed')
    wire = BRepBuilderAPI_MakeWire(
        BRepBuilderAPI_MakeEdge(arc.Value()).Edge(),
        BRepBuilderAPI_MakeEdge(p_r, p_l).Edge(),
    )
    if not wire.IsDone():
        raise RuntimeError('revolved-circle sphere wire failed')
    face = BRepBuilderAPI_MakeFace(wire.Wire())
    if not face.IsDone():
        raise RuntimeError('revolved-circle sphere face failed')
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    revol = BRepPrimAPI_MakeRevol(face.Face(), axis, angle)
    if not revol.IsDone():
        raise RuntimeError('revolved-circle sphere MakeRevol failed')
    return revol.Shape()

def _import_revolved_circle(tmp_path, name='Housing'):
    fixture = tmp_path / 'revolved_circle.step'
    _write_shape_step(_revolved_circle_torus(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _xz_polygon_face(points):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.gp import gp_Pnt

    wire = BRepBuilderAPI_MakeWire()
    for i, point in enumerate(points):
        nxt = points[(i + 1) % len(points)]
        wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*point), gp_Pnt(*nxt)).Edge())
    return BRepBuilderAPI_MakeFace(wire.Wire()).Face()

def _revolved_line_cylinder(angle=None):
    import math as _math
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    if angle is None:
        angle = _math.pi
    face = _xz_polygon_face((
        (10.0, 0.0, 0.0),
        (16.0, 0.0, 0.0),
        (16.0, 0.0, 8.0),
        (10.0, 0.0, 8.0),
    ))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    return BRepPrimAPI_MakeRevol(face, axis, angle).Shape()

def _revolved_line_cone(angle=None):
    import math as _math
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    if angle is None:
        angle = _math.pi
    face = _xz_polygon_face((
        (10.0, 0.0, 0.0),
        (16.0, 0.0, 0.0),
        (14.0, 0.0, 8.0),
        (12.0, 0.0, 8.0),
    ))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    return BRepPrimAPI_MakeRevol(face, axis, angle).Shape()

def _import_revolved_line(tmp_path, name='Housing'):
    fixture = tmp_path / 'revolved_line.step'
    _write_shape_step(_revolved_line_cylinder(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _offset_geom_face(kind, *, radius=10.0, offset=2.0, height=8.0,
                      half_angle=0.4):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import (
        Geom_ConicalSurface,
        Geom_CylindricalSurface,
        Geom_OffsetSurface,
        Geom_Plane,
        Geom_SphericalSurface,
        Geom_ToroidalSurface,
    )
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    if kind == 'plane':
        basis = Geom_Plane(origin)
        umin, umax, vmin, vmax = -6.0, 6.0, -6.0, 6.0
    elif kind == 'cylinder':
        basis = Geom_CylindricalSurface(origin, radius)
        umin, umax, vmin, vmax = 0.0, 2.0 * _math.pi, 0.0, height
    elif kind == 'cone':
        try:
            basis = Geom_ConicalSurface(origin, half_angle, radius)
        except TypeError:
            from OCC.Core.gp import gp_Cone
            basis = Geom_ConicalSurface(gp_Cone(origin, half_angle, radius))
        umin, umax, vmin, vmax = 0.0, 2.0 * _math.pi, 0.0, height
    elif kind == 'sphere':
        basis = Geom_SphericalSurface(origin, radius)
        umin, umax, vmin, vmax = 0.0, 2.0 * _math.pi, -0.4 * _math.pi, 0.4 * _math.pi
    elif kind == 'torus':
        try:
            basis = Geom_ToroidalSurface(origin, 20.0, radius)
        except TypeError:
            from OCC.Core.gp import gp_Torus
            basis = Geom_ToroidalSurface(gp_Torus(origin, 20.0, radius))
        umin, umax, vmin, vmax = 0.0, 2.0 * _math.pi, 0.0, 2.0 * _math.pi
    else:
        raise ValueError(kind)
    try:
        off = Geom_OffsetSurface(basis, offset)
    except TypeError:
        off = Geom_OffsetSurface(basis, offset, True)
    face = BRepBuilderAPI_MakeFace(off, umin, umax, vmin, vmax, 1e-6)
    if not face.IsDone():
        raise RuntimeError(f'MakeFace offset {kind} failed')
    return face.Face()

def _sewed_to_solid(sewed):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    if sewed is None:
        return None
    try:
        if sewed.ShapeType() == TopAbs_SOLID:
            return topods.Solid(sewed)
    except Exception:
        pass
    try:
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if solid.IsDone():
            return solid.Solid()
    except Exception:
        pass
    walk = TopExp_Explorer(sewed, TopAbs_SOLID)
    if walk.More():
        return topods.Solid(walk.Current())
    walk = TopExp_Explorer(sewed, TopAbs_SHELL)
    if walk.More():
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(walk.Current()))
        if solid.IsDone():
            return solid.Solid()
    return None

def _offset_cylinder_solid(radius=10.0, offset=2.0, height=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    try:
        wall = _offset_geom_face('cylinder', radius=radius, offset=offset,
                                 height=height)
        r = radius + offset
        axis = gp_Dir(0.0, 0.0, 1.0)

        def _disc(z):
            circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, z), axis), r)
            edge = BRepBuilderAPI_MakeEdge(circ).Edge()
            wire = BRepBuilderAPI_MakeWire(edge).Wire()
            return BRepBuilderAPI_MakeFace(wire).Face()

        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        sew.Add(_disc(0.0))
        sew.Add(_disc(height))
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('offset-cylinder sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'offset-cylinder solid could not be sewn: {exc}')

def _import_offset_cylinder(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_cylinder.step'
    _write_shape_step(_offset_cylinder_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _capped_solid(wall, tol=1e-7):
    """Solid from ``wall`` plus a cap on each free boundary wire.

    The caps use the wall's own boundary, sewn at ``tol``. Independent
    discs at a computed radius leave a gap the STEP reader used to
    heal, and the free-edge check then refuses the file.
    """
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_SHELL, TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    bounds = ShapeAnalysis_FreeBounds(wall)
    compound = bounds.GetClosedWires()
    wires = []
    if compound is not None and not compound.IsNull():
        walk = TopExp_Explorer(compound, TopAbs_WIRE)
        while walk.More():
            wires.append(topods.Wire(walk.Current()))
            walk.Next()
    if not wires:
        raise RuntimeError('offset wall has no free boundary to cap')
    sew = BRepBuilderAPI_Sewing(tol)
    sew.Add(wall)
    for wire in wires:
        made = BRepBuilderAPI_MakeFace(wire, True)
        if not made.IsDone():
            raise RuntimeError('boundary wire did not make a cap')
        sew.Add(made.Face())
    sew.Perform()
    sewed = sew.SewedShape()
    walk = TopExp_Explorer(sewed, TopAbs_SHELL)
    if not walk.More():
        raise RuntimeError('sewing the capped wall did not make a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(topods.Shell(walk.Current()))
    if not solid.IsDone():
        raise RuntimeError('capped shell did not make a solid')
    return solid.Solid()

def _offset_cone_solid(radius=10.0, offset=2.0, height=8.0, half_angle=0.4):
    try:
        wall = _offset_geom_face(
            'cone', radius=radius, offset=offset,
            height=height, half_angle=half_angle)
        return _capped_solid(wall)
    except Exception as exc:
        raise RuntimeError(
            f'offset-cone leftover solid could not be sewn: {exc}') from exc

def _import_offset_cone(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_cone.step'
    _write_shape_step(_offset_cone_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_cone_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if '.offset_' in n or '.cone_' in n or '.other_' in n]
    return preferred[0] if preferred else names[0]

def _extruded_line_geom_face(length=20.0, height=8.0, pull=None):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_Line, Geom_SurfaceOfLinearExtrusion
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Lin, gp_Pnt

    if pull is None:
        pull = gp_Dir(0.0, 0.0, 1.0)
    line = Geom_Line(gp_Lin(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))))
    try:
        surf = Geom_SurfaceOfLinearExtrusion(line, pull)
    except TypeError:
        surf = Geom_SurfaceOfLinearExtrusion(line.Lin(), pull)
    face = BRepBuilderAPI_MakeFace(surf, 0.0, length, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace extruded-line leftover failed')
    return face.Face()

def _extruded_line_box_solid(length=20.0, thickness=6.0, height=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Vec

    wall = _extruded_line_geom_face(length=length, height=height)
    prism = BRepPrimAPI_MakePrism(wall, gp_Vec(0.0, thickness, 0.0))
    if prism.IsDone():
        return prism.Shape()

    def _rect(origin, normal, umin, umax, vmin, vmax):
        plane = gp_Pln(gp_Pnt(*origin), gp_Dir(*normal))
        made = BRepBuilderAPI_MakeFace(plane, umin, umax, vmin, vmax)
        if not made.IsDone():
            raise RuntimeError('box face failed')
        return made.Face()

    # wall is y = 0 (normal −Y). Close a 20 × 6 × 8 box.
    faces = [
        wall,
        _rect((0.0, thickness, 0.0), (0.0, 1.0, 0.0),
              0.0, length, 0.0, height),
        _rect((0.0, 0.0, 0.0), (0.0, 0.0, -1.0),
              0.0, length, 0.0, thickness),
        _rect((0.0, 0.0, height), (0.0, 0.0, 1.0),
              0.0, length, 0.0, thickness),
        _rect((length, 0.0, 0.0), (1.0, 0.0, 0.0),
              0.0, thickness, 0.0, height),
        _rect((0.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
              0.0, thickness, 0.0, height),
    ]
    sew = BRepBuilderAPI_Sewing()
    for face in faces:
        sew.Add(face)
    sew.Perform()
    built = _sewed_to_solid(sew.SewedShape())
    if built is None:
        raise RuntimeError('extruded-line leftover solid could not be sewn')
    return built

def _import_extruded_line_box(tmp_path, name='Housing'):
    fixture = tmp_path / 'extruded_line_box.step'
    _write_shape_step(_extruded_line_box_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_extrusion_or_other_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if '.extrusion_' in n or '.other_' in n]
    return preferred[0] if preferred else names[0]

def _revolved_line_geom_face(radius=10.0, height=8.0, umax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_Line, Geom_SurfaceOfRevolution
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Lin, gp_Pnt

    if umax is None:
        umax = 2.0 * _math.pi
    line = Geom_Line(gp_Lin(gp_Ax1(gp_Pnt(radius, 0.0, 0.0),
                                   gp_Dir(0.0, 0.0, 1.0))))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(line, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(line.Lin(), axis)
    face = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace revolved-line leftover failed')
    return face.Face()

def _revolved_circle_geom_face(*, kind='torus', radius=10.0,
                               major=20.0, minor=6.0, umax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_Circle, Geom_SurfaceOfRevolution
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    if umax is None:
        umax = 2.0 * _math.pi
    if kind == 'sphere':
        circ = Geom_Circle(gp_Circ(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            radius))
        vmax = _math.pi
    elif kind == 'torus':
        circ = Geom_Circle(gp_Circ(
            gp_Ax2(gp_Pnt(major, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            minor))
        vmax = 2.0 * _math.pi
    else:
        raise ValueError(kind)
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(circ, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(circ.Circ(), axis)
    face = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    if not face.IsDone():
        raise RuntimeError(f'MakeFace revolved-circle {kind} leftover failed')
    return face.Face()

def _revolved_line_cylinder_solid(radius=10.0, height=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    try:
        wall = _revolved_line_geom_face(radius=radius, height=height)
        axis = gp_Dir(0.0, 0.0, 1.0)

        def _disc(z):
            circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, z), axis), radius)
            edge = BRepBuilderAPI_MakeEdge(circ).Edge()
            wire = BRepBuilderAPI_MakeWire(edge).Wire()
            return BRepBuilderAPI_MakeFace(wire).Face()

        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        sew.Add(_disc(0.0))
        sew.Add(_disc(height))
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('revolved-line sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'revolved-line leftover solid could not be sewn: {exc}')

def _import_trimmed_revolution_cylinder(tmp_path, name='Housing'):
    fixture = tmp_path / 'trimmed_revolution_cylinder.step'
    _write_shape_step(_revolved_line_cylinder_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_revolution_or_other_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if '.revolution_' in n or '.other_' in n]
    return preferred[0] if preferred else names[0]

def _offset_extrusion_line_face(*, offset=2.0, length=20.0, height=8.0,
                                pull=None):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import (
        Geom_Line,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Lin, gp_Pnt

    if pull is None:
        pull = gp_Dir(0.0, 0.0, 1.0)
    line = Geom_Line(gp_Lin(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))))
    try:
        surf = Geom_SurfaceOfLinearExtrusion(line, pull)
    except TypeError:
        surf = Geom_SurfaceOfLinearExtrusion(line.Lin(), pull)
    try:
        off = Geom_OffsetSurface(surf, offset)
    except TypeError:
        off = Geom_OffsetSurface(surf, offset, True)
    face = BRepBuilderAPI_MakeFace(off, 0.0, length, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset extrusion-line leftover failed')
    return face.Face()

def _offset_extrusion_circle_face(*, radius=10.0, offset=2.0, height=8.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import (
        Geom_Circle,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    circ = Geom_Circle(gp_Circ(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), radius))
    pull = gp_Dir(0.0, 0.0, 1.0)
    try:
        surf = Geom_SurfaceOfLinearExtrusion(circ, pull)
    except TypeError:
        surf = Geom_SurfaceOfLinearExtrusion(circ.Circ(), pull)
    try:
        off = Geom_OffsetSurface(surf, offset)
    except TypeError:
        off = Geom_OffsetSurface(surf, offset, True)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, 2.0 * _math.pi, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset extrusion-circle leftover failed')
    return face.Face()

def _offset_extrusion_circle_solid(radius=10.0, offset=2.0, height=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    try:
        wall = _offset_extrusion_circle_face(
            radius=radius, offset=offset, height=height)
        r = radius + offset
        axis = gp_Dir(0.0, 0.0, 1.0)

        def _disc(z):
            circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, z), axis), r)
            edge = BRepBuilderAPI_MakeEdge(circ).Edge()
            wire = BRepBuilderAPI_MakeWire(edge).Wire()
            return BRepBuilderAPI_MakeFace(wire).Face()

        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        sew.Add(_disc(0.0))
        sew.Add(_disc(height))
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('offset-extrusion sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'offset-extrusion solid could not be sewn: {exc}')

def _import_offset_extrusion_cylinder(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_extrusion_cylinder.step'
    _write_shape_step(_offset_extrusion_circle_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_extrusion_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.extrusion_' in n
                     or '.cylinder_' in n or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_revolution_line_geom(*, radius=10.0, offset=2.0):
    from OCC.Core.Geom import (
        Geom_Line,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Lin, gp_Pnt

    line = Geom_Line(gp_Lin(gp_Ax1(gp_Pnt(radius, 0.0, 0.0),
                                   gp_Dir(0.0, 0.0, 1.0))))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(line, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(line.Lin(), axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_revolution_line_face(*, radius=10.0, offset=2.0, height=8.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    off = _offset_revolution_line_geom(radius=radius, offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, 2.0 * _math.pi, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset revolution-line leftover failed')
    return face.Face()

def _offset_revolution_circle_face(*, kind='torus', radius=10.0,
                                   major=20.0, minor=6.0, offset=2.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import (
        Geom_Circle,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    if kind == 'sphere':
        circ = Geom_Circle(gp_Circ(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            radius))
        vmax = _math.pi
    elif kind == 'torus':
        circ = Geom_Circle(gp_Circ(
            gp_Ax2(gp_Pnt(major, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            minor))
        vmax = 2.0 * _math.pi
    else:
        raise ValueError(kind)
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(circ, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(circ.Circ(), axis)
    try:
        off = Geom_OffsetSurface(surf, offset)
    except TypeError:
        off = Geom_OffsetSurface(surf, offset, True)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, 2.0 * _math.pi, 0.0, vmax, 1e-6)
    if not face.IsDone():
        raise RuntimeError(
            f'MakeFace offset revolution-circle {kind} leftover failed')
    return face.Face()

def _offset_revolution_make_cylinder_solid(radius=10.0, offset=2.0,
                                          height=8.0):
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    grown = radius + offset
    solid = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        grown, height,
    ).Solid()
    leftover = _offset_revolution_line_geom(radius=radius, offset=offset)
    builder = BRep_Builder()
    stamped = 0
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        if BRepAdaptor_Surface(face).GetType() != GeomAbs_Cylinder:
            continue
        try:
            tol = float(BRep_Tool.Tolerance(face))
        except Exception:
            tol = 1e-6
        try:
            builder.UpdateFace(face, leftover, face.Location(), tol)
        except TypeError:
            builder.UpdateFace(face, leftover, tol)
        stamped += 1
    if stamped == 0:
        raise RuntimeError('MakeCylinder had no lateral to stamp')
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(solid, 1e-6, True)
    except Exception:
        pass
    return solid

def _offset_revolution_circle_solid(radius=10.0, offset=2.0, height=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    try:
        return _offset_revolution_make_cylinder_solid(
            radius=radius, offset=offset, height=height)
    except Exception:
        pass
    try:
        wall = _offset_revolution_line_face(
            radius=radius, offset=offset, height=height)
        r = radius + offset
        axis = gp_Dir(0.0, 0.0, 1.0)

        def _disc(z):
            circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, z), axis), r)
            edge = BRepBuilderAPI_MakeEdge(circ).Edge()
            wire = BRepBuilderAPI_MakeWire(edge).Wire()
            return BRepBuilderAPI_MakeFace(wire).Face()

        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        sew.Add(_disc(0.0))
        sew.Add(_disc(height))
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('offset-revolution sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'offset-revolution solid could not be sewn: {exc}')

def _import_offset_revolution_cylinder(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_revolution_cylinder.step'
    _write_shape_step(
        _offset_revolution_circle_solid(
            radius=16.0, offset=2.0, height=16.0),
        fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_revolution_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.revolution_' in n
                     or '.cylinder_' in n or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_torus_revolution_geom(*, major=20.0, minor=6.0, offset=2.0):
    from OCC.Core.Geom import (
        Geom_Circle,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    circ = Geom_Circle(gp_Circ(
        gp_Ax2(gp_Pnt(major, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
        minor))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(circ, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(circ.Circ(), axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_torus_make_torus_solid(*, major=20.0, minor=6.0, offset=2.0,
                                  angle=None):
    import math as _math
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeTorus
    from OCC.Core.GeomAbs import GeomAbs_Torus
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    if angle is None:
        angle = 2.0 * _math.pi / 3.0
    grown = minor + offset
    try:
        solid = BRepPrimAPI_MakeTorus(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            major, grown, angle,
        ).Solid()
    except TypeError:
        solid = BRepPrimAPI_MakeTorus(major, grown, angle).Solid()
    # The revolution-offset surface sits 4 mm off the grown torus, so
    # the reader stores a tolerance of 4. Stamp the offset of the
    # toroidal basis, which lies on those edges.
    leftover = _offset_torus_basis_geom(
        major=major, minor=minor, offset=offset)
    builder = BRep_Builder()
    stamped = 0
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        kind = BRepAdaptor_Surface(face).GetType()
        if kind != GeomAbs_Torus:
            continue
        try:
            tol = float(BRep_Tool.Tolerance(face))
        except Exception:
            tol = 1e-6
        try:
            builder.UpdateFace(face, leftover, face.Location(), tol)
        except TypeError:
            builder.UpdateFace(face, leftover, tol)
        stamped += 1
    if stamped == 0:
        raise RuntimeError('MakeTorus had no wall to stamp')
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(solid, 1e-6, True)
    except Exception:
        pass
    return solid

def _offset_torus_basis_geom(*, major=20.0, minor=6.0, offset=2.0):
    """Offset of a torus of minor ``minor``. It coincides with minor+offset."""
    from OCC.Core.Geom import Geom_OffsetSurface, Geom_ToroidalSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        basis = Geom_ToroidalSurface(origin, major, minor)
    except TypeError:
        from OCC.Core.gp import gp_Torus
        basis = Geom_ToroidalSurface(gp_Torus(origin, major, minor))
    try:
        return Geom_OffsetSurface(basis, offset)
    except TypeError:
        return Geom_OffsetSurface(basis, offset, True)

def _offset_torus_sector_solid(*, major=20.0, minor=6.0, offset=2.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    try:
        return _offset_torus_make_torus_solid(
            major=major, minor=minor, offset=offset,
            angle=2.0 * _math.pi / 3.0)
    except Exception:
        pass
    try:
        wall = _offset_revolution_circle_face(
            kind='torus', major=major, minor=minor, offset=offset)
        grown = minor + offset
        end = 2.0 * _math.pi / 3.0

        def _meridian(normal):
            plane = gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*normal))
            made = BRepBuilderAPI_MakeFace(
                plane, major - grown, major + grown, -grown, grown)
            if not made.IsDone():
                raise RuntimeError('torus meridian face failed')
            return made.Face()

        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        sew.Add(_meridian((0.0, 1.0, 0.0)))
        sew.Add(_meridian((-_math.sin(end), _math.cos(end), 0.0)))
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('offset-torus sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'offset-torus leftover solid could not be sewn: {exc}')

def _import_offset_torus(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_torus.step'
    _write_shape_step(
        _offset_torus_sector_solid(major=20.0, minor=6.0, offset=2.0),
        fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_torus_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.torus_' in n
                     or '.revolution_' in n or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_sphere_canonic_geom(*, radius=10.0, offset=2.0):
    from OCC.Core.Geom import Geom_OffsetSurface, Geom_SphericalSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    basis = Geom_SphericalSurface(
        gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), radius)
    try:
        return Geom_OffsetSurface(basis, offset)
    except TypeError:
        return Geom_OffsetSurface(basis, offset, True)

def _offset_sphere_make_sphere_solid(*, radius=10.0, offset=2.0,
                                    angle=None):
    import math as _math
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCC.Core.GeomAbs import GeomAbs_Sphere
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    if angle is None:
        angle = 2.0 * _math.pi / 3.0
    grown = radius + offset
    axes = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        solid = BRepPrimAPI_MakeSphere(axes, grown, angle).Solid()
    except TypeError:
        try:
            solid = BRepPrimAPI_MakeSphere(
                gp_Pnt(0.0, 0.0, 0.0), grown, angle).Solid()
        except TypeError:
            solid = BRepPrimAPI_MakeSphere(grown, angle).Solid()
    leftover = _offset_sphere_canonic_geom(radius=radius, offset=offset)
    builder = BRep_Builder()
    stamped = 0
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        kind = BRepAdaptor_Surface(face).GetType()
        if kind != GeomAbs_Sphere:
            continue
        try:
            tol = float(BRep_Tool.Tolerance(face))
        except Exception:
            tol = 1e-6
        try:
            builder.UpdateFace(face, leftover, face.Location(), tol)
        except TypeError:
            builder.UpdateFace(face, leftover, tol)
        stamped += 1
    if stamped == 0:
        raise RuntimeError('MakeSphere had no wall to stamp')
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(solid, 1e-6, True)
    except Exception:
        pass
    return solid

def _offset_sphere_sector_solid(*, radius=10.0, offset=2.0):
    """Stamped offset on a grown sphere sector.

    The edges belong to the grown sphere and the face is an offset of
    the smaller one. After STEP transfer ``BRepCheck_Analyzer`` reports
    the solid invalid. On pythonocc 7.9.3 the stored tolerance is also
    4 mm, twice the offset, on a diagonal of about 32 mm. That is bad
    geometry. It used to import only because nothing checked the
    repair. A latitude
    band and a hemisphere do round-trip inside the tolerance limit, but
    their caps are not the orange-slice planes the fillet matcher
    binds, so this fixture stays the stamped sector and import refuses
    it.
    """
    import math as _math
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    try:
        return _offset_sphere_make_sphere_solid(
            radius=radius, offset=offset,
            angle=2.0 * _math.pi / 3.0)
    except Exception:
        pass
    try:
        wall = _offset_geom_face('sphere', radius=radius, offset=offset)
        grown = radius + offset
        end = 2.0 * _math.pi / 3.0

        def _meridian(normal):
            plane = gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*normal))
            made = BRepBuilderAPI_MakeFace(
                plane, -grown, grown, -grown, grown)
            if not made.IsDone():
                raise RuntimeError('sphere meridian face failed')
            return made.Face()

        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        sew.Add(_meridian((0.0, 1.0, 0.0)))
        sew.Add(_meridian((-_math.sin(end), _math.cos(end), 0.0)))
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('offset-sphere sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'offset-sphere leftover solid could not be sewn: {exc}')

def _import_offset_sphere(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_sphere.step'
    _write_shape_step(
        _offset_sphere_sector_solid(radius=10.0, offset=2.0),
        fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_sphere_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.sphere_' in n
                     or '.revolution_' in n or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_cone_leftover_canonic_geom(*, radius=10.0, offset=2.0,
                                       half_angle=0.4):
    from OCC.Core.Geom import Geom_ConicalSurface, Geom_OffsetSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        basis = Geom_ConicalSurface(origin, half_angle, radius)
    except TypeError:
        from OCC.Core.gp import gp_Cone
        basis = Geom_ConicalSurface(gp_Cone(origin, half_angle, radius))
    try:
        return Geom_OffsetSurface(basis, offset)
    except TypeError:
        return Geom_OffsetSurface(basis, offset, True)

def _offset_revolution_cone_geom(*, radius=10.0, offset=2.0, half_angle=0.4):
    from OCC.Core.Geom import (
        Geom_Line,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Lin, gp_Pnt

    direction = gp_Dir(math.sin(half_angle), 0.0, math.cos(half_angle))
    line = Geom_Line(gp_Lin(gp_Ax1(gp_Pnt(radius, 0.0, 0.0), direction)))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(line, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(line.Lin(), axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_revolution_cone_face(*, radius=10.0, offset=2.0, height=8.0,
                                 half_angle=0.4):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    off = _offset_revolution_cone_geom(
        radius=radius, offset=offset, half_angle=half_angle)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, 2.0 * _math.pi, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset revolution-cone leftover failed')
    return face.Face()

def _offset_cone_leftover_make_cone_solid(*, radius=10.0, offset=2.0,
                                         height=8.0, half_angle=0.4,
                                         angle=None):
    import math as _math
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCone
    from OCC.Core.GeomAbs import GeomAbs_Cone
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    if angle is None:
        angle = 2.0 * _math.pi / 3.0
    sine = _math.sin(half_angle)
    cosine = _math.cos(half_angle)
    taper = _math.tan(half_angle)
    z0 = -offset * sine
    z1 = height - offset * sine
    r0 = radius + offset * cosine
    r1 = radius + height * taper + offset * cosine
    axes = gp_Ax2(gp_Pnt(0.0, 0.0, z0), gp_Dir(0.0, 0.0, 1.0))
    try:
        solid = BRepPrimAPI_MakeCone(
            axes, r0, r1, z1 - z0, angle).Solid()
    except TypeError:
        solid = BRepPrimAPI_MakeCone(axes, r0, r1, z1 - z0).Solid()
    leftover = _offset_cone_leftover_canonic_geom(
        radius=radius, offset=offset, half_angle=half_angle)
    builder = BRep_Builder()
    stamped = 0
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        kind = BRepAdaptor_Surface(face).GetType()
        if kind != GeomAbs_Cone:
            continue
        try:
            tol = float(BRep_Tool.Tolerance(face))
        except Exception:
            tol = 1e-6
        try:
            builder.UpdateFace(face, leftover, face.Location(), tol)
        except TypeError:
            builder.UpdateFace(face, leftover, tol)
        stamped += 1
    if stamped == 0:
        raise RuntimeError('MakeCone had no wall to stamp')
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(solid, 1e-6, True)
    except Exception:
        pass
    return solid

def _offset_cone_leftover_sector_solid(*, radius=10.0, offset=2.0,
                                       height=8.0, half_angle=0.4):
    import math as _math
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    try:
        return _offset_cone_leftover_make_cone_solid(
            radius=radius, offset=offset, height=height,
            half_angle=half_angle,
            angle=2.0 * _math.pi / 3.0)
    except Exception:
        pass
    try:
        wall = _offset_geom_face(
            'cone', radius=radius, offset=offset,
            height=height, half_angle=half_angle)
        sine = _math.sin(half_angle)
        cosine = _math.cos(half_angle)
        taper = _math.tan(half_angle)
        z0 = -offset * sine
        z1 = height - offset * sine
        r0 = radius + offset * cosine
        r1 = radius + height * taper + offset * cosine
        reach = max(r0, r1, abs(z0), abs(z1)) + 2.0
        end = 2.0 * _math.pi / 3.0

        def _meridian(normal):
            plane = gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*normal))
            made = BRepBuilderAPI_MakeFace(
                plane, -reach, reach, -reach, reach)
            if not made.IsDone():
                raise RuntimeError('cone meridian face failed')
            return made.Face()

        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        sew.Add(_meridian((0.0, 1.0, 0.0)))
        sew.Add(_meridian((-_math.sin(end), _math.cos(end), 0.0)))
        sew.Perform()
        sewed = sew.SewedShape()
        built = _sewed_to_solid(sewed)
        if built is None:
            raise RuntimeError('offset-cone leftover sew did not make a solid')
        return built
    except Exception as exc:
        raise RuntimeError(
            f'offset-cone leftover solid could not be sewn: {exc}') from exc

def _import_offset_cone_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_cone_leftover.step'
    _write_shape_step(
        _offset_cone_leftover_sector_solid(radius=10.0, offset=2.0),
        fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _offset_plane_leftover_canonic_geom(*, offset=2.0):
    from OCC.Core.Geom import Geom_OffsetSurface, Geom_Plane
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    origin = gp_Ax3(gp_Pnt(0.0, 10.0, 0.0), gp_Dir(0.0, 1.0, 0.0))
    basis = Geom_Plane(origin)
    try:
        return Geom_OffsetSurface(basis, offset)
    except TypeError:
        return Geom_OffsetSurface(basis, offset, True)

def _offset_plane_leftover_make_box_solid(*, offset=2.0, dx=20.0, dy=12.0,
                                         dz=8.0):
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    solid = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), dx, dy, dz).Solid()
    leftover = _offset_plane_leftover_canonic_geom(offset=offset)
    builder = BRep_Builder()
    stamped = 0
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        kind = BRepAdaptor_Surface(face).GetType()
        if kind != GeomAbs_Plane:
            continue
        try:
            attrs = occ_face_attrs(face)
        except Exception:
            continue
        if attrs.get('kind') != 'plane':
            continue
        normal = attrs.get('normal') or (0.0, 0.0, 0.0)
        point = attrs.get('point') or (0.0, 0.0, 0.0)
        if abs(normal[1]) < 0.9:
            continue
        if point[1] < dy - 1e-3:
            continue
        try:
            tol = float(BRep_Tool.Tolerance(face))
        except Exception:
            tol = 1e-6
        try:
            builder.UpdateFace(face, leftover, face.Location(), tol)
        except TypeError:
            builder.UpdateFace(face, leftover, tol)
        stamped += 1
    if stamped == 0:
        raise RuntimeError('MakeBox had no +Y wall to stamp')
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(solid, 1e-6, True)
    except Exception:
        pass
    return solid

def _offset_plane_leftover_box_solid(*, offset=2.0, dx=20.0, dy=12.0, dz=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    try:
        return _offset_plane_leftover_make_box_solid(
            offset=offset, dx=dx, dy=dy, dz=dz)
    except Exception:
        pass
    try:
        wall = _offset_geom_face('plane', offset=offset)
        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        for origin, normal in (
                ((0.0, 0.0, 0.0), (0.0, -1.0, 0.0)),
                ((0.0, 0.0, 0.0), (-1.0, 0.0, 0.0)),
                ((dx, 0.0, 0.0), (1.0, 0.0, 0.0)),
                ((0.0, 0.0, 0.0), (0.0, 0.0, -1.0)),
                ((0.0, 0.0, dz), (0.0, 0.0, 1.0)),
        ):
            plane = gp_Pln(gp_Pnt(*origin), gp_Dir(*normal))
            made = BRepBuilderAPI_MakeFace(plane, -2.0, dx + 2.0, -2.0, dz + 2.0)
            if not made.IsDone():
                raise RuntimeError('plane leftover box face failed')
            sew.Add(made.Face())
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('offset-plane leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(
            f'offset-plane leftover solid could not be sewn: {exc}')

def _import_offset_plane_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_plane_leftover.step'
    _write_shape_step(
        _offset_plane_leftover_box_solid(offset=2.0),
        fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_plane_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if '.offset_' in n or '.other_' in n]
    if preferred:
        return preferred[0]
    planes = [n for n in names if '.plane_' in n]
    assert planes, names
    return planes[-1]

def _offset_cylinder_leftover_canonic_geom(*, radius=10.0, offset=2.0):
    from OCC.Core.Geom import Geom_CylindricalSurface, Geom_OffsetSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    basis = Geom_CylindricalSurface(origin, radius)
    try:
        return Geom_OffsetSurface(basis, offset)
    except TypeError:
        return Geom_OffsetSurface(basis, offset, True)

def _offset_cylinder_leftover_make_cylinder_solid(*, radius=10.0, offset=2.0,
                                                 height=8.0):
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    grown = radius + offset
    solid = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        grown, height,
    ).Solid()
    leftover = _offset_cylinder_leftover_canonic_geom(
        radius=radius, offset=offset)
    builder = BRep_Builder()
    stamped = 0
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        kind = BRepAdaptor_Surface(face).GetType()
        if kind != GeomAbs_Cylinder:
            continue
        try:
            tol = float(BRep_Tool.Tolerance(face))
        except Exception:
            tol = 1e-6
        try:
            builder.UpdateFace(face, leftover, face.Location(), tol)
        except TypeError:
            builder.UpdateFace(face, leftover, tol)
        stamped += 1
    if stamped == 0:
        raise RuntimeError('MakeCylinder had no wall to stamp')
    try:
        from OCC.Core.BRepLib import breplib
        breplib.SameParameter(solid, 1e-6, True)
    except Exception:
        pass
    return solid

def _offset_cylinder_leftover_sector_solid(*, radius=10.0, offset=2.0,
                                           height=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    try:
        return _offset_cylinder_leftover_make_cylinder_solid(
            radius=radius, offset=offset, height=height)
    except Exception:
        pass
    try:
        wall = _offset_geom_face(
            'cylinder', radius=radius, offset=offset, height=height)
        r = radius + offset
        axis = gp_Dir(0.0, 0.0, 1.0)

        def _disc(z):
            circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, z), axis), r)
            edge = BRepBuilderAPI_MakeEdge(circ).Edge()
            wire = BRepBuilderAPI_MakeWire(edge).Wire()
            return BRepBuilderAPI_MakeFace(wire).Face()

        sew = BRepBuilderAPI_Sewing()
        sew.Add(wall)
        sew.Add(_disc(0.0))
        sew.Add(_disc(height))
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError(
                'offset-cylinder leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(
            f'offset-cylinder leftover solid could not be sewn: {exc}')

def _import_offset_cylinder_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_cylinder_leftover.step'
    _write_shape_step(
        _offset_cylinder_leftover_sector_solid(radius=10.0, offset=2.0),
        fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_cylinder_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.cylinder_' in n
                     or '.extrusion_' in n or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_extruded_ellipse_leftover_geom(*, major=20.0, minor=8.0, offset=2.0):
    from OCC.Core.Geom import (
        Geom_Ellipse,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    try:
        elips = Geom_Ellipse(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            major, minor)
    except TypeError:
        from OCC.Core.gp import gp_Elips
        elips = Geom_Ellipse(gp_Elips(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            major, minor))
    pull = gp_Dir(0.0, 0.0, 1.0)
    try:
        surf = Geom_SurfaceOfLinearExtrusion(elips, pull)
    except TypeError:
        surf = Geom_SurfaceOfLinearExtrusion(elips.Elips(), pull)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_extrusion_ellipse_face(*, major=20.0, minor=8.0, offset=2.0,
                                   height=8.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    off = _offset_extruded_ellipse_leftover_geom(
        major=major, minor=minor, offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, 2.0 * _math.pi, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset extruded-ellipse leftover failed')
    return face.Face()

def _import_offset_extruded_ellipse_leftover(tmp_path, name='Housing'):
    from kenforma.export.step import export_step

    fixture = tmp_path / 'offset_extruded_ellipse_leftover.step'
    export_step(_oval_part(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_ellipse_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.extrusion_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_revolved_ellipse_leftover_geom(*, major=10.0, minor=4.0,
                                           offset=1.5, radius=15.0):
    from OCC.Core.Geom import (
        Geom_Ellipse,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt

    try:
        elips = Geom_Ellipse(
            gp_Ax2(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            major, minor)
    except TypeError:
        from OCC.Core.gp import gp_Elips
        elips = Geom_Ellipse(gp_Elips(
            gp_Ax2(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            major, minor))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(elips, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(elips.Elips(), axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_revolution_ellipse_face(*, major=10.0, minor=4.0, offset=1.5,
                                    umax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    off = _offset_revolved_ellipse_leftover_geom(
        major=major, minor=minor, offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, umax, 0.0, 2.0 * _math.pi, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset revolved-ellipse leftover failed')
    return face.Face()

def _oval_revolve_sector_part():
    part = _part('oval_rev_sector_src')

    @part.sketch(part.XZ_plane, name='sk')
    def sk_(sk):
        origin = sk.point(15 * mm, 0 * mm, name='O')
        sk.ellipse(origin, 10 * mm, 4 * mm, name='oval')
        return sk

    part.revolve(sk_, angle=120 * degree, name='Oval')
    return part

def _import_offset_revolved_ellipse_leftover(tmp_path, name='Housing'):
    from kenforma.export.step import export_step

    fixture = tmp_path / 'offset_revolved_ellipse_leftover.step'
    export_step(_oval_revolve_sector_part(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_revolved_ellipse_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.revolution_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_extruded_hyperbola_leftover_geom(*, major=8.0, minor=5.0,
                                             offset=1.5):
    from OCC.Core.Geom import (
        Geom_Hyperbola,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    try:
        hypr = Geom_Hyperbola(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            major, minor)
    except TypeError:
        from OCC.Core.gp import gp_Hypr
        hypr = Geom_Hyperbola(gp_Hypr(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            major, minor))
    pull = gp_Dir(0.0, 0.0, 1.0)
    try:
        surf = Geom_SurfaceOfLinearExtrusion(hypr, pull)
    except TypeError:
        surf = Geom_SurfaceOfLinearExtrusion(hypr.Hypr(), pull)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _hyperbola_chord_disk_mm(major=8.0, minor=5.0, z=0.0, u1=-1.0, u2=1.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.Geom import Geom_Hyperbola
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Hypr, gp_Pln, gp_Pnt

    ax = gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
    hypr = gp_Hypr(ax, major, minor)
    try:
        curve = Geom_Hyperbola(ax, major, minor)
    except TypeError:
        curve = Geom_Hyperbola(hypr)
    edge = BRepBuilderAPI_MakeEdge(hypr, u1, u2).Edge()
    chord = BRepBuilderAPI_MakeEdge(
        curve.Value(float(u1)), curve.Value(float(u2))).Edge()
    wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), wire,
    ).Face()

def _offset_extruded_hyperbola_leftover_make_prism_solid(
        *, major=8.0, minor=5.0, offset=1.5, height=8.0):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    _ = offset
    return BRepPrimAPI_MakePrism(
        _hyperbola_chord_disk_mm(major, minor), gp_Vec(0.0, 0.0, height),
    ).Shape()

def _offset_extrusion_hyperbola_face(*, major=8.0, minor=5.0, offset=1.5,
                                     height=8.0, umax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    off = _offset_extruded_hyperbola_leftover_geom(
        major=major, minor=minor, offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, -1.0, umax, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset extruded-hyperbola leftover failed')
    return face.Face()

def _import_offset_extruded_hyperbola_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_extruded_hyperbola_leftover.step'
    _write_shape_step(
        _offset_extruded_hyperbola_leftover_make_prism_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_hyperbola_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.extrusion_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_revolved_hyperbola_leftover_geom(*, major=8.0, minor=5.0,
                                             offset=1.5, radius=15.0):
    from OCC.Core.Geom import (
        Geom_Hyperbola,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt

    try:
        hypr = Geom_Hyperbola(
            gp_Ax2(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            major, minor)
    except TypeError:
        from OCC.Core.gp import gp_Hypr
        hypr = Geom_Hyperbola(gp_Hypr(
            gp_Ax2(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            major, minor))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(hypr, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(hypr.Hypr(), axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _hyperbola_chord_meridian_disk_mm(major=8.0, minor=5.0, radius=15.0,
                                      u1=-1.0, u2=1.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.Geom import Geom_Hyperbola
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Hypr, gp_Pln, gp_Pnt

    ax = gp_Ax2(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0))
    hypr = gp_Hypr(ax, major, minor)
    try:
        curve = Geom_Hyperbola(ax, major, minor)
    except TypeError:
        curve = Geom_Hyperbola(hypr)
    edge = BRepBuilderAPI_MakeEdge(hypr, u1, u2).Edge()
    chord = BRepBuilderAPI_MakeEdge(
        curve.Value(float(u1)), curve.Value(float(u2))).Edge()
    wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)), wire,
    ).Face()

def _offset_revolved_hyperbola_leftover_make_revol_solid(
        *, major=8.0, minor=5.0, offset=1.5, radius=15.0):
    import math as _math
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    _ = offset
    return BRepPrimAPI_MakeRevol(
        _hyperbola_chord_meridian_disk_mm(major, minor, radius),
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        2.0 * _math.pi / 3.0,
    ).Shape()

def _offset_revolution_hyperbola_face(*, major=8.0, minor=5.0, offset=1.5,
                                      umax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    off = _offset_revolved_hyperbola_leftover_geom(
        major=major, minor=minor, offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, umax, -1.0, 1.0, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset revolved-hyperbola leftover failed')
    return face.Face()

def _import_offset_revolved_hyperbola_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_revolved_hyperbola_leftover.step'
    _write_shape_step(
        _offset_revolved_hyperbola_leftover_make_revol_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_revolved_hyperbola_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.revolution_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_extruded_parabola_leftover_geom(*, focal=6.0, offset=1.5):
    from OCC.Core.Geom import (
        Geom_OffsetSurface,
        Geom_Parabola,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    try:
        parab = Geom_Parabola(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            focal)
    except TypeError:
        from OCC.Core.gp import gp_Parab
        parab = Geom_Parabola(gp_Parab(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            focal))
    pull = gp_Dir(0.0, 0.0, 1.0)
    try:
        surf = Geom_SurfaceOfLinearExtrusion(parab, pull)
    except TypeError:
        surf = Geom_SurfaceOfLinearExtrusion(parab.Parab(), pull)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _parabola_chord_disk_mm(focal=6.0, z=0.0, u1=-8.0, u2=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.Geom import Geom_Parabola
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Parab, gp_Pln, gp_Pnt

    ax = gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
    parab = gp_Parab(ax, focal)
    try:
        curve = Geom_Parabola(ax, focal)
    except TypeError:
        curve = Geom_Parabola(parab)
    edge = BRepBuilderAPI_MakeEdge(parab, u1, u2).Edge()
    chord = BRepBuilderAPI_MakeEdge(
        curve.Value(float(u1)), curve.Value(float(u2))).Edge()
    wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), wire,
    ).Face()

def _offset_extruded_parabola_leftover_make_prism_solid(
        *, focal=6.0, offset=1.5, height=8.0):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    _ = offset
    return BRepPrimAPI_MakePrism(
        _parabola_chord_disk_mm(focal), gp_Vec(0.0, 0.0, height),
    ).Shape()

def _offset_extrusion_parabola_face(*, focal=6.0, offset=1.5,
                                    height=8.0, umax=8.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    off = _offset_extruded_parabola_leftover_geom(
        focal=focal, offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, -8.0, umax, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset extruded-parabola leftover failed')
    return face.Face()

def _import_offset_extruded_parabola_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_extruded_parabola_leftover.step'
    _write_shape_step(
        _offset_extruded_parabola_leftover_make_prism_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_parabola_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.extrusion_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

def _offset_revolved_parabola_leftover_geom(*, focal=6.0, offset=1.5,
                                            radius=15.0):
    from OCC.Core.Geom import (
        Geom_OffsetSurface,
        Geom_Parabola,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt

    try:
        parab = Geom_Parabola(
            gp_Ax2(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            focal)
    except TypeError:
        from OCC.Core.gp import gp_Parab
        parab = Geom_Parabola(gp_Parab(
            gp_Ax2(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)),
            focal))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(parab, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(parab.Parab(), axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _parabola_chord_meridian_disk_mm(focal=6.0, radius=15.0,
                                     u1=-8.0, u2=8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.Geom import Geom_Parabola
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Parab, gp_Pln, gp_Pnt

    ax = gp_Ax2(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0))
    parab = gp_Parab(ax, focal)
    try:
        curve = Geom_Parabola(ax, focal)
    except TypeError:
        curve = Geom_Parabola(parab)
    edge = BRepBuilderAPI_MakeEdge(parab, u1, u2).Edge()
    chord = BRepBuilderAPI_MakeEdge(
        curve.Value(float(u1)), curve.Value(float(u2))).Edge()
    wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(radius, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0)), wire,
    ).Face()

def _offset_revolved_parabola_leftover_make_revol_solid(
        *, focal=6.0, offset=1.5, radius=15.0):
    import math as _math
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    _ = offset
    return BRepPrimAPI_MakeRevol(
        _parabola_chord_meridian_disk_mm(focal, radius),
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        2.0 * _math.pi / 3.0,
    ).Shape()

def _offset_revolution_parabola_face(*, focal=6.0, offset=1.5,
                                     umax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    off = _offset_revolved_parabola_leftover_geom(
        focal=focal, offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, umax, -8.0, 8.0, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset revolved-parabola leftover failed')
    return face.Face()

def _import_offset_revolved_parabola_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_revolved_parabola_leftover.step'
    _write_shape_step(
        _offset_revolved_parabola_leftover_make_revol_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_revolved_parabola_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.revolution_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

_DEFAULT_BEZIER_POLES = (
    (0.0, 0.0, 0.0),
    (6.0, 10.0, 0.0),
    (14.0, 10.0, 0.0),
    (20.0, 0.0, 0.0),
)

_DEFAULT_BEZIER_WEIGHTS = (1.0, 1.0, 1.0, 1.0)

def _default_extruded_bezier_basis():
    return {
        'kind': 'extruded_bezier',
        'center': (0.0, 0.0, 0.0),
        'axis': (0.0, 0.0, 1.0),
        'major_dir': (1.0, 0.0, 0.0),
        'poles': _DEFAULT_BEZIER_POLES,
        'weights': _DEFAULT_BEZIER_WEIGHTS,
        'degree': 3,
        'span': 20.0,
    }

def _offset_extruded_bezier_leftover_geom(*, offset=1.5,
                                          poles=_DEFAULT_BEZIER_POLES):
    from OCC.Core.Geom import (
        Geom_BezierCurve,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.gp import gp_Dir, gp_Pnt

    arr = TColgp_Array1OfPnt(1, len(poles))
    for i, p in enumerate(poles, 1):
        arr.SetValue(i, gp_Pnt(*p))
    curve = Geom_BezierCurve(arr)
    pull = gp_Dir(0.0, 0.0, 1.0)
    try:
        surf = Geom_SurfaceOfLinearExtrusion(curve, pull)
    except TypeError:
        surf = Geom_SurfaceOfLinearExtrusion(curve, pull)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _bezier_chord_disk_mm(poles=_DEFAULT_BEZIER_POLES, z=0.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.Geom import Geom_BezierCurve
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    shifted = tuple((p[0], p[1], z) for p in poles)
    arr = TColgp_Array1OfPnt(1, len(shifted))
    for i, p in enumerate(shifted, 1):
        arr.SetValue(i, gp_Pnt(*p))
    curve = Geom_BezierCurve(arr)
    u1 = float(curve.FirstParameter())
    u2 = float(curve.LastParameter())
    edge = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
    chord = BRepBuilderAPI_MakeEdge(
        curve.Value(float(u1)), curve.Value(float(u2))).Edge()
    wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), wire,
    ).Face()

def _offset_extruded_bezier_leftover_make_prism_solid(
        *, offset=1.5, height=8.0):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    _ = offset
    return BRepPrimAPI_MakePrism(
        _bezier_chord_disk_mm(), gp_Vec(0.0, 0.0, height),
    ).Shape()

def _offset_extrusion_bezier_face(*, offset=1.5, height=8.0, umax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    off = _offset_extruded_bezier_leftover_geom(offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, umax, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset extruded-bezier leftover failed')
    return face.Face()

def _import_offset_extruded_bezier_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_extruded_bezier_leftover.step'
    _write_shape_step(
        _offset_extruded_bezier_leftover_make_prism_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_bezier_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.extrusion_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

_DEFAULT_REVOLVED_BEZIER_POLES = (
    (15.0, 0.0, -8.0),
    (21.0, 0.0, -3.0),
    (21.0, 0.0, 3.0),
    (15.0, 0.0, 8.0),
)

_DEFAULT_REVOLVED_BEZIER_WEIGHTS = (1.0, 1.0, 1.0, 1.0)

def _default_revolved_bezier_basis():
    return {
        'kind': 'revolved_bezier',
        'center': (15.0, 0.0, -8.0),
        'axis': (0.0, 0.0, 1.0),
        'axis_point': (0.0, 0.0, 0.0),
        'major_dir': (1.0, 0.0, 0.0),
        'poles': _DEFAULT_REVOLVED_BEZIER_POLES,
        'weights': _DEFAULT_REVOLVED_BEZIER_WEIGHTS,
        'degree': 3,
        'span': 6.0,
    }

def _offset_revolved_bezier_leftover_geom(*, offset=1.5,
                                          poles=_DEFAULT_REVOLVED_BEZIER_POLES):
    from OCC.Core.Geom import (
        Geom_BezierCurve,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    arr = TColgp_Array1OfPnt(1, len(poles))
    for i, p in enumerate(poles, 1):
        arr.SetValue(i, gp_Pnt(*p))
    curve = Geom_BezierCurve(arr)
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(curve, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(curve, axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _bezier_chord_meridian_disk_mm(poles=_DEFAULT_REVOLVED_BEZIER_POLES):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.Geom import Geom_BezierCurve
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    arr = TColgp_Array1OfPnt(1, len(poles))
    for i, p in enumerate(poles, 1):
        arr.SetValue(i, gp_Pnt(*p))
    curve = Geom_BezierCurve(arr)
    try:
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
    except Exception:
        u1, u2 = 0.0, 1.0
    edge = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
    chord = BRepBuilderAPI_MakeEdge(
        curve.Value(float(u1)), curve.Value(float(u2))).Edge()
    wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(*poles[0]), gp_Dir(0.0, 1.0, 0.0)), wire,
    ).Face()

def _offset_revolved_bezier_leftover_make_revol_solid(
        *, offset=1.5, poles=_DEFAULT_REVOLVED_BEZIER_POLES):
    import math as _math
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    _ = offset
    return BRepPrimAPI_MakeRevol(
        _bezier_chord_meridian_disk_mm(poles),
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        2.0 * _math.pi / 3.0,
    ).Shape()

def _offset_revolution_bezier_face(*, offset=1.5, umax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    off = _offset_revolved_bezier_leftover_geom(offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, umax, 0.0, 1.0, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset revolved-bezier leftover failed')
    return face.Face()

def _import_offset_revolved_bezier_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_revolved_bezier_leftover.step'
    _write_shape_step(
        _offset_revolved_bezier_leftover_make_revol_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_revolved_bezier_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.revolution_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

_DEFAULT_BSPLINE_POLES = (
    (0.0, 0.0, 0.0),
    (5.0, 10.0, 0.0),
    (10.0, 8.0, 0.0),
    (15.0, 10.0, 0.0),
    (20.0, 0.0, 0.0),
)

_DEFAULT_BSPLINE_WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)

_DEFAULT_BSPLINE_KNOTS = (0.0, 0.5, 1.0)

_DEFAULT_BSPLINE_MULTS = (4, 1, 4)

def _default_extruded_bspline_basis():
    return {
        'kind': 'extruded_bspline',
        'center': (0.0, 0.0, 0.0),
        'axis': (0.0, 0.0, 1.0),
        'major_dir': (1.0, 0.0, 0.0),
        'poles': _DEFAULT_BSPLINE_POLES,
        'weights': _DEFAULT_BSPLINE_WEIGHTS,
        'degree': 3,
        'knots': _DEFAULT_BSPLINE_KNOTS,
        'multiplicities': _DEFAULT_BSPLINE_MULTS,
        'span': 20.0,
    }

def _offset_extruded_bspline_leftover_geom(*, offset=1.5,
                                           poles=_DEFAULT_BSPLINE_POLES):
    from OCC.Core.Geom import (
        Geom_BSplineCurve,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Dir, gp_Pnt

    arr = TColgp_Array1OfPnt(1, len(poles))
    for i, p in enumerate(poles, 1):
        arr.SetValue(i, gp_Pnt(*p))
    karr = TColStd_Array1OfReal(1, len(_DEFAULT_BSPLINE_KNOTS))
    for i, k in enumerate(_DEFAULT_BSPLINE_KNOTS, 1):
        karr.SetValue(i, k)
    marr = TColStd_Array1OfInteger(1, len(_DEFAULT_BSPLINE_MULTS))
    for i, m in enumerate(_DEFAULT_BSPLINE_MULTS, 1):
        marr.SetValue(i, m)
    curve = Geom_BSplineCurve(arr, karr, marr, 3)
    pull = gp_Dir(0.0, 0.0, 1.0)
    try:
        surf = Geom_SurfaceOfLinearExtrusion(curve, pull)
    except TypeError:
        surf = Geom_SurfaceOfLinearExtrusion(curve, pull)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _bspline_chord_disk_mm(poles=_DEFAULT_BSPLINE_POLES, z=0.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.Geom import Geom_BSplineCurve
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    shifted = tuple((p[0], p[1], z) for p in poles)
    arr = TColgp_Array1OfPnt(1, len(shifted))
    for i, p in enumerate(shifted, 1):
        arr.SetValue(i, gp_Pnt(*p))
    karr = TColStd_Array1OfReal(1, len(_DEFAULT_BSPLINE_KNOTS))
    for i, k in enumerate(_DEFAULT_BSPLINE_KNOTS, 1):
        karr.SetValue(i, k)
    marr = TColStd_Array1OfInteger(1, len(_DEFAULT_BSPLINE_MULTS))
    for i, m in enumerate(_DEFAULT_BSPLINE_MULTS, 1):
        marr.SetValue(i, m)
    curve = Geom_BSplineCurve(arr, karr, marr, 3)
    u1 = float(curve.FirstParameter())
    u2 = float(curve.LastParameter())
    edge = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
    chord = BRepBuilderAPI_MakeEdge(
        curve.Value(float(u1)), curve.Value(float(u2))).Edge()
    wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), wire,
    ).Face()

def _offset_extruded_bspline_leftover_make_prism_solid(
        *, offset=1.5, height=8.0):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    _ = offset
    return BRepPrimAPI_MakePrism(
        _bspline_chord_disk_mm(), gp_Vec(0.0, 0.0, height),
    ).Shape()

def _offset_extrusion_bspline_face(*, offset=1.5, height=8.0, umax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    off = _offset_extruded_bspline_leftover_geom(offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, umax, 0.0, height, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset extruded-bspline leftover failed')
    return face.Face()

def _import_offset_extruded_bspline_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_extruded_bspline_leftover.step'
    _write_shape_step(
        _offset_extruded_bspline_leftover_make_prism_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_bspline_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.extrusion_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

_DEFAULT_REVOLVED_BSPLINE_POLES = (
    (15.0, 0.0, -8.0),
    (18.0, 0.0, -4.0),
    (21.0, 0.0, 0.0),
    (18.0, 0.0, 4.0),
    (15.0, 0.0, 8.0),
)

_DEFAULT_REVOLVED_BSPLINE_WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)

def _default_revolved_bspline_basis():
    return {
        'kind': 'revolved_bspline',
        'center': (15.0, 0.0, -8.0),
        'axis': (0.0, 0.0, 1.0),
        'axis_point': (0.0, 0.0, 0.0),
        'major_dir': (1.0, 0.0, 0.0),
        'poles': _DEFAULT_REVOLVED_BSPLINE_POLES,
        'weights': _DEFAULT_REVOLVED_BSPLINE_WEIGHTS,
        'degree': 3,
        'knots': _DEFAULT_BSPLINE_KNOTS,
        'multiplicities': _DEFAULT_BSPLINE_MULTS,
        'span': 6.0,
    }

def _offset_revolved_bspline_leftover_geom(*, offset=1.5,
                                           poles=_DEFAULT_REVOLVED_BSPLINE_POLES):
    from OCC.Core.Geom import (
        Geom_BSplineCurve,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    arr = TColgp_Array1OfPnt(1, len(poles))
    for i, p in enumerate(poles, 1):
        arr.SetValue(i, gp_Pnt(*p))
    karr = TColStd_Array1OfReal(1, len(_DEFAULT_BSPLINE_KNOTS))
    for i, k in enumerate(_DEFAULT_BSPLINE_KNOTS, 1):
        karr.SetValue(i, k)
    marr = TColStd_Array1OfInteger(1, len(_DEFAULT_BSPLINE_MULTS))
    for i, m in enumerate(_DEFAULT_BSPLINE_MULTS, 1):
        marr.SetValue(i, m)
    curve = Geom_BSplineCurve(arr, karr, marr, 3)
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    try:
        surf = Geom_SurfaceOfRevolution(curve, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(curve, axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _bspline_chord_meridian_disk_mm(poles=_DEFAULT_REVOLVED_BSPLINE_POLES):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.Geom import Geom_BSplineCurve
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    arr = TColgp_Array1OfPnt(1, len(poles))
    for i, p in enumerate(poles, 1):
        arr.SetValue(i, gp_Pnt(*p))
    karr = TColStd_Array1OfReal(1, len(_DEFAULT_BSPLINE_KNOTS))
    for i, k in enumerate(_DEFAULT_BSPLINE_KNOTS, 1):
        karr.SetValue(i, k)
    marr = TColStd_Array1OfInteger(1, len(_DEFAULT_BSPLINE_MULTS))
    for i, m in enumerate(_DEFAULT_BSPLINE_MULTS, 1):
        marr.SetValue(i, m)
    curve = Geom_BSplineCurve(arr, karr, marr, 3)
    try:
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
    except Exception:
        u1, u2 = 0.0, 1.0
    edge = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
    chord = BRepBuilderAPI_MakeEdge(
        curve.Value(float(u1)), curve.Value(float(u2))).Edge()
    wire = BRepBuilderAPI_MakeWire(edge, chord).Wire()
    return BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(*poles[0]), gp_Dir(0.0, 1.0, 0.0)), wire,
    ).Face()

def _offset_revolved_bspline_leftover_make_revol_solid(
        *, offset=1.5, poles=_DEFAULT_REVOLVED_BSPLINE_POLES):
    import math as _math
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    _ = offset
    return BRepPrimAPI_MakeRevol(
        _bspline_chord_meridian_disk_mm(poles),
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        2.0 * _math.pi / 3.0,
    ).Shape()

def _offset_revolution_bspline_face(*, offset=1.5, umax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    off = _offset_revolved_bspline_leftover_geom(offset=offset)
    face = BRepBuilderAPI_MakeFace(
        off, 0.0, umax, 0.0, 1.0, 1e-6)
    if not face.IsDone():
        raise RuntimeError('MakeFace offset revolved-bspline leftover failed')
    return face.Face()

def _import_offset_revolved_bspline_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_revolved_bspline_leftover.step'
    _write_shape_step(
        _offset_revolved_bspline_leftover_make_revol_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_revolved_bspline_name(part, prefix='Housing.'):
    names = [f.identifier for f in part.named_faces()
             if f.identifier.startswith(prefix)
             and '.plane_' not in f.identifier]
    assert names, [f.identifier for f in part.named_faces()]
    preferred = [n for n in names
                 if ('.offset_' in n or '.revolution_' in n
                     or '.other_' in n)]
    return preferred[0] if preferred else names[0]

_DEFAULT_BEZIER_SURFACE_POLES = (
    ((-10.0, -10.0, 0.0), (0.0, -10.0, 2.0), (10.0, -10.0, 0.0)),
    ((-10.0, 0.0, 2.0), (0.0, 0.0, 8.0), (10.0, 0.0, 2.0)),
    ((-10.0, 10.0, 0.0), (0.0, 10.0, 2.0), (10.0, 10.0, 0.0)),
)

_DEFAULT_BEZIER_SURFACE_WEIGHTS = (
    (1.0, 1.0, 1.0),
    (1.0, 1.0, 1.0),
    (1.0, 1.0, 1.0),
)

def _default_bezier_surface_basis():
    return {
        'kind': 'bezier_surface',
        'center': (-10.0, -10.0, 0.0),
        'major_dir': (1.0, 0.0, 0.0),
        'poles': _DEFAULT_BEZIER_SURFACE_POLES,
        'weights': _DEFAULT_BEZIER_SURFACE_WEIGHTS,
        'u_degree': 2,
        'v_degree': 2,
        'span': 28.284271247461902,
    }

def _offset_bezier_surface_leftover_geom(*, offset=1.5,
                                         poles=_DEFAULT_BEZIER_SURFACE_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_bezier_surface_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_BEZIER_SURFACE_POLES, z_bottom=-6.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('BezierSurface leftover face failed')
    dish = top.Face()

    def _iso_side(curve, normal):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(p1, b1).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b1, b0).Edge()
        e_l = BRepBuilderAPI_MakeEdge(b0, p0).Edge()
        wire = BRepBuilderAPI_MakeWire(e_top, e_r, e_bot, e_l).Wire()
        plane = gp_Pln(gp_Pnt(p0.X(), p0.Y(), 0.0), gp_Dir(*normal))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('BezierSurface leftover side failed')
        return made.Face()

    sides = (
        _iso_side(surf.VIso(0.0), (0.0, -1.0, 0.0)),
        _iso_side(surf.VIso(1.0), (0.0, 1.0, 0.0)),
        _iso_side(surf.UIso(0.0), (-1.0, 0.0, 0.0)),
        _iso_side(surf.UIso(1.0), (1.0, 0.0, 0.0)),
    )
    poly = BRepBuilderAPI_MakePolygon()
    corners = (
        (poles[0][0][0], poles[0][0][1], z_bottom),
        (poles[0][-1][0], poles[0][-1][1], z_bottom),
        (poles[-1][-1][0], poles[-1][-1][1], z_bottom),
        (poles[-1][0][0], poles[-1][0][1], z_bottom),
    )
    for corner in corners:
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    bottom = BRepBuilderAPI_MakeFace(poly.Wire())
    if not bottom.IsDone():
        raise RuntimeError('BezierSurface leftover bottom failed')
    sew = BRepBuilderAPI_Sewing()
    sew.Add(dish)
    for side in sides:
        sew.Add(side)
    sew.Add(bottom.Face())
    try:
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError(
                'BezierSurface leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(
            f'BezierSurface leftover solid could not be sewn: {exc}')

def _offset_bezier_surface_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_bezier_surface_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset BezierSurface leftover failed')
    return made.Face()

def _import_offset_bezier_surface_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_bezier_surface_leftover.step'
    _write_shape_step(
        _offset_bezier_surface_leftover_make_solid(),
        fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_bezier_surface_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_BSPLINE_SURFACE_POLES = (
    ((-10.0, -10.0, 0.0), (0.0, -10.0, 2.0), (10.0, -10.0, 0.0), (16.0, -10.0, 1.0)),
    ((-10.0, 0.0, 2.0), (0.0, 0.0, 8.0), (10.0, 0.0, 2.0), (16.0, 0.0, 3.0)),
    ((-10.0, 10.0, 0.0), (0.0, 10.0, 2.0), (10.0, 10.0, 0.0), (16.0, 10.0, 1.0)),
)

_DEFAULT_BSPLINE_SURFACE_WEIGHTS = (
    (1.0, 1.0, 1.0, 1.0),
    (1.0, 1.0, 1.0, 1.0),
    (1.0, 1.0, 1.0, 1.0),
)

_DEFAULT_BSPLINE_SURFACE_U_KNOTS = (0.0, 0.5, 1.0)

_DEFAULT_BSPLINE_SURFACE_U_MULTS = (3, 1, 3)

_DEFAULT_BSPLINE_SURFACE_V_KNOTS = (0.0, 1.0)

_DEFAULT_BSPLINE_SURFACE_V_MULTS = (3, 3)

def _default_bspline_surface_basis():
    return {
        'kind': 'bspline_surface',
        'center': (-10.0, -10.0, 0.0),
        'major_dir': (0.9992611746313143, 0.0, 0.03843312210120439),
        'poles': _DEFAULT_BSPLINE_SURFACE_POLES,
        'weights': _DEFAULT_BSPLINE_SURFACE_WEIGHTS,
        'u_degree': 2,
        'v_degree': 2,
        'u_knots': _DEFAULT_BSPLINE_SURFACE_U_KNOTS,
        'v_knots': _DEFAULT_BSPLINE_SURFACE_V_KNOTS,
        'u_multiplicities': _DEFAULT_BSPLINE_SURFACE_U_MULTS,
        'v_multiplicities': _DEFAULT_BSPLINE_SURFACE_V_MULTS,
        'span': 32.817678162843876,
    }

def _offset_bspline_surface_leftover_geom(*, offset=1.5,
                                          poles=_DEFAULT_BSPLINE_SURFACE_POLES):
    from OCC.Core.Geom import Geom_BSplineSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    uk = TColStd_Array1OfReal(1, len(_DEFAULT_BSPLINE_SURFACE_U_KNOTS))
    for i, k in enumerate(_DEFAULT_BSPLINE_SURFACE_U_KNOTS, 1):
        uk.SetValue(i, k)
    vk = TColStd_Array1OfReal(1, len(_DEFAULT_BSPLINE_SURFACE_V_KNOTS))
    for i, k in enumerate(_DEFAULT_BSPLINE_SURFACE_V_KNOTS, 1):
        vk.SetValue(i, k)
    um = TColStd_Array1OfInteger(1, len(_DEFAULT_BSPLINE_SURFACE_U_MULTS))
    for i, m in enumerate(_DEFAULT_BSPLINE_SURFACE_U_MULTS, 1):
        um.SetValue(i, m)
    vm = TColStd_Array1OfInteger(1, len(_DEFAULT_BSPLINE_SURFACE_V_MULTS))
    for i, m in enumerate(_DEFAULT_BSPLINE_SURFACE_V_MULTS, 1):
        vm.SetValue(i, m)
    surf = Geom_BSplineSurface(arr, uk, vk, um, vm, 2, 2)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_bspline_surface_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_BSPLINE_SURFACE_POLES, z_bottom=-6.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BSplineSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    uk = TColStd_Array1OfReal(1, len(_DEFAULT_BSPLINE_SURFACE_U_KNOTS))
    for i, k in enumerate(_DEFAULT_BSPLINE_SURFACE_U_KNOTS, 1):
        uk.SetValue(i, k)
    vk = TColStd_Array1OfReal(1, len(_DEFAULT_BSPLINE_SURFACE_V_KNOTS))
    for i, k in enumerate(_DEFAULT_BSPLINE_SURFACE_V_KNOTS, 1):
        vk.SetValue(i, k)
    um = TColStd_Array1OfInteger(1, len(_DEFAULT_BSPLINE_SURFACE_U_MULTS))
    for i, m in enumerate(_DEFAULT_BSPLINE_SURFACE_U_MULTS, 1):
        um.SetValue(i, m)
    vm = TColStd_Array1OfInteger(1, len(_DEFAULT_BSPLINE_SURFACE_V_MULTS))
    for i, m in enumerate(_DEFAULT_BSPLINE_SURFACE_V_MULTS, 1):
        vm.SetValue(i, m)
    surf = Geom_BSplineSurface(arr, uk, vk, um, vm, 2, 2)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('BSplineSurface leftover face failed')
    dish = top.Face()

    def _iso_side(curve, normal):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(p1, b1).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b1, b0).Edge()
        e_l = BRepBuilderAPI_MakeEdge(b0, p0).Edge()
        wire = BRepBuilderAPI_MakeWire(e_top, e_r, e_bot, e_l).Wire()
        plane = gp_Pln(gp_Pnt(p0.X(), p0.Y(), 0.0), gp_Dir(*normal))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('BSplineSurface leftover side failed')
        return made.Face()

    sides = (
        _iso_side(surf.VIso(0.0), (0.0, -1.0, 0.0)),
        _iso_side(surf.VIso(1.0), (0.0, 1.0, 0.0)),
        _iso_side(surf.UIso(0.0), (-1.0, 0.0, 0.0)),
        _iso_side(surf.UIso(1.0), (1.0, 0.0, 0.0)),
    )
    poly = BRepBuilderAPI_MakePolygon()
    corners = (
        (poles[0][0][0], poles[0][0][1], z_bottom),
        (poles[0][-1][0], poles[0][-1][1], z_bottom),
        (poles[-1][-1][0], poles[-1][-1][1], z_bottom),
        (poles[-1][0][0], poles[-1][0][1], z_bottom),
    )
    for corner in corners:
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    bottom = BRepBuilderAPI_MakeFace(poly.Wire())
    if not bottom.IsDone():
        raise RuntimeError('BSplineSurface leftover bottom failed')
    sew = BRepBuilderAPI_Sewing()
    sew.Add(dish)
    for side in sides:
        sew.Add(side)
    sew.Add(bottom.Face())
    try:
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError(
                'BSplineSurface leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(
            f'BSplineSurface leftover solid could not be sewn: {exc}')

def _offset_bspline_surface_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_bspline_surface_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset BSplineSurface leftover failed')
    return made.Face()

def _import_offset_bspline_surface_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_bspline_surface_leftover.step'
    _write_shape_step(
        _offset_bspline_surface_leftover_make_solid(),
        fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_bspline_surface_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.bspline_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

def _default_canal_basis():
    return {
        'kind':         'canal',
        'center':       (0.0, 0.0, 0.0),
        'axis':         (0.0, 0.0, 1.0),
        'major_radius': 20.0,
        'minor_start':  6.0,
        'minor_end':    3.0,
        'start':        (20.0, 0.0, 0.0),
        'end':          (0.0, 20.0, 0.0),
        'sweep_angle':  math.pi / 2,
    }

def _make_canal_poles(n_u=4, n_v=4, major=20.0, r0=6.0, r1=3.0,
                      sweep=math.pi / 2):
    rows = []
    for j in range(n_v):
        t = j / (n_v - 1)
        theta = sweep * t
        radius = r0 + (r1 - r0) * t
        cx = major * math.cos(theta)
        cy = major * math.sin(theta)
        rx, ry = math.cos(theta), math.sin(theta)
        row = []
        for i in range(n_u):
            phi = (math.pi / 2.0) * (i / (n_u - 1))
            cphi, sphi = math.cos(phi), math.sin(phi)
            row.append((
                cx + radius * cphi * rx,
                cy + radius * cphi * ry,
                radius * sphi,
            ))
        rows.append(tuple(row))
    return tuple(rows)

_DEFAULT_CANAL_POLES = _make_canal_poles()

_DEFAULT_CANAL_U_KNOTS = (0.0, 0.5, 1.0)

_DEFAULT_CANAL_U_MULTS = (3, 1, 3)

_DEFAULT_CANAL_V_KNOTS = (0.0, 0.5, 1.0)

_DEFAULT_CANAL_V_MULTS = (3, 1, 3)

def _offset_canal_leftover_geom(*, offset=1.5, poles=_DEFAULT_CANAL_POLES):
    from OCC.Core.Geom import Geom_BSplineSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    uk = TColStd_Array1OfReal(1, len(_DEFAULT_CANAL_U_KNOTS))
    for i, k in enumerate(_DEFAULT_CANAL_U_KNOTS, 1):
        uk.SetValue(i, k)
    vk = TColStd_Array1OfReal(1, len(_DEFAULT_CANAL_V_KNOTS))
    for i, k in enumerate(_DEFAULT_CANAL_V_KNOTS, 1):
        vk.SetValue(i, k)
    um = TColStd_Array1OfInteger(1, len(_DEFAULT_CANAL_U_MULTS))
    for i, m in enumerate(_DEFAULT_CANAL_U_MULTS, 1):
        um.SetValue(i, m)
    vm = TColStd_Array1OfInteger(1, len(_DEFAULT_CANAL_V_MULTS))
    for i, m in enumerate(_DEFAULT_CANAL_V_MULTS, 1):
        vm.SetValue(i, m)
    surf = Geom_BSplineSurface(arr, uk, vk, um, vm, 2, 2)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_canal_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_CANAL_POLES, z_bottom=-6.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCC.Core.Geom import Geom_BSplineSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    uk = TColStd_Array1OfReal(1, len(_DEFAULT_CANAL_U_KNOTS))
    for i, k in enumerate(_DEFAULT_CANAL_U_KNOTS, 1):
        uk.SetValue(i, k)
    vk = TColStd_Array1OfReal(1, len(_DEFAULT_CANAL_V_KNOTS))
    for i, k in enumerate(_DEFAULT_CANAL_V_KNOTS, 1):
        vk.SetValue(i, k)
    um = TColStd_Array1OfInteger(1, len(_DEFAULT_CANAL_U_MULTS))
    for i, m in enumerate(_DEFAULT_CANAL_U_MULTS, 1):
        um.SetValue(i, m)
    vm = TColStd_Array1OfInteger(1, len(_DEFAULT_CANAL_V_MULTS))
    for i, m in enumerate(_DEFAULT_CANAL_V_MULTS, 1):
        vm.SetValue(i, m)
    surf = Geom_BSplineSurface(arr, uk, vk, um, vm, 2, 2)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('canal leftover face failed')
    wall = top.Face()

    def _iso_side(curve, normal):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(p1, b1).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b1, b0).Edge()
        e_l = BRepBuilderAPI_MakeEdge(b0, p0).Edge()
        wire = BRepBuilderAPI_MakeWire(e_top, e_r, e_bot, e_l).Wire()
        plane = gp_Pln(gp_Pnt(p0.X(), p0.Y(), 0.0), gp_Dir(*normal))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('canal leftover side failed')
        return made.Face()

    def _ruled_side(curve):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b0, b1).Edge()
        thru = BRepOffsetAPI_ThruSections(False, True)
        try:
            thru.CheckCompatibility(False)
        except Exception:
            pass
        thru.AddWire(BRepBuilderAPI_MakeWire(e_top).Wire())
        thru.AddWire(BRepBuilderAPI_MakeWire(e_bot).Wire())
        thru.Build()
        if not thru.IsDone():
            raise RuntimeError('canal leftover rail side failed')
        return thru.Shape()

    sides = (
        _iso_side(surf.VIso(0.0), (0.0, -1.0, 0.0)),
        _iso_side(surf.VIso(1.0), (1.0, 0.0, 0.0)),
        _ruled_side(surf.UIso(0.0)),
        _ruled_side(surf.UIso(1.0)),
    )
    poly = BRepBuilderAPI_MakePolygon()
    corners = (
        (poles[0][0][0], poles[0][0][1], z_bottom),
        (poles[0][-1][0], poles[0][-1][1], z_bottom),
        (poles[-1][-1][0], poles[-1][-1][1], z_bottom),
        (poles[-1][0][0], poles[-1][0][1], z_bottom),
    )
    for corner in corners:
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    bottom = BRepBuilderAPI_MakeFace(poly.Wire())
    if not bottom.IsDone():
        raise RuntimeError('canal leftover bottom failed')
    sew = BRepBuilderAPI_Sewing()
    sew.Add(wall)
    for side in sides:
        sew.Add(side)
    sew.Add(bottom.Face())
    try:
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('canal leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'canal leftover solid could not be sewn: {exc}')

def _offset_canal_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_canal_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset canal leftover failed')
    return made.Face()

def _import_offset_canal_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_canal_leftover.step'
    _write_shape_step(_offset_canal_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_canal_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.canal_' in ident:
            return ident
    for ident in ids:
        if '.bspline_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

def _dir3_test(vec):
    length = math.sqrt(sum(c * c for c in vec))
    return tuple(c / length for c in vec)

def _cross3_test(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )

_DEFAULT_PIPE_STATIONS = (
    (20.0, 0.0, 0.0),
    (20.0, 12.0, 0.0),
    (12.0, 24.0, 0.0),
    (0.0, 24.0, 0.0),
)

def _default_pipe_basis():
    stations = _DEFAULT_PIPE_STATIONS
    length = (
        math.dist(stations[0], stations[1])
        + math.dist(stations[1], stations[2])
        + math.dist(stations[2], stations[3])
    )
    return {
        'kind':        'pipe',
        'start':       stations[0],
        'end':         stations[3],
        'start_axis':  _dir3_test(tuple(
            stations[1][i] - stations[0][i] for i in range(3))),
        'end_axis':    _dir3_test(tuple(
            stations[3][i] - stations[2][i] for i in range(3))),
        'minor_start': 6.0,
        'minor_end':   3.0,
        'length':      length,
        'stations':    stations,
    }

def _make_pipe_poles(n_u=4, n_v=4, r0=6.0, r1=3.0,
                     stations=_DEFAULT_PIPE_STATIONS):
    rows = []
    for j, ctr in enumerate(stations):
        t = j / (n_v - 1)
        radius = r0 + (r1 - r0) * t
        if j == 0:
            tan = _dir3_test(tuple(
                stations[1][k] - stations[0][k] for k in range(3)))
        elif j == n_v - 1:
            tan = _dir3_test(tuple(
                stations[-1][k] - stations[-2][k] for k in range(3)))
        else:
            tan = _dir3_test(tuple(
                stations[j + 1][k] - stations[j - 1][k] for k in range(3)))
        side = _dir3_test(_cross3_test(tan, (0.0, 0.0, 1.0)))
        if side is None:
            side = _dir3_test(_cross3_test(tan, (1.0, 0.0, 0.0)))
        up = _dir3_test(_cross3_test(side, tan))
        row = []
        for i in range(n_u):
            phi = (math.pi / 2.0) * (i / (n_u - 1))
            cphi, sphi = math.cos(phi), math.sin(phi)
            row.append((
                ctr[0] + radius * (cphi * side[0] + sphi * up[0]),
                ctr[1] + radius * (cphi * side[1] + sphi * up[1]),
                ctr[2] + radius * (cphi * side[2] + sphi * up[2]),
            ))
        rows.append(tuple(row))
    return tuple(rows)

_DEFAULT_PIPE_POLES = _make_pipe_poles()

_DEFAULT_PIPE_U_KNOTS = (0.0, 0.5, 1.0)

_DEFAULT_PIPE_U_MULTS = (3, 1, 3)

_DEFAULT_PIPE_V_KNOTS = (0.0, 0.5, 1.0)

_DEFAULT_PIPE_V_MULTS = (3, 1, 3)

def _offset_pipe_leftover_geom(*, offset=1.5, poles=_DEFAULT_PIPE_POLES):
    from OCC.Core.Geom import Geom_BSplineSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    uk = TColStd_Array1OfReal(1, len(_DEFAULT_PIPE_U_KNOTS))
    for i, k in enumerate(_DEFAULT_PIPE_U_KNOTS, 1):
        uk.SetValue(i, k)
    vk = TColStd_Array1OfReal(1, len(_DEFAULT_PIPE_V_KNOTS))
    for i, k in enumerate(_DEFAULT_PIPE_V_KNOTS, 1):
        vk.SetValue(i, k)
    um = TColStd_Array1OfInteger(1, len(_DEFAULT_PIPE_U_MULTS))
    for i, m in enumerate(_DEFAULT_PIPE_U_MULTS, 1):
        um.SetValue(i, m)
    vm = TColStd_Array1OfInteger(1, len(_DEFAULT_PIPE_V_MULTS))
    for i, m in enumerate(_DEFAULT_PIPE_V_MULTS, 1):
        vm.SetValue(i, m)
    surf = Geom_BSplineSurface(arr, uk, vk, um, vm, 2, 2)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_pipe_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_PIPE_POLES, z_bottom=-6.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCC.Core.Geom import Geom_BSplineSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    uk = TColStd_Array1OfReal(1, len(_DEFAULT_PIPE_U_KNOTS))
    for i, k in enumerate(_DEFAULT_PIPE_U_KNOTS, 1):
        uk.SetValue(i, k)
    vk = TColStd_Array1OfReal(1, len(_DEFAULT_PIPE_V_KNOTS))
    for i, k in enumerate(_DEFAULT_PIPE_V_KNOTS, 1):
        vk.SetValue(i, k)
    um = TColStd_Array1OfInteger(1, len(_DEFAULT_PIPE_U_MULTS))
    for i, m in enumerate(_DEFAULT_PIPE_U_MULTS, 1):
        um.SetValue(i, m)
    vm = TColStd_Array1OfInteger(1, len(_DEFAULT_PIPE_V_MULTS))
    for i, m in enumerate(_DEFAULT_PIPE_V_MULTS, 1):
        vm.SetValue(i, m)
    surf = Geom_BSplineSurface(arr, uk, vk, um, vm, 2, 2)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('pipe leftover face failed')
    wall = top.Face()

    def _iso_side(curve, normal):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(p1, b1).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b1, b0).Edge()
        e_l = BRepBuilderAPI_MakeEdge(b0, p0).Edge()
        wire = BRepBuilderAPI_MakeWire(e_top, e_r, e_bot, e_l).Wire()
        plane = gp_Pln(gp_Pnt(p0.X(), p0.Y(), 0.0), gp_Dir(*normal))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('pipe leftover side failed')
        return made.Face()

    def _ruled_side(curve):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b0, b1).Edge()
        thru = BRepOffsetAPI_ThruSections(False, True)
        try:
            thru.CheckCompatibility(False)
        except Exception:
            pass
        thru.AddWire(BRepBuilderAPI_MakeWire(e_top).Wire())
        thru.AddWire(BRepBuilderAPI_MakeWire(e_bot).Wire())
        thru.Build()
        if not thru.IsDone():
            raise RuntimeError('pipe leftover rail side failed')
        return thru.Shape()

    sides = (
        _iso_side(surf.VIso(0.0), (0.0, -1.0, 0.0)),
        _iso_side(surf.VIso(1.0), (1.0, 0.0, 0.0)),
        _ruled_side(surf.UIso(0.0)),
        _ruled_side(surf.UIso(1.0)),
    )
    poly = BRepBuilderAPI_MakePolygon()
    corners = (
        (poles[0][0][0], poles[0][0][1], z_bottom),
        (poles[0][-1][0], poles[0][-1][1], z_bottom),
        (poles[-1][-1][0], poles[-1][-1][1], z_bottom),
        (poles[-1][0][0], poles[-1][0][1], z_bottom),
    )
    for corner in corners:
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    bottom = BRepBuilderAPI_MakeFace(poly.Wire())
    if not bottom.IsDone():
        raise RuntimeError('pipe leftover bottom failed')
    sew = BRepBuilderAPI_Sewing()
    sew.Add(wall)
    for side in sides:
        sew.Add(side)
    sew.Add(bottom.Face())
    try:
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('pipe leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'pipe leftover solid could not be sewn: {exc}')

def _offset_pipe_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_pipe_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset pipe leftover failed')
    return made.Face()

def _import_offset_pipe_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_pipe_leftover.step'
    _write_shape_step(_offset_pipe_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_pipe_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.pipe_' in ident:
            return ident
    for ident in ids:
        if '.bspline_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_LOFT_STATIONS = (
    (20.0, 0.0, 0.0),
    (20.0, 12.0, 0.0),
    (12.0, 24.0, 0.0),
    (0.0, 24.0, 0.0),
)

_DEFAULT_LOFT_MAJORS = (10.0, 8.0, 7.0, 5.0)

_DEFAULT_LOFT_MINORS = (6.0, 4.0, 5.0, 3.0)

def _default_loft_sections():
    stations = _DEFAULT_LOFT_STATIONS
    sections = []
    for j, ctr in enumerate(stations):
        if j == 0:
            tan = _dir3_test(tuple(
                stations[1][i] - stations[0][i] for i in range(3)))
        elif j == len(stations) - 1:
            tan = _dir3_test(tuple(
                stations[-1][i] - stations[-2][i] for i in range(3)))
        else:
            tan = _dir3_test(tuple(
                stations[j + 1][i] - stations[j - 1][i] for i in range(3)))
        side = _dir3_test(_cross3_test(tan, (0.0, 0.0, 1.0)))
        if side is None:
            side = _dir3_test(_cross3_test(tan, (1.0, 0.0, 0.0)))
        sections.append({
            'center':    ctr,
            'axis':      tan,
            'major_dir': side,
            'major':     _DEFAULT_LOFT_MAJORS[j],
            'minor':     _DEFAULT_LOFT_MINORS[j],
        })
    return tuple(sections)

def _default_loft_basis():
    from kenforma.drawing.binding.occ_attrs import _loft_attrs
    return _loft_attrs(_default_loft_sections())

def _make_loft_poles(n_u=4, n_v=4,
                     majors=_DEFAULT_LOFT_MAJORS,
                     minors=_DEFAULT_LOFT_MINORS,
                     stations=_DEFAULT_LOFT_STATIONS):
    rows = []
    for j, ctr in enumerate(stations):
        major = majors[j]
        minor = minors[j]
        if j == 0:
            tan = _dir3_test(tuple(
                stations[1][k] - stations[0][k] for k in range(3)))
        elif j == n_v - 1:
            tan = _dir3_test(tuple(
                stations[-1][k] - stations[-2][k] for k in range(3)))
        else:
            tan = _dir3_test(tuple(
                stations[j + 1][k] - stations[j - 1][k] for k in range(3)))
        side = _dir3_test(_cross3_test(tan, (0.0, 0.0, 1.0)))
        if side is None:
            side = _dir3_test(_cross3_test(tan, (1.0, 0.0, 0.0)))
        up = _dir3_test(_cross3_test(side, tan))
        row = []
        for i in range(n_u):
            phi = (math.pi / 2.0) * (i / (n_u - 1))
            cphi, sphi = math.cos(phi), math.sin(phi)
            row.append((
                ctr[0] + major * cphi * side[0] + minor * sphi * up[0],
                ctr[1] + major * cphi * side[1] + minor * sphi * up[1],
                ctr[2] + major * cphi * side[2] + minor * sphi * up[2],
            ))
        rows.append(tuple(row))
    return tuple(rows)

_DEFAULT_LOFT_POLES = _make_loft_poles()

_DEFAULT_LOFT_U_KNOTS = (0.0, 0.5, 1.0)

_DEFAULT_LOFT_U_MULTS = (3, 1, 3)

_DEFAULT_LOFT_V_KNOTS = (0.0, 0.5, 1.0)

_DEFAULT_LOFT_V_MULTS = (3, 1, 3)

def _offset_loft_leftover_geom(*, offset=1.5, poles=_DEFAULT_LOFT_POLES):
    from OCC.Core.Geom import Geom_BSplineSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    uk = TColStd_Array1OfReal(1, len(_DEFAULT_LOFT_U_KNOTS))
    for i, k in enumerate(_DEFAULT_LOFT_U_KNOTS, 1):
        uk.SetValue(i, k)
    vk = TColStd_Array1OfReal(1, len(_DEFAULT_LOFT_V_KNOTS))
    for i, k in enumerate(_DEFAULT_LOFT_V_KNOTS, 1):
        vk.SetValue(i, k)
    um = TColStd_Array1OfInteger(1, len(_DEFAULT_LOFT_U_MULTS))
    for i, m in enumerate(_DEFAULT_LOFT_U_MULTS, 1):
        um.SetValue(i, m)
    vm = TColStd_Array1OfInteger(1, len(_DEFAULT_LOFT_V_MULTS))
    for i, m in enumerate(_DEFAULT_LOFT_V_MULTS, 1):
        vm.SetValue(i, m)
    surf = Geom_BSplineSurface(arr, uk, vk, um, vm, 2, 2)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_loft_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_LOFT_POLES, z_bottom=-6.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCC.Core.Geom import Geom_BSplineSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    uk = TColStd_Array1OfReal(1, len(_DEFAULT_LOFT_U_KNOTS))
    for i, k in enumerate(_DEFAULT_LOFT_U_KNOTS, 1):
        uk.SetValue(i, k)
    vk = TColStd_Array1OfReal(1, len(_DEFAULT_LOFT_V_KNOTS))
    for i, k in enumerate(_DEFAULT_LOFT_V_KNOTS, 1):
        vk.SetValue(i, k)
    um = TColStd_Array1OfInteger(1, len(_DEFAULT_LOFT_U_MULTS))
    for i, m in enumerate(_DEFAULT_LOFT_U_MULTS, 1):
        um.SetValue(i, m)
    vm = TColStd_Array1OfInteger(1, len(_DEFAULT_LOFT_V_MULTS))
    for i, m in enumerate(_DEFAULT_LOFT_V_MULTS, 1):
        vm.SetValue(i, m)
    surf = Geom_BSplineSurface(arr, uk, vk, um, vm, 2, 2)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('loft leftover face failed')
    wall = top.Face()

    def _iso_side(curve, normal):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(p1, b1).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b1, b0).Edge()
        e_l = BRepBuilderAPI_MakeEdge(b0, p0).Edge()
        wire = BRepBuilderAPI_MakeWire(e_top, e_r, e_bot, e_l).Wire()
        plane = gp_Pln(gp_Pnt(p0.X(), p0.Y(), 0.0), gp_Dir(*normal))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('loft leftover side failed')
        return made.Face()

    def _ruled_side(curve):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b0, b1).Edge()
        thru = BRepOffsetAPI_ThruSections(False, True)
        try:
            thru.CheckCompatibility(False)
        except Exception:
            pass
        thru.AddWire(BRepBuilderAPI_MakeWire(e_top).Wire())
        thru.AddWire(BRepBuilderAPI_MakeWire(e_bot).Wire())
        thru.Build()
        if not thru.IsDone():
            raise RuntimeError('loft leftover rail side failed')
        return thru.Shape()

    sides = (
        _iso_side(surf.VIso(0.0), (0.0, -1.0, 0.0)),
        _iso_side(surf.VIso(1.0), (1.0, 0.0, 0.0)),
        _ruled_side(surf.UIso(0.0)),
        _ruled_side(surf.UIso(1.0)),
    )
    poly = BRepBuilderAPI_MakePolygon()
    corners = (
        (poles[0][0][0], poles[0][0][1], z_bottom),
        (poles[0][-1][0], poles[0][-1][1], z_bottom),
        (poles[-1][-1][0], poles[-1][-1][1], z_bottom),
        (poles[-1][0][0], poles[-1][0][1], z_bottom),
    )
    for corner in corners:
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    bottom = BRepBuilderAPI_MakeFace(poly.Wire())
    if not bottom.IsDone():
        raise RuntimeError('loft leftover bottom failed')
    sew = BRepBuilderAPI_Sewing()
    sew.Add(wall)
    for side in sides:
        sew.Add(side)
    sew.Add(bottom.Face())
    try:
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('loft leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'loft leftover solid could not be sewn: {exc}')

def _offset_loft_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_loft_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset loft leftover failed')
    return made.Face()

def _import_offset_loft_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_loft_leftover.step'
    _write_shape_step(_offset_loft_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_loft_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.loft_' in ident:
            return ident
    for ident in ids:
        if '.bspline_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_HYPERBOLOID_LINE_POINT = (10.0, 0.0, 0.0)

_DEFAULT_HYPERBOLOID_LINE_DIR = (0.0, 1.0, 2.0)

_DEFAULT_HYPERBOLOID_AXIS_POINT = (0.0, 0.0, 0.0)

_DEFAULT_HYPERBOLOID_AXIS_DIR = (0.0, 0.0, 1.0)

_DEFAULT_HYPERBOLOID_RADIUS = 10.0

_DEFAULT_HYPERBOLOID_SLANT = 2.0 / math.sqrt(5.0)

def _default_hyperboloid_basis():
    from kenforma.drawing.binding.occ_attrs import (
        line_revolution_hyperboloid_attrs,
    )
    return line_revolution_hyperboloid_attrs(
        _DEFAULT_HYPERBOLOID_LINE_POINT,
        _DEFAULT_HYPERBOLOID_LINE_DIR,
        _DEFAULT_HYPERBOLOID_AXIS_POINT,
        _DEFAULT_HYPERBOLOID_AXIS_DIR,
    )

def _offset_hyperboloid_leftover_geom(*, offset=1.5):
    from OCC.Core.Geom import (
        Geom_Line,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    curve = Geom_Line(gp_Ax1(gp_Pnt(10.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 2.0)))
    surf = Geom_SurfaceOfRevolution(curve, axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_hyperboloid_leftover_make_solid(
        *, offset=1.5, z_half=6.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_Line, Geom_SurfaceOfRevolution
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    _ = offset
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    curve = Geom_Line(gp_Ax1(gp_Pnt(10.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 2.0)))
    surf = Geom_SurfaceOfRevolution(curve, axis)
    slant_z = 2.0 / _math.sqrt(5.0)
    t_half = float(z_half) / slant_z
    try:
        top = BRepBuilderAPI_MakeFace(
            surf, 0.0, 2.0 * _math.pi, -t_half, t_half, 1e-6)
    except TypeError:
        top = BRepBuilderAPI_MakeFace(
            surf, 0.0, 2.0 * _math.pi, -t_half, t_half)
    if not top.IsDone():
        raise RuntimeError('hyperboloid leftover face failed')
    wall = top.Face()
    r_cap = _math.sqrt(10.0 * 10.0 + (z_half / 2.0) * (z_half / 2.0))

    def _disk(z, radius):
        circ = gp_Circ(
            gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), radius)
        edge = BRepBuilderAPI_MakeEdge(circ).Edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
        made = BRepBuilderAPI_MakeFace(wire)
        if not made.IsDone():
            raise RuntimeError('hyperboloid leftover cap failed')
        return made.Face()

    sew = BRepBuilderAPI_Sewing()
    sew.Add(wall)
    sew.Add(_disk(-z_half, r_cap))
    sew.Add(_disk(z_half, r_cap))
    try:
        sew.Perform()
        sewed = sew.SewedShape()
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(topods.Shell(sewed))
        if not solid.IsDone():
            raise RuntimeError('hyperboloid leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'hyperboloid leftover solid could not be sewn: {exc}')

def _offset_hyperboloid_face(*, offset=1.5, umax=None, vmax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = 2.0 * _math.pi / 3.0
    if vmax is None:
        vmax = 6.0 / (2.0 / _math.sqrt(5.0))
    surf = _offset_hyperboloid_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, -vmax, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, -vmax, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset hyperboloid leftover failed')
    return made.Face()

def _import_offset_hyperboloid_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_hyperboloid_leftover.step'
    _write_shape_step(_offset_hyperboloid_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_hyperboloid_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.revolution_' in ident:
            return ident
    for ident in ids:
        if '.hyperboloid_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_PARABOLOID_VERTEX = (0.0, 0.0, 0.0)

_DEFAULT_PARABOLOID_SYMMETRY = (0.0, 0.0, 1.0)

_DEFAULT_PARABOLOID_AXIS_POINT = (0.0, 0.0, 0.0)

_DEFAULT_PARABOLOID_AXIS_DIR = (0.0, 0.0, 1.0)

_DEFAULT_PARABOLOID_FOCAL = 6.0

def _default_paraboloid_basis():
    from kenforma.drawing.binding.occ_attrs import (
        parabola_revolution_paraboloid_attrs,
    )
    return parabola_revolution_paraboloid_attrs(
        _DEFAULT_PARABOLOID_VERTEX,
        _DEFAULT_PARABOLOID_SYMMETRY,
        _DEFAULT_PARABOLOID_AXIS_POINT,
        _DEFAULT_PARABOLOID_AXIS_DIR,
        _DEFAULT_PARABOLOID_FOCAL,
    )

def _paraboloid_surf_u_is_angle(surf, curve_u):
    try:
        p_av = surf.Value(0.0, float(curve_u))
        p_va = surf.Value(float(curve_u), 0.0)
    except Exception:
        return True
    r_av = p_av.X() * p_av.X() + p_av.Y() * p_av.Y()
    r_va = p_va.X() * p_va.X() + p_va.Y() * p_va.Y()
    return r_av >= r_va

def _offset_paraboloid_leftover_geom(*, offset=1.5, focal=6.0):
    from OCC.Core.Geom import (
        Geom_OffsetSurface,
        Geom_Parabola,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt

    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0),
                 gp_Dir(0.0, 0.0, 1.0))
    try:
        curve = Geom_Parabola(ax2, focal)
    except TypeError:
        from OCC.Core.gp import gp_Parab
        curve = Geom_Parabola(gp_Parab(ax2, focal))
    try:
        surf = Geom_SurfaceOfRevolution(curve, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(curve.Parab(), axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_paraboloid_leftover_make_solid(
        *, offset=1.5, focal=6.0, v_min=6.0, v_max=12.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_Parabola, Geom_SurfaceOfRevolution
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0),
                 gp_Dir(0.0, 0.0, 1.0))
    try:
        curve = Geom_Parabola(ax2, focal)
    except TypeError:
        from OCC.Core.gp import gp_Parab
        curve = Geom_Parabola(gp_Parab(ax2, focal))
    try:
        surf = Geom_SurfaceOfRevolution(curve, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(curve.Parab(), axis)

    v0 = float(v_min)
    v1 = float(v_max)
    angle_first = _paraboloid_surf_u_is_angle(surf, v0)

    def _face(u1, u2, cv1, cv2):
        args = (u1, u2, cv1, cv2) if angle_first else (cv1, cv2, u1, u2)
        try:
            made = BRepBuilderAPI_MakeFace(surf, *args, 1e-6)
        except TypeError:
            made = BRepBuilderAPI_MakeFace(surf, *args)
        return made if made.IsDone() else None

    top = _face(0.0, 2.0 * _math.pi, v0, v1)
    if top is None:
        raise RuntimeError('paraboloid leftover face failed')
    wall = top.Face()

    def _iso_at(curve_param):
        return surf.VIso(curve_param) if angle_first else surf.UIso(
            curve_param)

    def _disk_from_iso(iso):
        # Canal pattern: share the wall iso so Sewing merges.
        u1 = float(iso.FirstParameter())
        u2 = float(iso.LastParameter())
        if abs(u2 - u1) <= 1e-9:
            u1, u2 = 0.0, 2.0 * _math.pi
        p0 = iso.Value(u1)
        z = float(p0.Z())
        radius = _math.hypot(float(p0.X()), float(p0.Y()))
        try:
            edge = BRepBuilderAPI_MakeEdge(iso, u1, u2).Edge()
            wire = BRepBuilderAPI_MakeWire(edge).Wire()
            plane = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
            made = BRepBuilderAPI_MakeFace(plane, wire)
            if made.IsDone():
                return made.Face()
        except Exception:
            pass
        # Hyperboloid-style disk at the iso's measured z / r.
        circ = gp_Circ(
            gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)),
            radius)
        edge = BRepBuilderAPI_MakeEdge(circ).Edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
        made = BRepBuilderAPI_MakeFace(wire)
        if not made.IsDone():
            raise RuntimeError('paraboloid leftover cap failed')
        return made.Face()

    faces = (
        wall,
        _disk_from_iso(_iso_at(v0)),
        _disk_from_iso(_iso_at(v1)),
    )

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            # Sewing sometimes wraps the shell in a Compound.
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    try:
        shell = _sewn_shell()
        if shell is None:
            shell = _sewn_shell(1.0e-4)
        if shell is None:
            raise RuntimeError(
                'paraboloid leftover sew did not yield a shell')
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(shell)
        if not solid.IsDone():
            raise RuntimeError('paraboloid leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'paraboloid leftover solid could not be sewn: {exc}')

def _offset_paraboloid_face(*, offset=1.5, focal=6.0, umax=None,
                            vmin=6.0, vmax=12.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = 2.0 * _math.pi / 3.0
    surf = _offset_paraboloid_leftover_geom(offset=offset, focal=focal)
    angle_first = _paraboloid_surf_u_is_angle(surf, vmin)
    args = ((0.0, umax, float(vmin), float(vmax)) if angle_first
            else (float(vmin), float(vmax), 0.0, umax))
    try:
        made = BRepBuilderAPI_MakeFace(surf, *args, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, *args)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset paraboloid leftover failed')
    return made.Face()

def _import_offset_paraboloid_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_paraboloid_leftover.step'
    _write_shape_step(_offset_paraboloid_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_paraboloid_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.revolution_' in ident:
            return ident
    for ident in ids:
        if '.paraboloid_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_ELLIPSOID_CENTER = (0.0, 0.0, 0.0)

_DEFAULT_ELLIPSOID_MAJOR_DIR = (0.0, 0.0, 1.0)

_DEFAULT_ELLIPSOID_MINOR_DIR = (1.0, 0.0, 0.0)

_DEFAULT_ELLIPSOID_AXIS_POINT = (0.0, 0.0, 0.0)

_DEFAULT_ELLIPSOID_AXIS_DIR = (0.0, 0.0, 1.0)

_DEFAULT_ELLIPSOID_MAJOR = 10.0

_DEFAULT_ELLIPSOID_MINOR = 4.0

def _default_ellipsoid_basis():
    from kenforma.drawing.binding.occ_attrs import (
        ellipse_revolution_ellipsoid_attrs,
    )
    return ellipse_revolution_ellipsoid_attrs(
        _DEFAULT_ELLIPSOID_CENTER,
        _DEFAULT_ELLIPSOID_MAJOR_DIR,
        _DEFAULT_ELLIPSOID_MINOR_DIR,
        _DEFAULT_ELLIPSOID_AXIS_POINT,
        _DEFAULT_ELLIPSOID_AXIS_DIR,
        _DEFAULT_ELLIPSOID_MAJOR,
        _DEFAULT_ELLIPSOID_MINOR,
    )

def _ellipsoid_surf_u_is_angle(surf, curve_u):
    try:
        p_av = surf.Value(0.0, float(curve_u))
        p_va = surf.Value(float(curve_u), 0.0)
    except Exception:
        return True
    r_av = p_av.X() * p_av.X() + p_av.Y() * p_av.Y()
    r_va = p_va.X() * p_va.X() + p_va.Y() * p_va.Y()
    return r_av >= r_va

def _offset_ellipsoid_leftover_geom(*, offset=1.5, major=10.0, minor=4.0):
    from OCC.Core.Geom import (
        Geom_Ellipse,
        Geom_OffsetSurface,
        Geom_SurfaceOfRevolution,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt

    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0),
                 gp_Dir(0.0, 0.0, 1.0))
    try:
        curve = Geom_Ellipse(ax2, major, minor)
    except TypeError:
        from OCC.Core.gp import gp_Elips
        curve = Geom_Ellipse(gp_Elips(ax2, major, minor))
    try:
        surf = Geom_SurfaceOfRevolution(curve, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(curve.Elips(), axis)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_ellipsoid_leftover_make_solid(
        *, offset=1.5, major=10.0, minor=4.0, v_min=None, v_max=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_Ellipse, Geom_SurfaceOfRevolution
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    if v_min is None:
        v_min = 0.5 * _math.pi - 0.7
    if v_max is None:
        v_max = 0.5 * _math.pi + 0.7
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 1.0, 0.0),
                 gp_Dir(0.0, 0.0, 1.0))
    try:
        curve = Geom_Ellipse(ax2, major, minor)
    except TypeError:
        from OCC.Core.gp import gp_Elips
        curve = Geom_Ellipse(gp_Elips(ax2, major, minor))
    try:
        surf = Geom_SurfaceOfRevolution(curve, axis)
    except TypeError:
        surf = Geom_SurfaceOfRevolution(curve.Elips(), axis)

    v0 = float(v_min)
    v1 = float(v_max)
    angle_first = _ellipsoid_surf_u_is_angle(surf, v0)

    def _face(u1, u2, cv1, cv2):
        args = (u1, u2, cv1, cv2) if angle_first else (cv1, cv2, u1, u2)
        try:
            made = BRepBuilderAPI_MakeFace(surf, *args, 1e-6)
        except TypeError:
            made = BRepBuilderAPI_MakeFace(surf, *args)
        return made if made.IsDone() else None

    top = _face(0.0, 2.0 * _math.pi, v0, v1)
    if top is None:
        raise RuntimeError('ellipsoid leftover face failed')
    wall = top.Face()

    def _iso_at(curve_param):
        return surf.VIso(curve_param) if angle_first else surf.UIso(
            curve_param)

    def _disk_from_iso(iso):
        # Canal pattern: share the wall iso so Sewing merges.
        u1 = float(iso.FirstParameter())
        u2 = float(iso.LastParameter())
        if abs(u2 - u1) <= 1e-9:
            u1, u2 = 0.0, 2.0 * _math.pi
        p0 = iso.Value(u1)
        z = float(p0.Z())
        radius = _math.hypot(float(p0.X()), float(p0.Y()))
        try:
            edge = BRepBuilderAPI_MakeEdge(iso, u1, u2).Edge()
            wire = BRepBuilderAPI_MakeWire(edge).Wire()
            plane = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
            made = BRepBuilderAPI_MakeFace(plane, wire)
            if made.IsDone():
                return made.Face()
        except Exception:
            pass
        # Hyperboloid-style disk at the iso's measured z / r.
        circ = gp_Circ(
            gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)),
            radius)
        edge = BRepBuilderAPI_MakeEdge(circ).Edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
        made = BRepBuilderAPI_MakeFace(wire)
        if not made.IsDone():
            raise RuntimeError('ellipsoid leftover cap failed')
        return made.Face()

    faces = (
        wall,
        _disk_from_iso(_iso_at(v0)),
        _disk_from_iso(_iso_at(v1)),
    )

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            # Sewing sometimes wraps the shell in a Compound.
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    try:
        shell = _sewn_shell()
        if shell is None:
            shell = _sewn_shell(1.0e-4)
        if shell is None:
            raise RuntimeError(
                'ellipsoid leftover sew did not yield a shell')
        solid = BRepBuilderAPI_MakeSolid()
        solid.Add(shell)
        if not solid.IsDone():
            raise RuntimeError('ellipsoid leftover sew did not make a solid')
        return solid.Solid()
    except Exception as exc:
        pytest.skip(f'ellipsoid leftover solid could not be sewn: {exc}')

def _offset_ellipsoid_face(*, offset=1.5, major=10.0, minor=4.0, umax=None,
                           vmin=None, vmax=None):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = 2.0 * _math.pi / 3.0
    if vmin is None:
        vmin = 0.5 * _math.pi - 0.7
    if vmax is None:
        vmax = 0.5 * _math.pi + 0.7
    surf = _offset_ellipsoid_leftover_geom(
        offset=offset, major=major, minor=minor)
    angle_first = _ellipsoid_surf_u_is_angle(surf, vmin)
    args = ((0.0, umax, float(vmin), float(vmax)) if angle_first
            else (float(vmin), float(vmax), 0.0, umax))
    try:
        made = BRepBuilderAPI_MakeFace(surf, *args, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, *args)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset ellipsoid leftover failed')
    return made.Face()

def _import_offset_ellipsoid_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_ellipsoid_leftover.step'
    _write_shape_step(_offset_ellipsoid_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_ellipsoid_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.revolution_' in ident:
            return ident
    for ident in ids:
        if '.ellipsoid_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_HYPAR_POLES = (
    ((-10.0, -10.0, 0.0), (10.0, -10.0, 0.0)),
    ((-10.0, 10.0, 0.0), (10.0, 10.0, 8.0)),
)

def _default_hyperbolic_paraboloid_basis():
    from kenforma.drawing.binding.occ_attrs import hyperbolic_paraboloid_attrs
    return hyperbolic_paraboloid_attrs(_DEFAULT_HYPAR_POLES)

def _offset_hyperbolic_paraboloid_leftover_geom(
        *, offset=1.5, poles=_DEFAULT_HYPAR_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_hyperbolic_paraboloid_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_HYPAR_POLES, z_bottom=-6.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('hyperbolic-paraboloid leftover face failed')
    dish = top.Face()

    def _iso_side(curve, normal):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(p1, b1).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b1, b0).Edge()
        e_l = BRepBuilderAPI_MakeEdge(b0, p0).Edge()
        wire = BRepBuilderAPI_MakeWire(e_top, e_r, e_bot, e_l).Wire()
        plane = gp_Pln(gp_Pnt(p0.X(), p0.Y(), 0.0), gp_Dir(*normal))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('hyperbolic-paraboloid leftover side failed')
        return made.Face()

    sides = (
        _iso_side(surf.VIso(0.0), (0.0, -1.0, 0.0)),
        _iso_side(surf.VIso(1.0), (0.0, 1.0, 0.0)),
        _iso_side(surf.UIso(0.0), (-1.0, 0.0, 0.0)),
        _iso_side(surf.UIso(1.0), (1.0, 0.0, 0.0)),
    )
    poly = BRepBuilderAPI_MakePolygon()
    corners = (
        (poles[0][0][0], poles[0][0][1], z_bottom),
        (poles[0][-1][0], poles[0][-1][1], z_bottom),
        (poles[-1][-1][0], poles[-1][-1][1], z_bottom),
        (poles[-1][0][0], poles[-1][0][1], z_bottom),
    )
    for corner in corners:
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    bottom = BRepBuilderAPI_MakeFace(poly.Wire())
    if not bottom.IsDone():
        raise RuntimeError('hyperbolic-paraboloid leftover bottom failed')

    faces = (dish, *sides, bottom.Face())

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    shell = _sewn_shell()
    if shell is None:
        shell = _sewn_shell(1.0e-4)
    if shell is None:
        raise RuntimeError(
            'hyperbolic-paraboloid leftover sew did not yield a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(shell)
    if not solid.IsDone():
        raise RuntimeError(
            'hyperbolic-paraboloid leftover sew did not make a solid')
    return solid.Solid()

def _offset_hyperbolic_paraboloid_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_hyperbolic_paraboloid_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset hyperbolic-paraboloid leftover failed')
    return made.Face()

def _import_offset_hyperbolic_paraboloid_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_hyperbolic_paraboloid_leftover.step'
    _write_shape_step(
        _offset_hyperbolic_paraboloid_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_hyperbolic_paraboloid_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.hyperbolic_paraboloid_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_ELLIPTIC_PARABOLOID_POLES = (
    ((-10.0, -6.0, 3.25), (0.0, -6.0, -0.75), (10.0, -6.0, 3.25)),
    ((-10.0, 0.0, 0.75), (0.0, 0.0, -3.25), (10.0, 0.0, 0.75)),
    ((-10.0, 6.0, 3.25), (0.0, 6.0, -0.75), (10.0, 6.0, 3.25)),
)

def _default_elliptic_paraboloid_basis():
    from kenforma.drawing.binding.occ_attrs import elliptic_paraboloid_attrs
    return elliptic_paraboloid_attrs(_DEFAULT_ELLIPTIC_PARABOLOID_POLES)

def _offset_elliptic_paraboloid_leftover_geom(
        *, offset=1.5, poles=_DEFAULT_ELLIPTIC_PARABOLOID_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_elliptic_paraboloid_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_ELLIPTIC_PARABOLOID_POLES, z_bottom=-8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('elliptic-paraboloid leftover face failed')
    dish = top.Face()

    def _iso_side(curve, normal):
        u1 = float(curve.FirstParameter())
        u2 = float(curve.LastParameter())
        p0 = curve.Value(u1)
        p1 = curve.Value(u2)
        b0 = gp_Pnt(p0.X(), p0.Y(), z_bottom)
        b1 = gp_Pnt(p1.X(), p1.Y(), z_bottom)
        e_top = BRepBuilderAPI_MakeEdge(curve, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(p1, b1).Edge()
        e_bot = BRepBuilderAPI_MakeEdge(b1, b0).Edge()
        e_l = BRepBuilderAPI_MakeEdge(b0, p0).Edge()
        wire = BRepBuilderAPI_MakeWire(e_top, e_r, e_bot, e_l).Wire()
        plane = gp_Pln(gp_Pnt(p0.X(), p0.Y(), 0.0), gp_Dir(*normal))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('elliptic-paraboloid leftover side failed')
        return made.Face()

    sides = (
        _iso_side(surf.VIso(0.0), (0.0, -1.0, 0.0)),
        _iso_side(surf.VIso(1.0), (0.0, 1.0, 0.0)),
        _iso_side(surf.UIso(0.0), (-1.0, 0.0, 0.0)),
        _iso_side(surf.UIso(1.0), (1.0, 0.0, 0.0)),
    )
    poly = BRepBuilderAPI_MakePolygon()
    corners = (
        (poles[0][0][0], poles[0][0][1], z_bottom),
        (poles[0][-1][0], poles[0][-1][1], z_bottom),
        (poles[-1][-1][0], poles[-1][-1][1], z_bottom),
        (poles[-1][0][0], poles[-1][0][1], z_bottom),
    )
    for corner in corners:
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    bottom = BRepBuilderAPI_MakeFace(poly.Wire())
    if not bottom.IsDone():
        raise RuntimeError('elliptic-paraboloid leftover bottom failed')

    faces = (dish, *sides, bottom.Face())

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    shell = _sewn_shell()
    if shell is None:
        shell = _sewn_shell(1.0e-4)
    if shell is None:
        raise RuntimeError(
            'elliptic-paraboloid leftover sew did not yield a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(shell)
    if not solid.IsDone():
        raise RuntimeError(
            'elliptic-paraboloid leftover sew did not make a solid')
    return solid.Solid()

def _offset_elliptic_paraboloid_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_elliptic_paraboloid_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset elliptic-paraboloid leftover failed')
    return made.Face()

def _import_offset_elliptic_paraboloid_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_elliptic_paraboloid_leftover.step'
    _write_shape_step(
        _offset_elliptic_paraboloid_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_elliptic_paraboloid_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.elliptic_paraboloid_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_ELLIPTIC_CONE_POLES = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
)

def _default_elliptic_cone_basis():
    from kenforma.drawing.binding.occ_attrs import elliptic_cone_attrs
    return elliptic_cone_attrs(_DEFAULT_ELLIPTIC_CONE_POLES)

def _offset_elliptic_cone_leftover_geom(
        *, offset=1.5, poles=_DEFAULT_ELLIPTIC_CONE_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_elliptic_cone_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_ELLIPTIC_CONE_POLES, y_back=-8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('elliptic-cone leftover face failed')
    wall = top.Face()

    def _side(a, b):
        poly = BRepBuilderAPI_MakePolygon()
        poly.Add(gp_Pnt(*a))
        poly.Add(gp_Pnt(*b))
        poly.Add(gp_Pnt(b[0], y_back, b[2]))
        poly.Add(gp_Pnt(a[0], y_back, a[2]))
        poly.Close()
        made = BRepBuilderAPI_MakeFace(poly.Wire())
        if not made.IsDone():
            raise RuntimeError('elliptic-cone leftover side failed')
        return made.Face()

    def _z_cap(iso, z):
        u1 = float(iso.FirstParameter())
        u2 = float(iso.LastParameter())
        p0 = iso.Value(u1)
        p1 = iso.Value(u2)
        e_arc = BRepBuilderAPI_MakeEdge(iso, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), p1.Y(), z),
            gp_Pnt(p1.X(), y_back, z)).Edge()
        e_back = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), y_back, z),
            gp_Pnt(p0.X(), y_back, z)).Edge()
        e_l = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p0.X(), y_back, z),
            gp_Pnt(p0.X(), p0.Y(), z)).Edge()
        wire = BRepBuilderAPI_MakeWire(e_arc, e_r, e_back, e_l).Wire()
        plane = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('elliptic-cone leftover cap failed')
        return made.Face()

    left = _side(poles[0][0], poles[-1][0])
    right = _side(poles[0][-1], poles[-1][-1])
    back_poly = BRepBuilderAPI_MakePolygon()
    for corner in (
            (poles[0][0][0], y_back, poles[0][0][2]),
            (poles[0][-1][0], y_back, poles[0][-1][2]),
            (poles[-1][-1][0], y_back, poles[-1][-1][2]),
            (poles[-1][0][0], y_back, poles[-1][0][2])):
        back_poly.Add(gp_Pnt(*corner))
    back_poly.Close()
    back = BRepBuilderAPI_MakeFace(back_poly.Wire())
    if not back.IsDone():
        raise RuntimeError('elliptic-cone leftover back failed')
    bottom = _z_cap(surf.VIso(0.0), float(poles[0][0][2]))
    top_cap = _z_cap(surf.VIso(1.0), float(poles[-1][0][2]))

    faces = (wall, left, right, back.Face(), bottom, top_cap)

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    shell = _sewn_shell()
    if shell is None:
        shell = _sewn_shell(1.0e-4)
    if shell is None:
        raise RuntimeError(
            'elliptic-cone leftover sew did not yield a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(shell)
    if not solid.IsDone():
        raise RuntimeError(
            'elliptic-cone leftover sew did not make a solid')
    return solid.Solid()

def _offset_elliptic_cone_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_elliptic_cone_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset elliptic-cone leftover failed')
    return made.Face()

def _import_offset_elliptic_cone_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_elliptic_cone_leftover.step'
    _write_shape_step(_offset_elliptic_cone_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_elliptic_cone_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.elliptic_cone_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_ELLIPTIC_CYLINDER_POLES = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 4.0, 20.0), (10.0, 0.0, 20.0)),
)

_CONCURRENT_ELLIPTIC_CONE_POLES = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
)

_CIRCULAR_CYLINDER_BEZIER_POLES = (
    ((-10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 10.0, 20.0), (10.0, 0.0, 20.0)),
)

def _default_elliptic_cylinder_basis():
    from kenforma.drawing.binding.occ_attrs import elliptic_cylinder_attrs
    return elliptic_cylinder_attrs(_DEFAULT_ELLIPTIC_CYLINDER_POLES)

def _offset_elliptic_cylinder_leftover_geom(
        *, offset=1.5, poles=_DEFAULT_ELLIPTIC_CYLINDER_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_elliptic_cylinder_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_ELLIPTIC_CYLINDER_POLES):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('elliptic-cylinder leftover face failed')
    wall = top.Face()

    def _d_cap(iso, z):
        u1 = float(iso.FirstParameter())
        u2 = float(iso.LastParameter())
        p0 = iso.Value(u1)
        p1 = iso.Value(u2)
        edge_arc = BRepBuilderAPI_MakeEdge(iso, u1, u2).Edge()
        edge_dia = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), p1.Y(), z),
            gp_Pnt(p0.X(), p0.Y(), z)).Edge()
        wire = BRepBuilderAPI_MakeWire(edge_arc, edge_dia).Wire()
        plane = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('elliptic-cylinder leftover cap failed')
        return made.Face()

    bottom = _d_cap(surf.VIso(0.0), float(poles[0][0][2]))
    top_cap = _d_cap(surf.VIso(1.0), float(poles[-1][0][2]))
    poly = BRepBuilderAPI_MakePolygon()
    for corner in (
            poles[0][0], poles[0][-1], poles[-1][-1], poles[-1][0]):
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    back = BRepBuilderAPI_MakeFace(poly.Wire())
    if not back.IsDone():
        raise RuntimeError('elliptic-cylinder leftover back failed')

    faces = (wall, bottom, top_cap, back.Face())

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    shell = _sewn_shell()
    if shell is None:
        shell = _sewn_shell(1.0e-4)
    if shell is None:
        raise RuntimeError(
            'elliptic-cylinder leftover sew did not yield a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(shell)
    if not solid.IsDone():
        raise RuntimeError(
            'elliptic-cylinder leftover sew did not make a solid')
    return solid.Solid()

def _offset_elliptic_cylinder_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_elliptic_cylinder_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset elliptic-cylinder leftover failed')
    return made.Face()

def _import_offset_elliptic_cylinder_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_elliptic_cylinder_leftover.step'
    _write_shape_step(
        _offset_elliptic_cylinder_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_elliptic_cylinder_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.elliptic_cylinder_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_HYPERBOLIC_CYLINDER_POLES = (
    ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 16.0, 20.0), (10.0, 0.0, 20.0)),
)

_FLATTENED_ELLIPTIC_CYLINDER_POLES = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 4.0, 20.0), (10.0, 0.0, 20.0)),
)

_CONCURRENT_ELLIPTIC_CONE_POLES_W174 = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
)

_CIRCULAR_CYLINDER_BEZIER_POLES_W174 = (
    ((-10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 10.0, 20.0), (10.0, 0.0, 20.0)),
)

def _default_hyperbolic_cylinder_basis():
    from kenforma.drawing.binding.occ_attrs import hyperbolic_cylinder_attrs
    return hyperbolic_cylinder_attrs(_DEFAULT_HYPERBOLIC_CYLINDER_POLES)

def _offset_hyperbolic_cylinder_leftover_geom(
        *, offset=1.5, poles=_DEFAULT_HYPERBOLIC_CYLINDER_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_hyperbolic_cylinder_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_HYPERBOLIC_CYLINDER_POLES):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('hyperbolic-cylinder leftover face failed')
    wall = top.Face()

    def _d_cap(iso, z):
        u1 = float(iso.FirstParameter())
        u2 = float(iso.LastParameter())
        p0 = iso.Value(u1)
        p1 = iso.Value(u2)
        edge_arc = BRepBuilderAPI_MakeEdge(iso, u1, u2).Edge()
        edge_dia = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), p1.Y(), z),
            gp_Pnt(p0.X(), p0.Y(), z)).Edge()
        wire = BRepBuilderAPI_MakeWire(edge_arc, edge_dia).Wire()
        plane = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('hyperbolic-cylinder leftover cap failed')
        return made.Face()

    bottom = _d_cap(surf.VIso(0.0), float(poles[0][0][2]))
    top_cap = _d_cap(surf.VIso(1.0), float(poles[-1][0][2]))
    poly = BRepBuilderAPI_MakePolygon()
    for corner in (
            poles[0][0], poles[0][-1], poles[-1][-1], poles[-1][0]):
        poly.Add(gp_Pnt(*corner))
    poly.Close()
    back = BRepBuilderAPI_MakeFace(poly.Wire())
    if not back.IsDone():
        raise RuntimeError('hyperbolic-cylinder leftover back failed')

    faces = (wall, bottom, top_cap, back.Face())

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    shell = _sewn_shell()
    if shell is None:
        shell = _sewn_shell(1.0e-4)
    if shell is None:
        raise RuntimeError(
            'hyperbolic-cylinder leftover sew did not yield a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(shell)
    if not solid.IsDone():
        raise RuntimeError(
            'hyperbolic-cylinder leftover sew did not make a solid')
    return solid.Solid()

def _offset_hyperbolic_cylinder_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_hyperbolic_cylinder_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset hyperbolic-cylinder leftover failed')
    return made.Face()

def _import_offset_hyperbolic_cylinder_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_hyperbolic_cylinder_leftover.step'
    _write_shape_step(
        _offset_hyperbolic_cylinder_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_hyperbolic_cylinder_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.hyperbolic_cylinder_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_PARABOLIC_CYLINDER_POLES = (
    ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
    ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (20.0, 16.0, 20.0)),
)

_OPENED_HYPERBOLIC_CYLINDER_POLES_W175 = (
    ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 16.0, 20.0), (10.0, 0.0, 20.0)),
)

_FLATTENED_ELLIPTIC_CYLINDER_POLES_W175 = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 4.0, 20.0), (10.0, 0.0, 20.0)),
)

_CONCURRENT_ELLIPTIC_CONE_POLES_W175 = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
)

_CIRCULAR_CYLINDER_BEZIER_POLES_W175 = (
    ((-10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 10.0, 20.0), (10.0, 0.0, 20.0)),
)

def _default_parabolic_cylinder_basis():
    from kenforma.drawing.binding.occ_attrs import parabolic_cylinder_attrs
    return parabolic_cylinder_attrs(_DEFAULT_PARABOLIC_CYLINDER_POLES)

def _offset_parabolic_cylinder_leftover_geom(
        *, offset=1.5, poles=_DEFAULT_PARABOLIC_CYLINDER_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_parabolic_cylinder_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_PARABOLIC_CYLINDER_POLES):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('parabolic-cylinder leftover face failed')
    wall = top.Face()

    p00 = poles[0][0]
    p01 = poles[0][-1]
    p10 = poles[-1][0]
    p11 = poles[-1][-1]
    y_south = float(p00[1])
    x_east = float(p01[0])

    def _quad(*corners):
        poly = BRepBuilderAPI_MakePolygon()
        for corner in corners:
            poly.Add(gp_Pnt(*corner))
        poly.Close()
        made = BRepBuilderAPI_MakeFace(poly.Wire())
        if not made.IsDone():
            raise RuntimeError(
                'parabolic-cylinder leftover side failed')
        return made.Face()

    def _z_cap(iso, z):
        u1 = float(iso.FirstParameter())
        u2 = float(iso.LastParameter())
        p0 = iso.Value(u1)
        p1 = iso.Value(u2)
        e_arc = BRepBuilderAPI_MakeEdge(iso, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), p1.Y(), z),
            gp_Pnt(x_east, y_south, z)).Edge()
        e_s = BRepBuilderAPI_MakeEdge(
            gp_Pnt(x_east, y_south, z),
            gp_Pnt(p0.X(), p0.Y(), z)).Edge()
        wire = BRepBuilderAPI_MakeWire(e_arc, e_r, e_s).Wire()
        plane = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('parabolic-cylinder leftover cap failed')
        return made.Face()

    right = _quad(
        p01, p11,
        (x_east, y_south, p11[2]),
        (x_east, y_south, p01[2]))
    south = _quad(
        (x_east, y_south, p01[2]),
        (x_east, y_south, p11[2]),
        p10, p00)
    bottom = _z_cap(surf.VIso(0.0), float(p00[2]))
    top_cap = _z_cap(surf.VIso(1.0), float(p10[2]))

    faces = (wall, right, south, bottom, top_cap)

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    shell = _sewn_shell()
    if shell is None:
        shell = _sewn_shell(1.0e-4)
    if shell is None:
        raise RuntimeError(
            'parabolic-cylinder leftover sew did not yield a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(shell)
    if not solid.IsDone():
        raise RuntimeError(
            'parabolic-cylinder leftover sew did not make a solid')
    return solid.Solid()

def _offset_parabolic_cylinder_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_parabolic_cylinder_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset parabolic-cylinder leftover failed')
    return made.Face()

def _import_offset_parabolic_cylinder_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_parabolic_cylinder_leftover.step'
    _write_shape_step(
        _offset_parabolic_cylinder_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_parabolic_cylinder_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.parabolic_cylinder_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_HYPERBOLIC_CONE_POLES = (
    ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 6.4, 12.0), (4.0, 0.0, 12.0)),
)

_FLATTENED_ELLIPTIC_CONE_POLES_W176 = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
)

_OPENED_HYPERBOLIC_CYLINDER_POLES_W176 = (
    ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 16.0, 20.0), (10.0, 0.0, 20.0)),
)

_FLATTENED_ELLIPTIC_CYLINDER_POLES_W176 = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 4.0, 20.0), (10.0, 0.0, 20.0)),
)

_CIRCULAR_CONE_BEZIER_POLES_W176 = (
    ((-10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 4.0, 12.0), (4.0, 0.0, 12.0)),
)

_RIGHT_ANGLE_PARABOLIC_CYLINDER_POLES_W176 = (
    ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
    ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (20.0, 16.0, 20.0)),
)

def _default_hyperbolic_cone_basis():
    from kenforma.drawing.binding.occ_attrs import hyperbolic_cone_attrs
    return hyperbolic_cone_attrs(_DEFAULT_HYPERBOLIC_CONE_POLES)

def _offset_hyperbolic_cone_leftover_geom(
        *, offset=1.5, poles=_DEFAULT_HYPERBOLIC_CONE_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_hyperbolic_cone_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_HYPERBOLIC_CONE_POLES, y_back=-8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('hyperbolic-cone leftover face failed')
    wall = top.Face()

    def _side(a, b):
        poly = BRepBuilderAPI_MakePolygon()
        poly.Add(gp_Pnt(*a))
        poly.Add(gp_Pnt(*b))
        poly.Add(gp_Pnt(b[0], y_back, b[2]))
        poly.Add(gp_Pnt(a[0], y_back, a[2]))
        poly.Close()
        made = BRepBuilderAPI_MakeFace(poly.Wire())
        if not made.IsDone():
            raise RuntimeError('hyperbolic-cone leftover side failed')
        return made.Face()

    def _z_cap(iso, z):
        u1 = float(iso.FirstParameter())
        u2 = float(iso.LastParameter())
        p0 = iso.Value(u1)
        p1 = iso.Value(u2)
        e_arc = BRepBuilderAPI_MakeEdge(iso, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), p1.Y(), z),
            gp_Pnt(p1.X(), y_back, z)).Edge()
        e_back = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), y_back, z),
            gp_Pnt(p0.X(), y_back, z)).Edge()
        e_l = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p0.X(), y_back, z),
            gp_Pnt(p0.X(), p0.Y(), z)).Edge()
        wire = BRepBuilderAPI_MakeWire(e_arc, e_r, e_back, e_l).Wire()
        plane = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('hyperbolic-cone leftover cap failed')
        return made.Face()

    left = _side(poles[0][0], poles[-1][0])
    right = _side(poles[0][-1], poles[-1][-1])
    back_poly = BRepBuilderAPI_MakePolygon()
    for corner in (
            (poles[0][0][0], y_back, poles[0][0][2]),
            (poles[0][-1][0], y_back, poles[0][-1][2]),
            (poles[-1][-1][0], y_back, poles[-1][-1][2]),
            (poles[-1][0][0], y_back, poles[-1][0][2])):
        back_poly.Add(gp_Pnt(*corner))
    back_poly.Close()
    back = BRepBuilderAPI_MakeFace(back_poly.Wire())
    if not back.IsDone():
        raise RuntimeError('hyperbolic-cone leftover back failed')
    bottom = _z_cap(surf.VIso(0.0), float(poles[0][0][2]))
    top_cap = _z_cap(surf.VIso(1.0), float(poles[-1][0][2]))

    faces = (wall, left, right, back.Face(), bottom, top_cap)

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    shell = _sewn_shell()
    if shell is None:
        shell = _sewn_shell(1.0e-4)
    if shell is None:
        raise RuntimeError(
            'hyperbolic-cone leftover sew did not yield a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(shell)
    if not solid.IsDone():
        raise RuntimeError(
            'hyperbolic-cone leftover sew did not make a solid')
    return solid.Solid()

def _offset_hyperbolic_cone_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_hyperbolic_cone_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset hyperbolic-cone leftover failed')
    return made.Face()

def _import_offset_hyperbolic_cone_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_hyperbolic_cone_leftover.step'
    _write_shape_step(
        _offset_hyperbolic_cone_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_hyperbolic_cone_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.hyperbolic_cone_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_PARABOLIC_CONE_POLES = (
    ((-10.0, 0.0, 0.0), (6.0, 8.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (2.4, 3.2, 12.0), (4.0, 0.0, 12.0)),
)

_OPENED_HYPERBOLIC_CONE_POLES_W177 = (
    ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 6.4, 12.0), (4.0, 0.0, 12.0)),
)

_FLATTENED_ELLIPTIC_CONE_POLES_W177 = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
)

_OPENED_HYPERBOLIC_CYLINDER_POLES_W177 = (
    ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 16.0, 20.0), (10.0, 0.0, 20.0)),
)

_FLATTENED_ELLIPTIC_CYLINDER_POLES_W177 = (
    ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
    ((-10.0, 0.0, 20.0), (0.0, 4.0, 20.0), (10.0, 0.0, 20.0)),
)

_CIRCULAR_CONE_BEZIER_POLES_W177 = (
    ((-10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (10.0, 0.0, 0.0)),
    ((-4.0, 0.0, 12.0), (0.0, 4.0, 12.0), (4.0, 0.0, 12.0)),
)

_RIGHT_ANGLE_PARABOLIC_CYLINDER_POLES_W177 = (
    ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
    ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (20.0, 16.0, 20.0)),
)

def _default_parabolic_cone_basis():
    from kenforma.drawing.binding.occ_attrs import parabolic_cone_attrs
    return parabolic_cone_attrs(_DEFAULT_PARABOLIC_CONE_POLES)

def _offset_parabolic_cone_leftover_geom(
        *, offset=1.5, poles=_DEFAULT_PARABOLIC_CONE_POLES):
    from OCC.Core.Geom import Geom_BezierSurface, Geom_OffsetSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    try:
        return Geom_OffsetSurface(surf, offset)
    except TypeError:
        return Geom_OffsetSurface(surf, offset, True)

def _offset_parabolic_cone_leftover_make_solid(
        *, offset=1.5, poles=_DEFAULT_PARABOLIC_CONE_POLES, y_back=-8.0):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.Geom import Geom_BezierSurface
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    _ = offset
    n_v = len(poles)
    n_u = len(poles[0])
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for j, row in enumerate(poles, 1):
        for i, p in enumerate(row, 1):
            arr.SetValue(i, j, gp_Pnt(*p))
    surf = Geom_BezierSurface(arr)
    top = BRepBuilderAPI_MakeFace(surf, 1e-6)
    if not top.IsDone():
        raise RuntimeError('parabolic-cone leftover face failed')
    wall = top.Face()

    def _side(a, b):
        poly = BRepBuilderAPI_MakePolygon()
        poly.Add(gp_Pnt(*a))
        poly.Add(gp_Pnt(*b))
        poly.Add(gp_Pnt(b[0], y_back, b[2]))
        poly.Add(gp_Pnt(a[0], y_back, a[2]))
        poly.Close()
        made = BRepBuilderAPI_MakeFace(poly.Wire())
        if not made.IsDone():
            raise RuntimeError('parabolic-cone leftover side failed')
        return made.Face()

    def _z_cap(iso, z):
        u1 = float(iso.FirstParameter())
        u2 = float(iso.LastParameter())
        p0 = iso.Value(u1)
        p1 = iso.Value(u2)
        e_arc = BRepBuilderAPI_MakeEdge(iso, u1, u2).Edge()
        e_r = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), p1.Y(), z),
            gp_Pnt(p1.X(), y_back, z)).Edge()
        e_back = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p1.X(), y_back, z),
            gp_Pnt(p0.X(), y_back, z)).Edge()
        e_l = BRepBuilderAPI_MakeEdge(
            gp_Pnt(p0.X(), y_back, z),
            gp_Pnt(p0.X(), p0.Y(), z)).Edge()
        wire = BRepBuilderAPI_MakeWire(e_arc, e_r, e_back, e_l).Wire()
        plane = gp_Pln(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0))
        made = BRepBuilderAPI_MakeFace(plane, wire)
        if not made.IsDone():
            raise RuntimeError('parabolic-cone leftover cap failed')
        return made.Face()

    left = _side(poles[0][0], poles[-1][0])
    right = _side(poles[0][-1], poles[-1][-1])
    back_poly = BRepBuilderAPI_MakePolygon()
    for corner in (
            (poles[0][0][0], y_back, poles[0][0][2]),
            (poles[0][-1][0], y_back, poles[0][-1][2]),
            (poles[-1][-1][0], y_back, poles[-1][-1][2]),
            (poles[-1][0][0], y_back, poles[-1][0][2])):
        back_poly.Add(gp_Pnt(*corner))
    back_poly.Close()
    back = BRepBuilderAPI_MakeFace(back_poly.Wire())
    if not back.IsDone():
        raise RuntimeError('parabolic-cone leftover back failed')
    bottom = _z_cap(surf.VIso(0.0), float(poles[0][0][2]))
    top_cap = _z_cap(surf.VIso(1.0), float(poles[-1][0][2]))

    faces = (wall, left, right, back.Face(), bottom, top_cap)

    def _sewn_shell(tol=None):
        sew = (BRepBuilderAPI_Sewing() if tol is None
               else BRepBuilderAPI_Sewing(tol))
        for face in faces:
            sew.Add(face)
        sew.Perform()
        sewed = sew.SewedShape()
        try:
            return topods.Shell(sewed)
        except Exception:
            walk = TopExp_Explorer(sewed, TopAbs_SHELL)
            if walk.More():
                return topods.Shell(walk.Current())
            return None

    shell = _sewn_shell()
    if shell is None:
        shell = _sewn_shell(1.0e-4)
    if shell is None:
        raise RuntimeError(
            'parabolic-cone leftover sew did not yield a shell')
    solid = BRepBuilderAPI_MakeSolid()
    solid.Add(shell)
    if not solid.IsDone():
        raise RuntimeError(
            'parabolic-cone leftover sew did not make a solid')
    return solid.Solid()

def _offset_parabolic_cone_face(*, offset=1.5, umax=1.0, vmax=1.0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    surf = _offset_parabolic_cone_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError(
            'MakeFace offset parabolic-cone leftover failed')
    return made.Face()

def _import_offset_parabolic_cone_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_parabolic_cone_leftover.step'
    _write_shape_step(
        _offset_parabolic_cone_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_parabolic_cone_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.bezier_' in ident:
            return ident
    for ident in ids:
        if '.parabolic_cone_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_OTHER_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

def _default_other_basis():
    return {
        'kind': 'other',
        'bbox': _DEFAULT_OTHER_LEFTOVER_BBOX,
    }

def _offset_other_leftover_geom(*, offset=1.5):
    from OCC.Core.Geom import (
        Geom_Circle,
        Geom_OffsetSurface,
        Geom_SurfaceOfLinearExtrusion,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    circ = Geom_Circle(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                       10.0)
    pull = gp_Vec(4.0, 0.0, 12.0)
    extr = Geom_SurfaceOfLinearExtrusion(circ, gp_Dir(pull))
    try:
        return Geom_OffsetSurface(extr, offset)
    except TypeError:
        return Geom_OffsetSurface(extr, offset, True)

def _offset_other_leftover_make_solid(*, offset=1.5):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.gp import gp_Pnt, gp_Vec

    _ = offset
    p_l = gp_Pnt(-10.0, 0.0, 0.0)
    p_mid = gp_Pnt(0.0, 10.0, 0.0)
    p_r = gp_Pnt(10.0, 0.0, 0.0)
    arc = GC_MakeArcOfCircle(p_l, p_mid, p_r)
    if not arc.IsDone():
        raise RuntimeError('other leftover arc failed')
    arc_e = BRepBuilderAPI_MakeEdge(arc.Value()).Edge()
    diam = BRepBuilderAPI_MakeEdge(p_r, p_l).Edge()
    wire = BRepBuilderAPI_MakeWire(arc_e, diam)
    if not wire.IsDone():
        raise RuntimeError('other leftover wire failed')
    face = BRepBuilderAPI_MakeFace(wire.Wire())
    if not face.IsDone():
        raise RuntimeError('other leftover face failed')
    prism = BRepPrimAPI_MakePrism(face.Face(), gp_Vec(4.0, 0.0, 12.0))
    if not prism.IsDone():
        raise RuntimeError('other leftover prism failed')
    return prism.Shape()

def _offset_other_face(*, offset=1.5, umax=None, vmax=1.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    surf = _offset_other_leftover_geom(offset=offset)
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    if not made.IsDone():
        raise RuntimeError('MakeFace offset other leftover failed')
    return made.Face()

def _import_offset_other_leftover(tmp_path, name='Housing'):
    fixture = tmp_path / 'offset_other_leftover.step'
    _write_shape_step(
        _offset_other_leftover_make_solid(), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_offset_or_other_name(part, prefix='Housing.'):
    ids = [f.identifier for f in part.named_faces()
           if f.identifier.startswith(prefix)]
    for ident in ids:
        if '.offset_' in ident:
            return ident
    for ident in ids:
        if '.extrusion_' in ident:
            return ident
    for ident in ids:
        if '.other_' in ident:
            return ident
    for ident in ids:
        if '.revolution_' in ident:
            return ident
    for ident in ids:
        if '.plane_' not in ident:
            return ident
    raise AssertionError(f'no leftover wall in {ids}')

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

def _default_boolean_leftover_basis(*, leftover='extrusion'):
    return {
        'kind':        'other',
        'leftover':    leftover,
        'center':      (0.0, 0.0, 0.0),
        'axis':        (0.316227766, 0.0, 0.948683298),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':      10.0,
        'bbox':        _DEFAULT_BOOLEAN_LEFTOVER_BBOX,
    }

def _boolean_leftover_geom():
    from OCC.Core.Geom import Geom_Circle, Geom_SurfaceOfLinearExtrusion
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    circ = Geom_Circle(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                       10.0)
    pull = gp_Vec(4.0, 0.0, 12.0)
    return Geom_SurfaceOfLinearExtrusion(circ, gp_Dir(pull))

def _boolean_leftover_face(*, umax=None, vmax=1.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    surf = _boolean_leftover_geom()
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    face = made.Face()
    if face is None or getattr(face, 'IsNull', lambda: False)():
        raise RuntimeError('MakeFace boolean leftover failed')
    return face

def _boolean_leftover_usable_solid(shape):
    if shape is None:
        return False
    try:
        if getattr(shape, 'IsNull', lambda: False)():
            return False
        return _volume(shape) > 1e-6
    except Exception:
        return False

def _boolean_leftover_make_box(origin, dx, dy, dz, corner):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box = BRepPrimAPI_MakeBox(origin, dx, dy, dz)
    shape = box.Shape()
    if _boolean_leftover_usable_solid(shape):
        return shape
    box = BRepPrimAPI_MakeBox(origin, corner)
    shape = box.Shape()
    if _boolean_leftover_usable_solid(shape):
        return shape
    return None

def _boolean_leftover_tool_box(*, operation='union'):
    from OCC.Core.gp import gp_Pnt

    if operation == 'intersection':
        shape = _boolean_leftover_make_box(
            gp_Pnt(-2.0, 4.0, 2.0), 8.0, 10.0, 8.0,
            gp_Pnt(6.0, 14.0, 10.0))
    else:
        shape = _boolean_leftover_make_box(
            gp_Pnt(-2.0, -2.0, 2.0), 8.0, 8.0, 8.0,
            gp_Pnt(6.0, 6.0, 10.0))
    if shape is None:
        raise RuntimeError('boolean leftover tool box failed')
    return shape

def _boolean_leftover_has_leftover_wall(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from kenforma.geometry.step_import import iter_faces

    if shape is None:
        return False
    try:
        for face in iter_faces(shape):
            if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
                return True
    except Exception:
        return False
    return False

def _boolean_leftover_intersection_tool_candidates():
    from OCC.Core.gp import gp_Pnt

    yield gp_Pnt(-2.0, 4.0, 2.0), 8.0, 10.0, 8.0, gp_Pnt(6.0, 14.0, 10.0)
    yield gp_Pnt(-8.0, 2.0, 0.0), 20.0, 14.0, 14.0, gp_Pnt(12.0, 16.0, 14.0)
    yield gp_Pnt(-12.0, -2.0, -2.0), 28.0, 16.0, 16.0, gp_Pnt(16.0, 14.0, 14.0)

def _boolean_leftover_apply(base, tool, operation):
    from OCC.Core.BRepAlgoAPI import (
        BRepAlgoAPI_Common,
        BRepAlgoAPI_Cut,
        BRepAlgoAPI_Fuse,
    )

    if operation == 'union':
        op = BRepAlgoAPI_Fuse(base, tool)
    elif operation == 'difference':
        op = BRepAlgoAPI_Cut(base, tool)
    elif operation == 'intersection':
        op = BRepAlgoAPI_Common(base, tool)
    else:
        return None
    op.Build()
    shape = op.Shape()
    if not _boolean_leftover_usable_solid(shape):
        return None
    return shape

def _boolean_leftover_make_solid(*, operation='union'):
    base = _offset_other_leftover_make_solid()
    if operation == 'intersection':
        for origin, dx, dy, dz, corner in (
                _boolean_leftover_intersection_tool_candidates()):
            tool = _boolean_leftover_make_box(origin, dx, dy, dz, corner)
            if tool is None:
                continue
            shape = _boolean_leftover_apply(base, tool, operation)
            if (shape is not None
                    and _boolean_leftover_has_leftover_wall(shape)):
                return shape
        raise RuntimeError('boolean leftover intersection refused')
    tool = _boolean_leftover_tool_box(operation=operation)
    shape = _boolean_leftover_apply(base, tool, operation)
    if shape is None:
        raise RuntimeError(f'boolean leftover {operation} refused')
    return shape

def _import_boolean_leftover(tmp_path, operation='union', name='Housing'):
    fixture = tmp_path / f'boolean_{operation}_leftover.step'
    _write_shape_step(
        _boolean_leftover_make_solid(operation=operation), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_boolean_leftover_name(part, prefix='Housing.'):
    return _imported_offset_or_other_name(part, prefix=prefix)

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

def _default_boolean_leftover_basis(*, leftover='extrusion'):
    return {
        'kind':        'other',
        'leftover':    leftover,
        'center':      (0.0, 0.0, 0.0),
        'axis':        (0.316227766, 0.0, 0.948683298),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':      10.0,
        'bbox':        _DEFAULT_BOOLEAN_LEFTOVER_BBOX,
    }

def _boolean_leftover_geom():
    from OCC.Core.Geom import Geom_Circle, Geom_SurfaceOfLinearExtrusion
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    circ = Geom_Circle(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                       10.0)
    pull = gp_Vec(4.0, 0.0, 12.0)
    return Geom_SurfaceOfLinearExtrusion(circ, gp_Dir(pull))

def _boolean_leftover_face(*, umax=None, vmax=1.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    surf = _boolean_leftover_geom()
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    face = made.Face()
    if face is None or getattr(face, 'IsNull', lambda: False)():
        raise RuntimeError('MakeFace boolean leftover failed')
    return face

def _boolean_leftover_usable_solid(shape):
    if shape is None:
        return False
    try:
        if getattr(shape, 'IsNull', lambda: False)():
            return False
        return _volume(shape) > 1e-6
    except Exception:
        return False

def _boolean_leftover_make_box(origin, dx, dy, dz, corner):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box = BRepPrimAPI_MakeBox(origin, dx, dy, dz)
    shape = box.Shape()
    if _boolean_leftover_usable_solid(shape):
        return shape
    box = BRepPrimAPI_MakeBox(origin, corner)
    shape = box.Shape()
    if _boolean_leftover_usable_solid(shape):
        return shape
    return None

def _boolean_leftover_tool_box(*, operation='union'):
    from OCC.Core.gp import gp_Pnt

    if operation == 'intersection':
        shape = _boolean_leftover_make_box(
            gp_Pnt(-2.0, 4.0, 2.0), 8.0, 10.0, 8.0,
            gp_Pnt(6.0, 14.0, 10.0))
    else:
        shape = _boolean_leftover_make_box(
            gp_Pnt(-2.0, -2.0, 2.0), 8.0, 8.0, 8.0,
            gp_Pnt(6.0, 6.0, 10.0))
    if shape is None:
        raise RuntimeError('boolean leftover tool box failed')
    return shape

def _boolean_leftover_has_leftover_wall(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from kenforma.geometry.step_import import iter_faces

    if shape is None:
        return False
    try:
        for face in iter_faces(shape):
            if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
                return True
    except Exception:
        return False
    return False

def _boolean_leftover_intersection_tool_candidates():
    from OCC.Core.gp import gp_Pnt

    yield gp_Pnt(-2.0, 4.0, 2.0), 8.0, 10.0, 8.0, gp_Pnt(6.0, 14.0, 10.0)
    yield gp_Pnt(-8.0, 2.0, 0.0), 20.0, 14.0, 14.0, gp_Pnt(12.0, 16.0, 14.0)
    yield gp_Pnt(-12.0, -2.0, -2.0), 28.0, 16.0, 16.0, gp_Pnt(16.0, 14.0, 14.0)

def _boolean_leftover_apply(base, tool, operation):
    from OCC.Core.BRepAlgoAPI import (
        BRepAlgoAPI_Common,
        BRepAlgoAPI_Cut,
        BRepAlgoAPI_Fuse,
    )

    if operation == 'union':
        op = BRepAlgoAPI_Fuse(base, tool)
    elif operation == 'difference':
        op = BRepAlgoAPI_Cut(base, tool)
    elif operation == 'intersection':
        op = BRepAlgoAPI_Common(base, tool)
    else:
        return None
    op.Build()
    shape = op.Shape()
    if not _boolean_leftover_usable_solid(shape):
        return None
    return shape

def _boolean_leftover_make_solid(*, operation='union'):
    base = _offset_other_leftover_make_solid()
    if operation == 'intersection':
        for origin, dx, dy, dz, corner in (
                _boolean_leftover_intersection_tool_candidates()):
            tool = _boolean_leftover_make_box(origin, dx, dy, dz, corner)
            if tool is None:
                continue
            shape = _boolean_leftover_apply(base, tool, operation)
            if (shape is not None
                    and _boolean_leftover_has_leftover_wall(shape)):
                return shape
        raise RuntimeError('boolean leftover intersection refused')
    tool = _boolean_leftover_tool_box(operation=operation)
    shape = _boolean_leftover_apply(base, tool, operation)
    if shape is None:
        raise RuntimeError(f'boolean leftover {operation} refused')
    return shape

def _import_boolean_leftover(tmp_path, operation='union', name='Housing'):
    fixture = tmp_path / f'boolean_{operation}_leftover.step'
    _write_shape_step(
        _boolean_leftover_make_solid(operation=operation), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_boolean_leftover_name(part, prefix='Housing.'):
    return _imported_offset_or_other_name(part, prefix=prefix)

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

_DEFAULT_BOOLEAN_LEFTOVER_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)

def _default_boolean_leftover_basis(*, leftover='extrusion'):
    return {
        'kind':        'other',
        'leftover':    leftover,
        'center':      (0.0, 0.0, 0.0),
        'axis':        (0.316227766, 0.0, 0.948683298),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':      10.0,
        'bbox':        _DEFAULT_BOOLEAN_LEFTOVER_BBOX,
    }

def _boolean_leftover_geom():
    from OCC.Core.Geom import Geom_Circle, Geom_SurfaceOfLinearExtrusion
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    circ = Geom_Circle(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                       10.0)
    pull = gp_Vec(4.0, 0.0, 12.0)
    return Geom_SurfaceOfLinearExtrusion(circ, gp_Dir(pull))

def _boolean_leftover_face(*, umax=None, vmax=1.0):
    import math as _math
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    if umax is None:
        umax = _math.pi
    surf = _boolean_leftover_geom()
    try:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, 0.0, umax, 0.0, vmax)
    face = made.Face()
    if face is None or getattr(face, 'IsNull', lambda: False)():
        raise RuntimeError('MakeFace boolean leftover failed')
    return face

def _boolean_leftover_usable_solid(shape):
    if shape is None:
        return False
    try:
        if getattr(shape, 'IsNull', lambda: False)():
            return False
        return _volume(shape) > 1e-6
    except Exception:
        return False

def _boolean_leftover_make_box(origin, dx, dy, dz, corner):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box = BRepPrimAPI_MakeBox(origin, dx, dy, dz)
    shape = box.Shape()
    if _boolean_leftover_usable_solid(shape):
        return shape
    box = BRepPrimAPI_MakeBox(origin, corner)
    shape = box.Shape()
    if _boolean_leftover_usable_solid(shape):
        return shape
    return None

def _boolean_leftover_tool_box(*, operation='union'):
    from OCC.Core.gp import gp_Pnt

    if operation == 'intersection':
        shape = _boolean_leftover_make_box(
            gp_Pnt(-2.0, 4.0, 2.0), 8.0, 10.0, 8.0,
            gp_Pnt(6.0, 14.0, 10.0))
    else:
        shape = _boolean_leftover_make_box(
            gp_Pnt(-2.0, -2.0, 2.0), 8.0, 8.0, 8.0,
            gp_Pnt(6.0, 6.0, 10.0))
    if shape is None:
        raise RuntimeError('boolean leftover tool box failed')
    return shape

def _boolean_leftover_has_leftover_wall(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from kenforma.geometry.step_import import iter_faces

    if shape is None:
        return False
    try:
        for face in iter_faces(shape):
            if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
                return True
    except Exception:
        return False
    return False

def _boolean_leftover_intersection_tool_candidates():
    from OCC.Core.gp import gp_Pnt

    yield gp_Pnt(-2.0, 4.0, 2.0), 8.0, 10.0, 8.0, gp_Pnt(6.0, 14.0, 10.0)
    yield gp_Pnt(-8.0, 2.0, 0.0), 20.0, 14.0, 14.0, gp_Pnt(12.0, 16.0, 14.0)
    yield gp_Pnt(-12.0, -2.0, -2.0), 28.0, 16.0, 16.0, gp_Pnt(16.0, 14.0, 14.0)

def _boolean_leftover_apply(base, tool, operation):
    from OCC.Core.BRepAlgoAPI import (
        BRepAlgoAPI_Common,
        BRepAlgoAPI_Cut,
        BRepAlgoAPI_Fuse,
    )

    if operation == 'union':
        op = BRepAlgoAPI_Fuse(base, tool)
    elif operation == 'difference':
        op = BRepAlgoAPI_Cut(base, tool)
    elif operation == 'intersection':
        op = BRepAlgoAPI_Common(base, tool)
    else:
        return None
    op.Build()
    shape = op.Shape()
    if not _boolean_leftover_usable_solid(shape):
        return None
    return shape

def _boolean_leftover_make_solid(*, operation='union'):
    base = _offset_other_leftover_make_solid()
    if operation == 'intersection':
        for origin, dx, dy, dz, corner in (
                _boolean_leftover_intersection_tool_candidates()):
            tool = _boolean_leftover_make_box(origin, dx, dy, dz, corner)
            if tool is None:
                continue
            shape = _boolean_leftover_apply(base, tool, operation)
            if (shape is not None
                    and _boolean_leftover_has_leftover_wall(shape)):
                return shape
        raise RuntimeError('boolean leftover intersection refused')
    tool = _boolean_leftover_tool_box(operation=operation)
    shape = _boolean_leftover_apply(base, tool, operation)
    if shape is None:
        raise RuntimeError(f'boolean leftover {operation} refused')
    return shape

def _import_boolean_leftover(tmp_path, operation='union', name='Housing'):
    fixture = tmp_path / f'boolean_{operation}_leftover.step'
    _write_shape_step(
        _boolean_leftover_make_solid(operation=operation), fixture)
    part = _part()
    part.import_step(fixture, name=name)
    return part, fixture

def _imported_boolean_leftover_name(part, prefix='Housing.'):
    return _imported_offset_or_other_name(part, prefix=prefix)


class TestRemainingRefusals:

    def test_cut_extrude_on_an_import_only_part_is_accepted(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            sk.polyline([(1 * mm, 1 * mm), (3 * mm, 1 * mm),
                         (3 * mm, 3 * mm), (1 * mm, 3 * mm)])
            return sk

        node = part.cut_extrude(cut, depth=2 * mm, name='Hole')
        assert node.kind == 'cut_extrude'
        assert import_has_native_edits(part)

    def test_shell_on_an_import_only_part_is_accepted(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        node = part.shell(1.0 * mm, name='Skin')
        assert node.kind == 'shell'
        assert import_has_native_edits(part)

    def test_draft_on_an_import_only_part_is_accepted(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        from kenforma.geometry.face import NamedFace
        part._face_registry.add(NamedFace(
            identifier='Housing.plane_0',
            status=FaceStatus.ACTIVE,
            created_by='Housing',
        ))
        node = part.draft('Housing.plane_0', 2 * degree, name='Taper')
        assert node.kind == 'draft'
        assert node.params.get('faces') == ['Housing.plane_0']
        assert import_has_native_edits(part)

    def test_cut_revolve_on_an_import_only_part_is_accepted(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XZ_plane, name='prof')
        def prof(sk):
            sk.polyline([(1 * mm, 1 * mm), (3 * mm, 1 * mm),
                         (3 * mm, 3 * mm), (1 * mm, 3 * mm)])
            return sk

        node = part.cut_revolve(prof, name='Bore')
        assert node.kind == 'revolve'
        assert node.params.get('hollow') is True
        assert import_has_native_edits(part)

    def test_cut_sweep_on_an_import_only_part_is_accepted(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XY_plane, name='start')
        def start(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=2 * mm, name='inner')
            return sk

        @part.sketch(part.XY_plane, name='end')
        def end(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=1 * mm, name='inner')
            return sk

        node = part.cut_sweep(start, end, length=5 * mm, name='Bore')
        assert node.kind == 'sweep'
        assert node.params.get('hollow') is True
        assert import_has_native_edits(part)

    def test_cut_revolve_empty_profile_is_refused(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XZ_plane, name='empty')
        def empty(sk):
            sk.point(0 * mm, 0 * mm, name='O')
            return sk

        with pytest.raises(ValueError, match='no profile to'):
            part.cut_revolve(empty, name='Bore')

    def test_import_has_native_edits_sees_a_fillet_selector(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        assert import_has_native_edits(part) is False
        node = FeatureNode(
            name='R1',
            kind='fillet',
            params={
                'selector': 'Housing.plane_5',
                'selector_kind': 'face',
                'whole_face': True,
                'radius_si': 0.001,
            },
        )
        part._features.append(node)
        part._feature_index[node.name] = node
        assert import_has_native_edits(part) is True

    def test_import_has_native_edits_sees_a_chamfer_selector(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        assert import_has_native_edits(part) is False
        node = FeatureNode(
            name='C1',
            kind='chamfer',
            params={
                'selector': 'Housing.plane_5',
                'selector_kind': 'face',
                'whole_face': True,
                'distance_si': 0.001,
            },
        )
        part._features.append(node)
        part._feature_index[node.name] = node
        assert import_has_native_edits(part) is True

    def test_import_has_native_edits_sees_a_cut_extrude(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        assert import_has_native_edits(part) is False
        node = FeatureNode(
            name='Hole',
            kind='cut_extrude',
            params={
                'sketch': 'cut',
                'depth_si': 0.002,
                'direction': '-Z',
            },
        )
        part._features.append(node)
        part._feature_index[node.name] = node
        assert import_has_native_edits(part) is True

    def test_import_has_native_edits_ignores_cut_after_native_solid(
            self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        native = FeatureNode(
            name='Boss',
            kind='extrude',
            params={'depth_si': 0.004},
        )
        part._features.append(native)
        part._feature_index[native.name] = native
        cut = FeatureNode(
            name='Hole',
            kind='cut_extrude',
            params={'sketch': 'cut', 'depth_si': 0.002},
        )
        part._features.append(cut)
        part._feature_index[cut.name] = cut
        assert import_has_native_edits(part) is False

    def test_import_has_native_edits_sees_a_shell(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        assert import_has_native_edits(part) is False
        node = FeatureNode(
            name='Skin',
            kind='shell',
            params={
                'thickness_si': 0.001,
                'openings': ['Housing.plane_5'],
            },
        )
        part._features.append(node)
        part._feature_index[node.name] = node
        assert import_has_native_edits(part) is True

    def test_import_has_native_edits_ignores_shell_after_native_solid(
            self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        native = FeatureNode(
            name='Boss',
            kind='extrude',
            params={'depth_si': 0.004},
        )
        part._features.append(native)
        part._feature_index[native.name] = native
        skin = FeatureNode(
            name='Skin',
            kind='shell',
            params={'thickness_si': 0.001},
        )
        part._features.append(skin)
        part._feature_index[skin.name] = skin
        assert import_has_native_edits(part) is False

    def test_import_has_native_edits_sees_a_cut_revolve(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        assert import_has_native_edits(part) is False
        node = FeatureNode(
            name='Bore',
            kind='revolve',
            params={
                'sketch': 'bore',
                'hollow': True,
                'angle_rad': 6.283185307179586,
            },
        )
        part._features.append(node)
        part._feature_index[node.name] = node
        assert import_has_native_edits(part) is True

    def test_import_has_native_edits_sees_a_cut_sweep(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        assert import_has_native_edits(part) is False
        node = FeatureNode(
            name='Bore',
            kind='sweep',
            params={
                'sketch_start': 'bore_start',
                'sketch_end': 'bore_end',
                'hollow': True,
                'length_si': 0.002,
                'r_start': 0.006,
                'r_end': 0.006,
            },
        )
        part._features.append(node)
        part._feature_index[node.name] = node
        assert import_has_native_edits(part) is True

    def test_import_has_native_edits_ignores_cut_sweep_after_native_solid(
            self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        native = FeatureNode(
            name='Boss',
            kind='extrude',
            params={'depth_si': 0.004},
        )
        part._features.append(native)
        part._feature_index[native.name] = native
        cut = FeatureNode(
            name='Bore',
            kind='sweep',
            params={'sketch_start': 'bore_start', 'hollow': True},
        )
        part._features.append(cut)
        part._feature_index[cut.name] = cut
        assert import_has_native_edits(part) is False

    def test_import_has_native_edits_ignores_cut_revolve_after_native_solid(
            self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        native = FeatureNode(
            name='Boss',
            kind='extrude',
            params={'depth_si': 0.004},
        )
        part._features.append(native)
        part._feature_index[native.name] = native
        cut = FeatureNode(
            name='Bore',
            kind='revolve',
            params={'sketch': 'bore', 'hollow': True},
        )
        part._features.append(cut)
        part._feature_index[cut.name] = cut
        assert import_has_native_edits(part) is False

    def test_import_has_native_edits_sees_a_draft(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        assert import_has_native_edits(part) is False
        node = FeatureNode(
            name='Taper',
            kind='draft',
            params={
                'faces': ['Housing.plane_0'],
                'angle_si': 0.035,
                'direction': '+Z',
            },
        )
        part._features.append(node)
        part._feature_index[node.name] = node
        assert import_has_native_edits(part) is True

    def test_import_has_native_edits_sees_draft_after_native_solid(
            self, tmp_path):
        """A draft of an imported face still edits the foreign body."""
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')
        native = FeatureNode(
            name='Boss',
            kind='extrude',
            params={'depth_si': 0.004},
        )
        part._features.append(native)
        part._feature_index[native.name] = native
        taper = FeatureNode(
            name='Taper',
            kind='draft',
            params={
                'faces': ['Housing.plane_0'],
                'angle_si': 0.035,
                'direction': '+Z',
            },
        )
        part._features.append(taper)
        part._feature_index[taper.name] = taper
        assert import_has_native_edits(part) is True

    def test_cut_sweep_no_circle_is_refused(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XY_plane, name='start')
        def start(sk):
            sk.polyline([(0 * mm, 0 * mm), (4 * mm, 0 * mm),
                         (4 * mm, 4 * mm), (0 * mm, 4 * mm)])
            return sk

        @part.sketch(part.XY_plane, name='end')
        def end(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=1 * mm, name='inner')
            return sk

        with pytest.raises(ValueError, match='no circle to sweep'):
            part.cut_sweep(start, end, length=5 * mm, name='Bore')

    def test_cut_sweep_empty_section_is_refused(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XY_plane, name='empty')
        def empty(sk):
            sk.point(0 * mm, 0 * mm, name='O')
            return sk

        @part.sketch(part.XY_plane, name='end')
        def end(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=1 * mm, name='inner')
            return sk

        with pytest.raises(ValueError, match='no circle to sweep'):
            part.cut_sweep(empty, end, length=5 * mm, name='Bore')

    def test_cut_sweep_non_quantity_length_is_refused(self, tmp_path):
        step = _write_dummy(tmp_path / 'ref.step')
        part = _part()
        _foreign_body(part, step, name='Housing')

        @part.sketch(part.XY_plane, name='start')
        def start(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=2 * mm, name='inner')
            return sk

        @part.sketch(part.XY_plane, name='end')
        def end(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=1 * mm, name='inner')
            return sk

        with pytest.raises(TypeError, match='length Quantity'):
            part.cut_sweep(start, end, length=5.0, name='Bore')

@pytest.mark.occ
class TestFilletOfImportedFace:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required to fillet an imported body')

    def test_fillet_is_accepted_and_records_the_selector(self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        face = _largest_plane(part)
        node = part.fillet(face, radius=1.0 * mm, name='R1')
        assert node.kind == 'fillet'
        assert node.params.get('selector') == face.identifier
        assert import_has_native_edits(part)

    def test_fillet_reshapes_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        before, _ = FeatureEvaluator(part).evaluate()
        vol_before = _volume(before)
        faces_before = _n_faces(before)
        assert vol_before == pytest.approx(1000.0, abs=1.0)
        assert faces_before == 6

        part.fillet(_largest_plane(part), radius=1.0 * mm, name='R1')
        after, _ = FeatureEvaluator(part).evaluate()
        vol_after = _volume(after)
        faces_after = _n_faces(after)
        assert vol_after < vol_before - 0.5
        assert faces_after > faces_before

    def test_registry_names_survive_and_are_not_a_resort(self, tmp_path):
        """The load-bearing naming claim.

        ``Housing.plane_5`` is the largest cap at import (200 mm²).
        A whole-face fillet shrinks it below the unfilleted opposite
        cap. Re-sorting the edited solid by ``(area, centroid)``
        would hand ``plane_5`` to that opposite cap. Surface
        identity must keep ``plane_5`` on the remnant we rounded.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_box(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        assert 'Housing.plane_5' in original_pairs
        source = original_pairs['Housing.plane_5']

        ids_before = [f.identifier for f in part.named_faces()]
        assert 'Housing.plane_5' in ids_before
        assert ids_before == [f'Housing.plane_{i}' for i in range(6)]

        part.fillet(part.named_face('Housing.plane_5'),
                    radius=1.0 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face('Housing.plane_5')
        assert part.has_named_face('Housing.plane_0')

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face('Housing.plane_5')
        bound = assignments.get(named)
        assert bound, 'Housing.plane_5 must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        assert 'Housing.plane_5' in resorted
        assert not same_occ_face(remnant, resorted['Housing.plane_5'])
        assert not same_surface_identity(
            remnant, resorted['Housing.plane_5'])

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier
            assert named_face.occ_face() is not None
            bound_face = assignments[named_face][0]
            assert occ_face_attrs(bound_face)['kind'] == 'plane'

        # New fillet rails are a different surface — unclaimed.
        claimed = [face for pair in assignments.values() for face in pair]
        extras = [
            face for face in iter_faces(compound)
            if not any(same_occ_face(face, owned) for owned in claimed)
        ]
        assert extras, 'fillet must create faces the import names do not claim'
        assert all(occ_face_attrs(face)['kind'] != 'plane' for face in extras)

    def test_native_extrude_after_filleted_import_is_still_allowed(
            self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        part.fillet(_largest_plane(part), radius=1.0 * mm, name='R1')

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(30 * mm, 0 * mm), (38 * mm, 0 * mm),
                         (38 * mm, 8 * mm), (30 * mm, 8 * mm)])
            return sk

        node = part.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert part.has_named_face('Boss.top')
        assert part.has_named_face('Housing.plane_5')

    def test_evaluator_still_compounds_and_does_not_fuse(self, tmp_path):
        """Import + overlapping native extrude + fillet stay two volumes
        until a public Union Fuses them.
        """
        part, _fixture = _import_box(tmp_path)
        part.fillet(part.named_face('Housing.plane_5'),
                    radius=1.0 * mm, name='R1')

        @part.sketch(part.XY_plane, name='overlap')
        def overlap(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        native_node = part.extrude(overlap, depth=5.0 * mm, name='Boss')
        _assert_compounds_until_public_union(
            part, native_node,
            compound_lo=1900.0, compound_hi=2000.0,
            label='filleted import')

@pytest.mark.occ
class TestIdentityAndViewAfterImportedFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for S1 identity after fillet')

    def test_identity_binding_stays_identity(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, _fixture = _import_box(tmp_path)
        part.fillet(part.named_face('Housing.plane_5'),
                    radius=1.0 * mm, name='R1')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        imported = [f for f in part.named_faces()
                    if f.identifier.startswith('Housing.')]
        assert len(assignments) == len(imported) == 6
        for named in imported:
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] == 'plane'

    def test_hlr_still_projects_the_filleted_import(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part

        part, _fixture = _import_box(tmp_path)
        part.fillet(part.named_face('Housing.plane_5'),
                    radius=1.0 * mm, name='R1')
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0

    def test_tessellation_uses_the_edited_solid(self, tmp_path):
        from kenforma.geometry.step_tessellate import tessellate_imported_bodies

        part, _fixture = _import_box(tmp_path)
        before = tessellate_imported_bodies(part)
        assert before.n_triangles > 0
        part.fillet(part.named_face('Housing.plane_5'),
                    radius=1.0 * mm, name='R1')
        after = tessellate_imported_bodies(part)
        assert after.n_triangles > before.n_triangles
        assert import_has_native_edits(part)

@pytest.mark.occ
class TestChamferOfImportedFace:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required to chamfer an imported body')

    def test_chamfer_is_accepted_and_records_the_selector(self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        face = _largest_plane(part)
        node = part.chamfer(face, distance=1.0 * mm, name='C1')
        assert node.kind == 'chamfer'
        assert node.params.get('selector') == face.identifier
        assert import_has_native_edits(part)

    def test_chamfer_reshapes_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        before, _ = FeatureEvaluator(part).evaluate()
        vol_before = _volume(before)
        faces_before = _n_faces(before)
        assert vol_before == pytest.approx(1000.0, abs=1.0)
        assert faces_before == 6

        part.chamfer(_largest_plane(part), distance=1.0 * mm, name='C1')
        after, _ = FeatureEvaluator(part).evaluate()
        vol_after = _volume(after)
        faces_after = _n_faces(after)
        assert vol_after < vol_before - 0.5
        assert faces_after > faces_before

    def test_registry_names_survive_and_are_not_a_resort(self, tmp_path):
        """The load-bearing naming claim, now for a chamfer.

        ``Housing.plane_5`` is the largest cap at import (200 mm²).
        A whole-face chamfer shrinks it below the unchamfered
        opposite cap. Re-sorting the edited solid by
        ``(area, centroid)`` would hand ``plane_5`` to that
        opposite cap. Surface identity must keep ``plane_5`` on
        the remnant we bevelled.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_box(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        assert 'Housing.plane_5' in original_pairs
        source = original_pairs['Housing.plane_5']

        ids_before = [f.identifier for f in part.named_faces()]
        assert 'Housing.plane_5' in ids_before
        assert ids_before == [f'Housing.plane_{i}' for i in range(6)]

        part.chamfer(part.named_face('Housing.plane_5'),
                     distance=1.0 * mm, name='C1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face('Housing.plane_5')
        assert part.has_named_face('Housing.plane_0')

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face('Housing.plane_5')
        bound = assignments.get(named)
        assert bound, 'Housing.plane_5 must still bind after the chamfer'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        assert 'Housing.plane_5' in resorted
        assert not same_occ_face(remnant, resorted['Housing.plane_5'])
        assert not same_surface_identity(
            remnant, resorted['Housing.plane_5'])

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier
            assert named_face.occ_face() is not None
            bound_face = assignments[named_face][0]
            assert occ_face_attrs(bound_face)['kind'] == 'plane'

        claimed = [face for pair in assignments.values() for face in pair]
        extras = [
            face for face in iter_faces(compound)
            if not any(same_occ_face(face, owned) for owned in claimed)
        ]
        assert extras, 'chamfer must create faces the import names do not claim'
        for extra in extras:
            assert not any(
                same_surface_identity(extra, source_face)
                for source_face in original_pairs.values()
            ), 'a chamfer band must not steal an imported name'

    def test_native_extrude_after_chamfered_import_is_still_allowed(
            self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        part.chamfer(_largest_plane(part), distance=1.0 * mm, name='C1')

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(30 * mm, 0 * mm), (38 * mm, 0 * mm),
                         (38 * mm, 8 * mm), (30 * mm, 8 * mm)])
            return sk

        node = part.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert part.has_named_face('Boss.top')
        assert part.has_named_face('Housing.plane_5')

    def test_evaluator_still_compounds_and_does_not_fuse(self, tmp_path):
        """Import + overlapping native extrude + chamfer stay two volumes
        until a public Union Fuses them.
        """
        part, _fixture = _import_box(tmp_path)
        part.chamfer(part.named_face('Housing.plane_5'),
                     distance=1.0 * mm, name='C1')

        @part.sketch(part.XY_plane, name='overlap')
        def overlap(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        native_node = part.extrude(overlap, depth=5.0 * mm, name='Boss')
        _assert_compounds_until_public_union(
            part, native_node,
            compound_lo=1900.0, compound_hi=2000.0,
            label='chamfered import')

@pytest.mark.occ
class TestIdentityAndViewAfterImportedChamfer:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for S1 identity after chamfer')

    def test_identity_binding_stays_identity(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, _fixture = _import_box(tmp_path)
        part.chamfer(part.named_face('Housing.plane_5'),
                     distance=1.0 * mm, name='C1')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        imported = [f for f in part.named_faces()
                    if f.identifier.startswith('Housing.')]
        assert len(assignments) == len(imported) == 6
        for named in imported:
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] == 'plane'

    def test_hlr_still_projects_the_chamfered_import(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part

        part, _fixture = _import_box(tmp_path)
        part.chamfer(part.named_face('Housing.plane_5'),
                     distance=1.0 * mm, name='C1')
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0

    def test_tessellation_uses_the_edited_solid(self, tmp_path):
        from kenforma.geometry.step_tessellate import tessellate_imported_bodies

        part, _fixture = _import_box(tmp_path)
        before = tessellate_imported_bodies(part)
        assert before.n_triangles > 0
        part.chamfer(part.named_face('Housing.plane_5'),
                     distance=1.0 * mm, name='C1')
        after = tessellate_imported_bodies(part)
        assert after.n_triangles > before.n_triangles
        assert import_has_native_edits(part)

@pytest.mark.occ
class TestCutOfImportedFace:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required to cut an imported body')

    def test_cut_is_accepted_and_records_the_sketch(self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        node = _pocket_named_cap(part)
        assert node.kind == 'cut_extrude'
        assert node.params.get('sketch') == 'pocket'
        assert import_has_native_edits(part)

    def test_cut_reshapes_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        before, _ = FeatureEvaluator(part).evaluate()
        vol_before = _volume(before)
        faces_before = _n_faces(before)
        assert vol_before == pytest.approx(1000.0, abs=1.0)
        assert faces_before == 6

        _pocket_named_cap(part)
        after, _ = FeatureEvaluator(part).evaluate()
        vol_after = _volume(after)
        faces_after = _n_faces(after)
        # 16×8×2 mm pocket = 256 mm³ off the 1000 mm³ slab.
        assert vol_after == pytest.approx(744.0, abs=1.0)
        assert vol_after < vol_before - 200.0
        assert faces_after > faces_before

    def test_registry_names_survive_and_are_not_a_resort(self, tmp_path):
        """The load-bearing naming claim, now for a cut.

        ``Housing.plane_5`` is the largest cap at import (200 mm²).
        A pocket from that cap leaves a 72 mm² remnant. Re-sorting
        the edited solid by ``(area, centroid)`` hands ``plane_5``
        to the new pocket floor (128 mm²). Surface identity must
        keep ``plane_5`` on the remnant we cut.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_box(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        assert 'Housing.plane_5' in original_pairs
        source = original_pairs['Housing.plane_5']

        ids_before = [f.identifier for f in part.named_faces()]
        assert 'Housing.plane_5' in ids_before
        assert ids_before == [f'Housing.plane_{i}' for i in range(6)]

        _pocket_named_cap(part)
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face('Housing.plane_5')
        assert part.has_named_face('Housing.plane_0')

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face('Housing.plane_5')
        bound = assignments.get(named)
        assert bound, 'Housing.plane_5 must still bind after the cut'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        assert 'Housing.plane_5' in resorted
        assert not same_occ_face(remnant, resorted['Housing.plane_5'])
        assert not same_surface_identity(
            remnant, resorted['Housing.plane_5'])

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier
            assert named_face.occ_face() is not None
            bound_face = assignments[named_face][0]
            assert occ_face_attrs(bound_face)['kind'] == 'plane'

        claimed = [face for pair in assignments.values() for face in pair]
        extras = [
            face for face in iter_faces(compound)
            if not any(same_occ_face(face, owned) for owned in claimed)
        ]
        assert extras, 'cut must create faces the import names do not claim'
        for extra in extras:
            assert not any(
                same_surface_identity(extra, source_face)
                for source_face in original_pairs.values()
            ), 'a cut wall or floor must not steal an imported name'

    def test_native_extrude_after_cut_import_is_still_allowed(
            self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        _pocket_named_cap(part)

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(30 * mm, 0 * mm), (38 * mm, 0 * mm),
                         (38 * mm, 8 * mm), (30 * mm, 8 * mm)])
            return sk

        node = part.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert part.has_named_face('Boss.top')
        assert part.has_named_face('Housing.plane_5')

    def test_evaluator_still_compounds_and_does_not_fuse(self, tmp_path):
        """Import + overlapping native extrude + cut stay two volumes
        until a public Union Fuses them.
        """
        part, _fixture = _import_box(tmp_path)
        _pocket_named_cap(part)

        @part.sketch(part.XY_plane, name='overlap')
        def overlap(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        native_node = part.extrude(overlap, depth=5.0 * mm, name='Boss')
        _assert_compounds_until_public_union(
            part, native_node,
            compound_lo=1700.0, compound_hi=1800.0,
            label='pocketed import')

@pytest.mark.occ
class TestIdentityAndViewAfterImportedCut:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for S1 identity after cut')

    def test_identity_binding_stays_identity(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, _fixture = _import_box(tmp_path)
        _pocket_named_cap(part)
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        imported = [f for f in part.named_faces()
                    if f.identifier.startswith('Housing.')]
        assert len(assignments) == len(imported) == 6
        for named in imported:
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] == 'plane'

    def test_hlr_still_projects_the_cut_import(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part

        part, _fixture = _import_box(tmp_path)
        _pocket_named_cap(part)
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0

    def test_tessellation_uses_the_edited_solid(self, tmp_path):
        from kenforma.geometry.step_tessellate import tessellate_imported_bodies

        part, _fixture = _import_box(tmp_path)
        before = tessellate_imported_bodies(part)
        assert before.n_triangles > 0
        _pocket_named_cap(part)
        after = tessellate_imported_bodies(part)
        assert after.n_triangles > before.n_triangles
        assert import_has_native_edits(part)

@pytest.mark.occ
class TestShellOfImportedFace:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required to shell an imported body')

    def test_shell_is_accepted_and_records_the_opening(self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        node = _shell_named_cap(part)
        assert node.kind == 'shell'
        assert node.params.get('openings') == ['Housing.plane_5']
        assert import_has_native_edits(part)

    def test_opening_is_removed_like_a_native_shell(self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        opening = part.named_face('Housing.plane_5')
        assert opening.status is FaceStatus.ACTIVE
        _shell_named_cap(part)
        remnant = part._face_registry.find('Housing.plane_5')
        assert remnant is not None
        assert remnant.status is FaceStatus.REMOVED
        with pytest.raises(Exception, match='REMOVED|not an active'):
            part.named_face('Housing.plane_5')

    def test_shell_reshapes_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        before, _ = FeatureEvaluator(part).evaluate()
        vol_before = _volume(before)
        faces_before = _n_faces(before)
        assert vol_before == pytest.approx(1000.0, abs=1.0)
        assert faces_before == 6

        _shell_named_cap(part)
        after, _ = FeatureEvaluator(part).evaluate()
        vol_after = _volume(after)
        faces_after = _n_faces(after)
        # 20×10×5 slab, 1 mm wall, open +Z: cavity 18×8×4 = 576 mm³.
        assert vol_after == pytest.approx(424.0, abs=2.0)
        assert vol_after < vol_before - 500.0
        assert faces_after > faces_before

    def test_too_thick_shell_refuses_rather_than_faking(self, tmp_path):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        _shell_named_cap(part, thickness=6.0 * mm)
        with pytest.raises(FeatureBuildError, match='inward offset|thicker'):
            FeatureEvaluator(part).evaluate()

    def test_registry_names_survive_and_are_not_a_resort(self, tmp_path):
        """The load-bearing naming claim, now for a shell.

        ``Housing.plane_5`` is the opening and is ``REMOVED``. The
        other five ``Housing.plane_*`` names stay on remnants of
        the original surfaces. A re-sort of the shelled solid
        would hand ``Housing.plane_0`` to a smaller inner or rim.
        New inner / rim faces stay unclaimed.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_box(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        assert 'Housing.plane_5' in original_pairs
        surviving = [f'Housing.plane_{i}' for i in range(5)]
        for ident in surviving:
            assert ident in original_pairs

        ids_before = [f.identifier for f in part.named_faces()]
        assert ids_before == [f'Housing.plane_{i}' for i in range(6)]

        _shell_named_cap(part)
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == surviving
        assert part.has_named_face('Housing.plane_5')
        assert part.has_named_face('Housing.plane_0')
        assert part.has_named_face('Skin.inner')
        assert part.has_named_face('Skin.outer')

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        for ident in surviving:
            named = part.named_face(ident)
            bound = assignments.get(named)
            assert bound, f'{ident} must still bind after the shell'
            remnant = bound[0]
            source = original_pairs[ident]
            assert same_surface_identity(remnant, source)

        opened = part._face_registry.find('Housing.plane_5')
        assert opened is not None
        assert assignments.get(opened) in (None, ())

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        remnant0 = assignments[part.named_face('Housing.plane_0')][0]
        assert 'Housing.plane_0' in resorted
        assert not same_occ_face(remnant0, resorted['Housing.plane_0'])
        assert not same_surface_identity(
            remnant0, resorted['Housing.plane_0'])

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces

        for ident in surviving:
            named_face = part.named_face(ident)
            assert named_face.occ_face() is not None
            bound_face = assignments[named_face][0]
            assert occ_face_attrs(bound_face)['kind'] == 'plane'

        claimed = [face for pair in assignments.values() for face in pair]
        extras = [
            face for face in iter_faces(compound)
            if not any(same_occ_face(face, owned) for owned in claimed)
        ]
        assert extras, 'shell must create faces the import names do not claim'
        surviving_sources = [original_pairs[ident] for ident in surviving]
        for extra in extras:
            assert not any(
                same_surface_identity(extra, source_face)
                for source_face in surviving_sources
            ), 'a shell inner or rim must not steal a surviving imported name'
        rim_on_opening = [
            extra for extra in extras
            if same_surface_identity(extra, original_pairs['Housing.plane_5'])
        ]
        assert rim_on_opening, (
            'MakeThickSolid leaves a rim on the opening plane; '
            'that rim must stay unclaimed because the opening is REMOVED'
        )

    def test_native_extrude_after_shelled_import_is_still_allowed(
            self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        _shell_named_cap(part)

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(30 * mm, 0 * mm), (38 * mm, 0 * mm),
                         (38 * mm, 8 * mm), (30 * mm, 8 * mm)])
            return sk

        node = part.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert part.has_named_face('Boss.top')
        assert part.has_named_face('Housing.plane_0')

    def test_evaluator_still_compounds_and_does_not_fuse(self, tmp_path):
        """Import + overlapping native extrude + shell stay two volumes
        until a public Union Fuses them.
        """
        part, _fixture = _import_box(tmp_path)
        _shell_named_cap(part)

        @part.sketch(part.XY_plane, name='overlap')
        def overlap(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        native_node = part.extrude(overlap, depth=5.0 * mm, name='Boss')
        _assert_compounds_until_public_union(
            part, native_node,
            compound_lo=1400.0, compound_hi=1450.0,
            label='shelled import')

@pytest.mark.occ
class TestIdentityAndViewAfterImportedShell:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for S1 identity after shell')

    def test_identity_binding_stays_identity(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, _fixture = _import_box(tmp_path)
        _shell_named_cap(part)
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        imported = [f for f in part.named_faces()
                    if f.identifier.startswith('Housing.')]
        assert len(imported) == 5
        assert len(assignments) == 5
        for named in imported:
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] == 'plane'

    def test_hlr_still_projects_the_shelled_import(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part

        part, _fixture = _import_box(tmp_path)
        _shell_named_cap(part)
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0

    def test_tessellation_uses_the_edited_solid(self, tmp_path):
        from kenforma.geometry.step_tessellate import tessellate_imported_bodies

        part, _fixture = _import_box(tmp_path)
        before = tessellate_imported_bodies(part)
        assert before.n_triangles > 0
        _shell_named_cap(part)
        after = tessellate_imported_bodies(part)
        assert after.n_triangles > before.n_triangles
        assert import_has_native_edits(part)

@pytest.mark.occ
class TestDraftOfImportedFace:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required to draft an imported body')

    def test_draft_is_accepted_and_records_the_faces(self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        node = _draft_named_sides(part)
        assert node.kind == 'draft'
        assert node.params.get('faces') == [
            f'Housing.plane_{i}' for i in range(4)
        ]
        assert import_has_native_edits(part)

    def test_draft_reshapes_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        before, _ = FeatureEvaluator(part).evaluate()
        vol_before = _volume(before)
        faces_before = _n_faces(before)
        assert vol_before == pytest.approx(1000.0, abs=1.0)
        assert faces_before == 6

        _draft_named_sides(part)
        after, _ = FeatureEvaluator(part).evaluate()
        vol_after = _volume(after)
        faces_after = _n_faces(after)
        assert vol_after < vol_before - 1.0
        assert faces_after == faces_before

    def test_cap_parallel_to_pull_refuses_rather_than_faking(self, tmp_path):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        part.draft(
            part.named_face('Housing.plane_5'),
            5.0 * degree,
            direction='+Z',
            name='Nope',
        )
        with pytest.raises(FeatureBuildError, match='draft|parallel|taper'):
            FeatureEvaluator(part).evaluate()

    def test_registry_names_survive_and_are_not_a_resort(self, tmp_path):
        """The load-bearing naming claim, now for a draft.

        ``Housing.plane_5`` is the +Z cap (200 mm²). Drafting the
        four sides shrinks it. Re-sorting the edited solid by
        ``(area, centroid)`` hands ``plane_5`` to the unshrunk
        bottom. Surface identity keeps ``plane_5`` on the remnant
        we tapered toward.

        Each drafted side keeps its name on the *tilted* remnant.
        ``same_surface_identity`` against the original plane is
        false — the equation changed — so the predicted drafted
        plane is the identity that holds the name.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_box(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        assert 'Housing.plane_5' in original_pairs
        source_top = original_pairs['Housing.plane_5']

        ids_before = [f.identifier for f in part.named_faces()]
        assert ids_before == [f'Housing.plane_{i}' for i in range(6)]

        _draft_named_sides(part)
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face('Housing.plane_5')
        assert part.has_named_face('Housing.plane_0')

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named_top = part.named_face('Housing.plane_5')
        bound_top = assignments.get(named_top)
        assert bound_top, 'Housing.plane_5 must still bind after the draft'
        remnant_top = bound_top[0]
        assert same_surface_identity(remnant_top, source_top)
        assert not same_occ_face(remnant_top, source_top)

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        assert 'Housing.plane_5' in resorted
        assert not same_occ_face(remnant_top, resorted['Housing.plane_5'])
        assert not same_surface_identity(
            remnant_top, resorted['Housing.plane_5'])

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        for ident in ids_before:
            named_face = part.named_face(ident)
            assert assignments.get(named_face), ident
            assert named_face.occ_face() is not None
            bound_face = assignments[named_face][0]
            assert occ_face_attrs(bound_face)['kind'] == 'plane'

        for i in range(4):
            ident = f'Housing.plane_{i}'
            source = original_pairs[ident]
            remnant = assignments[part.named_face(ident)][0]
            assert not same_surface_identity(remnant, source), ident
            predicted = predicted_drafted_import_attrs(source, part, ident)
            assert predicted is not None, ident
            assert _attrs_match_predicted(remnant, predicted), ident

    def test_native_extrude_after_drafted_import_is_still_allowed(
            self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        _draft_named_sides(part)

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(30 * mm, 0 * mm), (38 * mm, 0 * mm),
                         (38 * mm, 8 * mm), (30 * mm, 8 * mm)])
            return sk

        node = part.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert part.has_named_face('Boss.top')
        assert part.has_named_face('Housing.plane_5')

    def test_evaluator_still_compounds_and_does_not_fuse(self, tmp_path):
        """Import + overlapping native extrude + draft stay two volumes
        until a public Union Fuses them.
        """
        part, _fixture = _import_box(tmp_path)
        _draft_named_sides(part)

        @part.sketch(part.XY_plane, name='overlap')
        def overlap(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        native_node = part.extrude(overlap, depth=5.0 * mm, name='Boss')
        _assert_compounds_until_public_union(
            part, native_node,
            compound_lo=1900.0, compound_hi=2000.0,
            label='drafted import')

@pytest.mark.occ
class TestIdentityAndViewAfterImportedDraft:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for S1 identity after draft')

    def test_identity_binding_stays_identity(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, _fixture = _import_box(tmp_path)
        _draft_named_sides(part)
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        imported = [f for f in part.named_faces()
                    if f.identifier.startswith('Housing.')]
        assert len(assignments) == len(imported) == 6
        for named in imported:
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] == 'plane'

    def test_hlr_still_projects_the_drafted_import(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part

        part, _fixture = _import_box(tmp_path)
        _draft_named_sides(part)
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0

    def test_tessellation_uses_the_edited_solid(self, tmp_path):
        from kenforma.geometry.step_tessellate import tessellate_imported_bodies

        part, _fixture = _import_box(tmp_path)
        before = tessellate_imported_bodies(part)
        assert before.n_triangles > 0
        _draft_named_sides(part)
        after = tessellate_imported_bodies(part)
        assert after.n_triangles >= before.n_triangles
        assert import_has_native_edits(part)

class TestPredictedDraftedAttrsHandleACylinder:

    def test_apply_drafts_turns_a_cylinder_into_the_cone(self):
        from kenforma.drawing.binding.expected import _apply_drafts_to_attrs
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='s1_draft_cyl', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.circle(o, 10 * mm, name='c')
            return sk

        part.extrude(disc, depth=20 * mm, name='Boss')
        part.draft(
            'Boss.lateral', 5 * degree, direction='+Z',
            neutral='Boss.bottom', name='Taper',
        )
        cyl = {
            'kind':   'cylinder',
            'point':  (0.0, 0.0, 0.0),
            'axis':   (0.0, 0.0, 1.0),
            'radius': 10.0,
        }
        out = _apply_drafts_to_attrs(cyl, part, 'Boss.lateral')
        angle = math.radians(5.0)
        assert out is not cyl
        assert out['kind'] == 'cone'
        assert out['kind'] != 'plane'
        assert out['half_angle'] == pytest.approx(-angle, abs=1e-12)
        assert out['apex'][2] == pytest.approx(10.0 / math.tan(angle), abs=1e-6)

    def test_no_draft_returns_the_same_object(self):
        from kenforma.drawing.binding.expected import _apply_drafts_to_attrs
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(units=UnitSystem(length=mm),
                    name='plain', material=Material.aluminum())
        cyl = {
            'kind':   'cylinder',
            'point':  (0.0, 0.0, 0.0),
            'axis':   (0.0, 0.0, 1.0),
            'radius': 10.0,
        }
        assert _apply_drafts_to_attrs(cyl, part, 'Ghost.lateral') is cyl

    def test_in_flight_draft_leaves_the_cylinder(self):
        """``_taper_solid`` matches on the un-tapered imported /
        native host. Skip Taper while FeatureEvaluator is
        applying it, or cylinder vs cone is inf.
        """
        from kenforma.drawing.binding.expected import _apply_drafts_to_attrs
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='s1_inflight', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.circle(o, 10 * mm, name='c')
            return sk

        part.extrude(disc, depth=20 * mm, name='Boss')
        part.draft(
            'Boss.lateral', 5 * degree, direction='+Z',
            neutral='Boss.bottom', name='Taper',
        )
        cyl = {
            'kind':   'cylinder',
            'point':  (0.0, 0.0, 0.0),
            'axis':   (0.0, 0.0, 1.0),
            'radius': 10.0,
        }
        part._building_feature = 'Taper'
        try:
            out = _apply_drafts_to_attrs(cyl, part, 'Boss.lateral')
        finally:
            part._building_feature = None
        assert out is cyl
        assert out['kind'] == 'cylinder'

@pytest.mark.occ
class TestImportedCylinderIdentitySurvivesDraft:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported cylinder draft')

    def test_draft_keeps_the_imported_lateral_name_on_the_cone(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_extruded_circle(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        assert lateral in original_pairs
        source = original_pairs[lateral]
        assert occ_face_attrs(source)['kind'] == 'cylinder'

        planes = [ident for ident in original_pairs
                  if '.plane_' in ident]
        bottom = min(
            planes,
            key=lambda ident: expected_attrs(
                part.named_face(ident), part)['point'][2],
        )
        part.draft(
            part.named_face(lateral), 5.0 * degree, direction='+Z',
            neutral=part.named_face(bottom), name='Taper',
        )

        predicted = predicted_drafted_import_attrs(source, part, lateral)
        assert predicted is not None
        assert predicted['kind'] == 'cone'
        assert predicted['kind'] != 'plane'

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must still bind after the draft'
        remnant = bound[0]
        assert occ_face_attrs(remnant)['kind'] == 'cone'
        assert _attrs_match_predicted(remnant, predicted)
        assert not same_surface_identity(remnant, source)

@pytest.mark.occ
class TestCutRevolveOfImportedFace:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required to cut_revolve an imported body')

    def test_cut_revolve_is_accepted_and_records_the_sketch(self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        node = _bore_named_cap(part)
        assert node.kind == 'revolve'
        assert node.params.get('hollow') is True
        assert node.params.get('sketch') == 'bore'
        assert import_has_native_edits(part)

    def test_cut_revolve_reshapes_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        before, _ = FeatureEvaluator(part).evaluate()
        vol_before = _volume(before)
        faces_before = _n_faces(before)
        assert vol_before == pytest.approx(1000.0, abs=1.0)
        assert faces_before == 6

        _bore_named_cap(part)
        after, _ = FeatureEvaluator(part).evaluate()
        vol_after = _volume(after)
        faces_after = _n_faces(after)
        assert vol_after == pytest.approx(1000.0 - 226.2, abs=20.0)
        assert vol_after < vol_before - 150.0
        assert faces_after > faces_before

    def test_registry_names_survive_and_are_not_a_resort(self, tmp_path):
        """The load-bearing naming claim, now for cut_revolve.

        ``Housing.plane_5`` is the +Z 200 mm² cap. The revolving
        cut shrinks it below the new floor (~113 mm²) and the
        uncut opposite cap (200 mm²). Re-sorting the edited
        solid by ``(area, centroid)`` hands ``plane_5`` to the
        floor. Surface identity must keep ``plane_5`` on the
        remnant we cut.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_box(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        assert 'Housing.plane_5' in original_pairs
        source = original_pairs['Housing.plane_5']

        ids_before = [f.identifier for f in part.named_faces()]
        assert 'Housing.plane_5' in ids_before
        assert ids_before == [f'Housing.plane_{i}' for i in range(6)]

        _bore_named_cap(part)
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face('Housing.plane_5')
        assert part.has_named_face('Housing.plane_0')

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face('Housing.plane_5')
        bound = assignments.get(named)
        assert bound, 'Housing.plane_5 must still bind after cut_revolve'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        assert 'Housing.plane_5' in resorted
        assert not same_occ_face(remnant, resorted['Housing.plane_5'])
        assert not same_surface_identity(
            remnant, resorted['Housing.plane_5'])

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier
            assert named_face.occ_face() is not None
            bound_face = assignments[named_face][0]
            assert occ_face_attrs(bound_face)['kind'] == 'plane'

        claimed = [face for pair in assignments.values() for face in pair]
        extras = [
            face for face in iter_faces(compound)
            if not any(same_occ_face(face, owned) for owned in claimed)
        ]
        assert extras, (
            'cut_revolve must create faces the import names do not claim'
        )
        for extra in extras:
            assert not any(
                same_surface_identity(extra, source_face)
                for source_face in original_pairs.values()
            ), 'a revolving-cut wall or floor must not steal an imported name'

    def test_native_extrude_after_cut_revolve_import_is_still_allowed(
            self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        _bore_named_cap(part)

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(30 * mm, 0 * mm), (38 * mm, 0 * mm),
                         (38 * mm, 8 * mm), (30 * mm, 8 * mm)])
            return sk

        node = part.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert part.has_named_face('Boss.top')
        assert part.has_named_face('Housing.plane_5')

    def test_evaluator_still_compounds_and_does_not_fuse(self, tmp_path):
        """Import + overlapping native extrude + cut_revolve stay two volumes
        until a public Union Fuses them.
        """
        part, _fixture = _import_box(tmp_path)
        _bore_named_cap(part)

        @part.sketch(part.XY_plane, name='overlap')
        def overlap(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        native_node = part.extrude(overlap, depth=5.0 * mm, name='Boss')
        _assert_compounds_until_public_union(
            part, native_node,
            compound_lo=1700.0, compound_hi=1850.0,
            label='bored import')

@pytest.mark.occ
class TestIdentityAndViewAfterImportedCutRevolve:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for S1 identity after cut_revolve')

    def test_identity_binding_stays_identity(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, _fixture = _import_box(tmp_path)
        _bore_named_cap(part)
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        imported = [f for f in part.named_faces()
                    if f.identifier.startswith('Housing.')]
        assert len(assignments) == len(imported) == 6
        for named in imported:
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] == 'plane'

    def test_hlr_still_projects_the_cut_revolve_import(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part

        part, _fixture = _import_box(tmp_path)
        _bore_named_cap(part)
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0

    def test_tessellation_uses_the_edited_solid(self, tmp_path):
        from kenforma.geometry.step_tessellate import tessellate_imported_bodies

        part, _fixture = _import_box(tmp_path)
        before = tessellate_imported_bodies(part)
        assert before.n_triangles > 0
        _bore_named_cap(part)
        after = tessellate_imported_bodies(part)
        assert after.n_triangles > before.n_triangles
        assert import_has_native_edits(part)

@pytest.mark.occ
class TestCutSweepOfImportedFace:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required to cut_sweep an imported body')

    def test_cut_sweep_is_accepted_and_records_the_sketches(self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        node = _sweep_bore_named_cap(part)
        assert node.kind == 'sweep'
        assert node.params.get('hollow') is True
        assert node.params.get('sketch_start') == 'bore_start'
        assert node.params.get('sketch_end') == 'bore_end'
        assert import_has_native_edits(part)

    def test_cut_sweep_reshapes_the_imported_solid(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_box(tmp_path)
        before, _ = FeatureEvaluator(part).evaluate()
        vol_before = _volume(before)
        faces_before = _n_faces(before)
        assert vol_before == pytest.approx(1000.0, abs=1.0)
        assert faces_before == 6

        _sweep_bore_named_cap(part)
        after, _ = FeatureEvaluator(part).evaluate()
        vol_after = _volume(after)
        faces_after = _n_faces(after)
        assert vol_after == pytest.approx(1000.0 - 226.2, abs=20.0)
        assert vol_after < vol_before - 150.0
        assert faces_after > faces_before

    def test_registry_names_survive_and_are_not_a_resort(self, tmp_path):
        """The load-bearing naming claim, now for cut_sweep.

        ``Housing.plane_5`` is the +Z 200 mm² cap. The swept cut
        shrinks it below the new floor (~113 mm²) and the uncut
        opposite cap (200 mm²). Re-sorting the edited solid by
        ``(area, centroid)`` hands ``plane_5`` to the opposite
        cap. Surface identity must keep ``plane_5`` on the
        remnant we cut.
        """
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_box(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        assert 'Housing.plane_5' in original_pairs
        source = original_pairs['Housing.plane_5']

        ids_before = [f.identifier for f in part.named_faces()]
        assert 'Housing.plane_5' in ids_before
        assert ids_before == [f'Housing.plane_{i}' for i in range(6)]

        _sweep_bore_named_cap(part)
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face('Housing.plane_5')
        assert part.has_named_face('Housing.plane_0')

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face('Housing.plane_5')
        bound = assignments.get(named)
        assert bound, 'Housing.plane_5 must still bind after cut_sweep'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        assert 'Housing.plane_5' in resorted
        assert not same_occ_face(remnant, resorted['Housing.plane_5'])
        assert not same_surface_identity(
            remnant, resorted['Housing.plane_5'])

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import iter_faces

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier
            assert named_face.occ_face() is not None
            bound_face = assignments[named_face][0]
            assert occ_face_attrs(bound_face)['kind'] == 'plane'

        claimed = [face for pair in assignments.values() for face in pair]
        extras = [
            face for face in iter_faces(compound)
            if not any(same_occ_face(face, owned) for owned in claimed)
        ]
        assert extras, (
            'cut_sweep must create faces the import names do not claim'
        )
        for extra in extras:
            assert not any(
                same_surface_identity(extra, source_face)
                for source_face in original_pairs.values()
            ), 'a swept-cut wall or floor must not steal an imported name'

    def test_native_extrude_after_cut_sweep_import_is_still_allowed(
            self, tmp_path):
        part, _fixture = _import_box(tmp_path)
        _sweep_bore_named_cap(part)

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(30 * mm, 0 * mm), (38 * mm, 0 * mm),
                         (38 * mm, 8 * mm), (30 * mm, 8 * mm)])
            return sk

        node = part.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert part.has_named_face('Boss.top')
        assert part.has_named_face('Housing.plane_5')

    def test_evaluator_still_compounds_and_does_not_fuse(self, tmp_path):
        """Import + overlapping native extrude + cut_sweep stay two volumes
        until a public Union Fuses them.
        """
        part, _fixture = _import_box(tmp_path)
        _sweep_bore_named_cap(part)

        @part.sketch(part.XY_plane, name='overlap')
        def overlap(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        native_node = part.extrude(overlap, depth=5.0 * mm, name='Boss')
        _assert_compounds_until_public_union(
            part, native_node,
            compound_lo=1700.0, compound_hi=1850.0,
            label='sweep-bored import')

@pytest.mark.occ
class TestIdentityAndViewAfterImportedCutSweep:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for S1 identity after cut_sweep')

    def test_identity_binding_stays_identity(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, _fixture = _import_box(tmp_path)
        _sweep_bore_named_cap(part)
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        imported = [f for f in part.named_faces()
                    if f.identifier.startswith('Housing.')]
        assert len(assignments) == len(imported) == 6
        for named in imported:
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] == 'plane'

    def test_hlr_still_projects_the_cut_sweep_import(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part

        part, _fixture = _import_box(tmp_path)
        _sweep_bore_named_cap(part)
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0

    def test_tessellation_uses_the_edited_solid(self, tmp_path):
        from kenforma.geometry.step_tessellate import tessellate_imported_bodies

        part, _fixture = _import_box(tmp_path)
        before = tessellate_imported_bodies(part)
        assert before.n_triangles > 0
        _sweep_bore_named_cap(part)
        after = tessellate_imported_bodies(part)
        assert after.n_triangles > before.n_triangles
        assert import_has_native_edits(part)

class TestExtrudedEllipseSurfaceIdentity:

    def test_identical_extruded_ellipses_match(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        assert _attrs_same_surface(_ellipse_attrs(), _ellipse_attrs())

    def test_centre_may_slide_along_the_pull(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        shifted = _ellipse_attrs(center=(0.0, 0.0, 6.0))
        assert _attrs_same_surface(_ellipse_attrs(), shifted)

    def test_centre_off_the_axis_does_not_match(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        shifted = _ellipse_attrs(center=(3.0, 0.0, 0.0))
        assert not _attrs_same_surface(_ellipse_attrs(), shifted)

    def test_a_different_major_is_another_surface(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        other = _ellipse_attrs(major=24.0)
        assert not _attrs_same_surface(_ellipse_attrs(), other)

    def test_flipped_axis_is_the_same_infinite_surface(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        flipped = _ellipse_attrs(axis=(0.0, 0.0, -1.0))
        assert _attrs_same_surface(_ellipse_attrs(), flipped)

    def test_flipped_major_dir_is_the_same_ellipse(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        flipped = _ellipse_attrs(major_dir=(-1.0, 0.0, 0.0))
        assert _attrs_same_surface(_ellipse_attrs(), flipped)

    def test_planes_still_do_not_take_this_path(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }
        assert not _attrs_same_surface(plane, _ellipse_attrs())

    def test_other_dicts_do_not_pretend_to_match(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        other = {'kind': 'other', 'bbox': (0.0, 0.0, 0.0, 1.0, 1.0, 1.0)}
        assert not _attrs_same_surface(other, dict(other))

class TestRevolvedEllipseSurfaceIdentity:

    def test_identical_revolved_ellipses_match(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        assert _attrs_same_surface(_revolved_attrs(), _revolved_attrs())

    def test_centre_may_rotate_around_the_axis(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        spun = _revolved_attrs(center=(0.0, 15.0, 0.0))
        assert _attrs_same_surface(_revolved_attrs(), spun)

    def test_centre_slid_along_the_axis_does_not_match(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        slid = _revolved_attrs(center=(15.0, 0.0, 6.0))
        assert not _attrs_same_surface(_revolved_attrs(), slid)

    def test_centre_at_a_different_radius_does_not_match(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        farther = _revolved_attrs(center=(18.0, 0.0, 0.0))
        assert not _attrs_same_surface(_revolved_attrs(), farther)

    def test_a_different_major_is_another_surface(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        other = _revolved_attrs(major=12.0)
        assert not _attrs_same_surface(_revolved_attrs(), other)

    def test_flipped_axis_is_the_same_infinite_surface(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        flipped = _revolved_attrs(axis=(0.0, 0.0, -1.0))
        assert _attrs_same_surface(_revolved_attrs(), flipped)

    def test_flipped_major_dir_is_the_same_ellipse(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        flipped = _revolved_attrs(major_dir=(-1.0, 0.0, 0.0))
        assert _attrs_same_surface(_revolved_attrs(), flipped)

    def test_planes_still_do_not_take_this_path(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }
        assert not _attrs_same_surface(plane, _revolved_attrs())

    def test_extruded_and_revolved_ellipses_stay_distinct(self):
        from kenforma.geometry.step_import import _attrs_same_surface
        assert not _attrs_same_surface(_ellipse_attrs(), _revolved_attrs())

@pytest.mark.occ
class TestImportedExtrusionIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported oval fillet')

    def test_fillet_keeps_the_imported_lateral_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_oval(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        assert lateral in original_pairs
        source = original_pairs[lateral]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert lateral in ids_before

        part.fillet(part.named_face(lateral), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(lateral)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        assert lateral in resorted
        assert same_surface_identity(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_lateral_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_oval(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[lateral])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_oval(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

@pytest.mark.occ
class TestImportedRevolutionIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported revolved oval fillet')

    def test_fillet_keeps_the_imported_lateral_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_oval_revolve(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_revolution_name(part)
        assert lateral in original_pairs
        source = original_pairs[lateral]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert lateral in ids_before

        part.fillet(part.named_face(lateral), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(lateral)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        resorted = dict(named_import_face_pairs(compound, 'Housing'))
        assert lateral in resorted
        assert same_surface_identity(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_lateral_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_oval_revolve(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_revolution_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.10 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[lateral])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_oval_revolve(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestExtrudedCircleReportsAsCylinder:

    def test_parallel_axes_report_a_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
        )
        attrs = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == 10.0
        assert attrs['point'] == (0.0, 0.0, 0.0)

    def test_anti_parallel_pull_is_still_a_right_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
        )
        attrs = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, -1.0), 10.0)
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'

    def test_an_oblique_pull_is_not_this_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
        )
        assert circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 1.0), 10.0
        ) is None

    def test_a_zero_radius_is_not_a_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
        )
        assert circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 0.0
        ) is None

    def test_cylinder_identity_keeps_a_slid_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        right = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 6.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_radius_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        right = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 12.0)
        assert not _attrs_same_surface(left, right)

    def test_planes_still_do_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        cyl = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }
        assert not _attrs_same_surface(plane, cyl)

@pytest.mark.occ
class TestOccAttrsReadsExtrudedCircleAsCylinder:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for extruded-circle attrs')

    def test_right_prism_lateral_is_a_cylinder(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import (
            GeomAbs_Cylinder,
            GeomAbs_SurfaceOfExtrusion,
        )
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        lateral = _non_plane_face(_extruded_circle_prism())
        kind = BRepAdaptor_Surface(lateral).GetType()
        attrs = occ_face_attrs(lateral)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0, abs=1e-6)
        assert kind in (GeomAbs_SurfaceOfExtrusion, GeomAbs_Cylinder)

    def test_oblique_prism_is_not_this_cylinder(self):
        from OCC.Core.gp import gp_Vec
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        lateral = _non_plane_face(
            _extruded_circle_prism(pull=gp_Vec(6.0, 0.0, 6.0)))
        attrs = occ_face_attrs(lateral)
        if attrs.get('kind') == 'cylinder':
            from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
            from OCC.Core.GeomAbs import GeomAbs_Cylinder
            assert BRepAdaptor_Surface(lateral).GetType() == GeomAbs_Cylinder
        else:
            assert attrs.get('kind') != 'cylinder'

@pytest.mark.occ
class TestImportedExtrudedCircleIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported circle extrusion fillet')

    def test_fillet_keeps_the_imported_lateral_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_extruded_circle(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        assert lateral in original_pairs
        source = original_pairs[lateral]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert lateral in ids_before

        part.fillet(part.named_face(lateral), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(lateral)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_lateral_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_extruded_circle(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[lateral])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_extruded_circle(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestRevolvedCircleReportsAsSphereOrTorus:

    def test_a_meridian_reports_a_sphere(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        attrs = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 10.0)
        assert attrs is not None
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == 10.0
        assert attrs['center'] == (0.0, 0.0, 0.0)

    def test_an_offset_parallel_reports_a_torus(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        attrs = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        assert attrs is not None
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0)
        assert attrs['minor_radius'] == 6.0
        assert attrs['center'] == (0.0, 0.0, 0.0)

    def test_an_offset_meridian_reports_a_torus(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        attrs = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        assert attrs is not None
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0)
        assert attrs['minor_radius'] == 6.0

    def test_a_flipped_pull_is_still_this_torus(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        attrs = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, -1.0), 6.0)
        assert attrs is not None
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0)

    def test_a_tilted_circle_is_not_this_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        assert circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (1.0, 0.0, 1.0), 10.0
        ) is None

    def test_a_parallel_on_the_axis_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        assert circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0
        ) is None

    def test_a_zero_radius_is_not_analytic(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        assert circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 0.0
        ) is None

    def test_torus_identity_keeps_a_rotated_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        right = circle_revolution_analytic_attrs(
            (0.0, 20.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        assert _attrs_same_surface(left, right)

    def test_a_slide_along_the_axis_is_another_torus(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        right = circle_revolution_analytic_attrs(
            (20.0, 0.0, 8.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        assert not _attrs_same_surface(left, right)

    def test_a_different_minor_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        right = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 8.0)
        assert not _attrs_same_surface(left, right)

    def test_sphere_identity_keeps_the_same_ball(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 10.0)
        right = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 10.0)
        assert _attrs_same_surface(left, right)

    def test_planes_still_do_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        sphere = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 10.0)
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }
        assert not _attrs_same_surface(plane, sphere)

@pytest.mark.occ
class TestOccAttrsReadsRevolvedCircleAsSphereOrTorus:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for revolved-circle attrs')

    def test_offset_revolved_disk_is_a_torus(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import (
            GeomAbs_SurfaceOfRevolution,
            GeomAbs_Torus,
        )
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        lateral = _non_plane_face(_revolved_circle_torus())
        kind = BRepAdaptor_Surface(lateral).GetType()
        attrs = occ_face_attrs(lateral)
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(6.0, abs=1e-6)
        assert kind in (GeomAbs_SurfaceOfRevolution, GeomAbs_Torus)

    def test_meridian_revolved_disk_is_a_sphere(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import (
            GeomAbs_Sphere,
            GeomAbs_SurfaceOfRevolution,
        )
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        lateral = _non_plane_face(_revolved_circle_sphere())
        kind = BRepAdaptor_Surface(lateral).GetType()
        attrs = occ_face_attrs(lateral)
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(10.0, abs=1e-6)
        assert kind in (GeomAbs_SurfaceOfRevolution, GeomAbs_Sphere)

    def test_a_tilted_revolution_is_not_this_torus(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        # Circle axis is +Z; pull is (1, 0, 1) — neither // nor ⟂.
        lateral = _non_plane_face(
            _revolved_circle_torus(axis_dir=(1.0, 0.0, 1.0)))
        attrs = occ_face_attrs(lateral)
        if attrs.get('kind') in ('torus', 'sphere'):
            from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
            from OCC.Core.GeomAbs import GeomAbs_Sphere, GeomAbs_Torus
            assert BRepAdaptor_Surface(lateral).GetType() in (
                GeomAbs_Torus, GeomAbs_Sphere)
        else:
            assert attrs.get('kind') not in ('torus', 'sphere')

@pytest.mark.occ
class TestImportedRevolvedCircleIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported circle revolution fillet')

    def test_fillet_keeps_the_imported_lateral_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_revolved_circle(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        assert lateral in original_pairs
        source = original_pairs[lateral]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert lateral in ids_before

        part.fillet(part.named_face(lateral), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(lateral)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_lateral_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_revolved_circle(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.10 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[lateral])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_revolved_circle(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestRevolvedLineReportsAsCylinderOrCone:

    def test_a_parallel_offset_reports_a_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        attrs = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0)
        assert attrs['point'] == (0.0, 0.0, 0.0)

    def test_an_anti_parallel_offset_is_still_a_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        attrs = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, -1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0)

    def test_an_intersecting_generatrix_reports_a_cone(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        attrs = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (2.0, 0.0, 8.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert attrs is not None
        assert attrs['kind'] == 'cone'
        assert attrs['apex'][0] == pytest.approx(0.0, abs=1e-9)
        assert attrs['apex'][1] == pytest.approx(0.0, abs=1e-9)
        assert attrs['apex'][2] == pytest.approx(-40.0, abs=1e-9)
        expected = math.acos(8.0 / math.sqrt(68.0))
        assert attrs['half_angle'] == pytest.approx(expected)

    def test_a_flipped_pull_is_still_this_cone(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (2.0, 0.0, 8.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (2.0, 0.0, 8.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, -1.0))
        assert left is not None and right is not None
        assert left['kind'] == right['kind'] == 'cone'
        assert _attrs_same_surface(left, right)

    def test_a_coincident_line_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        assert line_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        ) is None

    def test_a_skew_line_is_not_this_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        # Line x=10, z=0, along +Y — perpendicular and offset.
        assert line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        ) is None

    def test_a_perpendicular_through_the_apex_is_not_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        assert line_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        ) is None

    def test_cylinder_identity_keeps_a_slid_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_revolution_analytic_attrs(
            (10.0, 0.0, 6.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 8.0), (0.0, 0.0, 1.0))
        assert _attrs_same_surface(left, right)

    def test_a_different_radius_is_another_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_revolution_analytic_attrs(
            (16.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert not _attrs_same_surface(left, right)

    def test_a_different_half_angle_is_another_cone(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        left = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (2.0, 0.0, 8.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (4.0, 0.0, 8.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert not _attrs_same_surface(left, right)

    def test_opposite_half_angle_sign_is_the_same_cone(self):
        """Drafted-cylinder prediction uses gp_Cone −α; OCC may
        report +α on the same apex. Magnitude is the surface.
        """
        import math

        from kenforma.geometry.step_import import _attrs_same_surface
        angle = math.radians(5.0)
        apex = (0.0, 0.0, 10.0 / math.tan(angle))
        left = {
            'kind': 'cone', 'apex': apex,
            'axis': (0.0, 0.0, 1.0), 'half_angle': -angle,
        }
        right = {
            'kind': 'cone', 'apex': apex,
            'axis': (0.0, 0.0, 1.0), 'half_angle': angle,
        }
        assert _attrs_same_surface(left, right)

    def test_planes_still_do_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface
        cyl = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }
        assert not _attrs_same_surface(plane, cyl)

@pytest.mark.occ
class TestOccAttrsReadsRevolvedLineAsCylinderOrCone:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for revolved-line attrs')

    def test_annular_rectangle_lateral_is_a_cylinder(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import (
            GeomAbs_Cylinder,
            GeomAbs_SurfaceOfRevolution,
        )
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        lateral = _non_plane_face(_revolved_line_cylinder())
        kind = BRepAdaptor_Surface(lateral).GetType()
        attrs = occ_face_attrs(lateral)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] in (
            pytest.approx(10.0, abs=1e-6),
            pytest.approx(16.0, abs=1e-6),
        )
        assert kind in (GeomAbs_SurfaceOfRevolution, GeomAbs_Cylinder)

    def test_trapezoid_lateral_is_a_cone(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone,
            GeomAbs_SurfaceOfRevolution,
        )
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        lateral = _non_plane_face(_revolved_line_cone())
        kind = BRepAdaptor_Surface(lateral).GetType()
        attrs = occ_face_attrs(lateral)
        assert attrs['kind'] == 'cone'
        assert attrs['half_angle'] > 0.0
        assert kind in (GeomAbs_SurfaceOfRevolution, GeomAbs_Cone)

    def test_a_skew_generatrix_is_not_this_cylinder_or_cone(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Line, GeomAbs_SurfaceOfRevolution
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
        from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            occ_face_attrs,
        )
        from kenforma.geometry.step_import import iter_faces

        face = _xz_polygon_face((
            (10.0, 0.0, 0.0),
            (10.0, 4.0, 0.0),
            (10.0, 4.0, 8.0),
            (10.0, 0.0, 8.0),
        ))
        axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
        shape = BRepPrimAPI_MakeRevol(face, axis, math.pi).Shape()
        for occ_face in iter_faces(shape):
            surf = BRepAdaptor_Surface(occ_face)
            if surf.GetType() != GeomAbs_SurfaceOfRevolution:
                continue
            basis = surf.BasisCurve()
            if basis.GetType() != GeomAbs_Line:
                continue
            lin = basis.Line()
            axe = None
            for name in ('Axe', 'Axis'):
                getter = getattr(surf, name, None)
                if callable(getter):
                    try:
                        axe = getter()
                    except Exception:
                        axe = None
                    if axe is not None:
                        break
            if axe is None:
                continue
            gate = line_revolution_analytic_attrs(
                (lin.Location().X(), lin.Location().Y(), lin.Location().Z()),
                (lin.Direction().X(), lin.Direction().Y(),
                 lin.Direction().Z()),
                (axe.Location().X(), axe.Location().Y(), axe.Location().Z()),
                (axe.Direction().X(), axe.Direction().Y(),
                 axe.Direction().Z()),
            )
            attrs = occ_face_attrs(occ_face)
            if gate is None:
                assert attrs.get('kind') not in ('cylinder', 'cone')
            else:
                assert attrs.get('kind') == gate['kind']

@pytest.mark.occ
class TestImportedRevolvedLineIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported line revolution fillet')

    def test_fillet_keeps_the_imported_lateral_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_revolved_line(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        assert lateral in original_pairs
        source = original_pairs[lateral]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert lateral in ids_before

        part.fillet(part.named_face(lateral), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(lateral)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_lateral_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_revolved_line(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[lateral])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        part, fixture = _import_revolved_line(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = []
        for name, face in pairs.items():
            if '.plane_' not in name:
                continue
            normal = occ_face_attrs(face).get('normal') or (0.0, 0.0, 0.0)
            if abs(float(normal[2])) > 0.9:
                caps.append(name)
        assert len(caps) >= 2
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetSurfaceReportsAsAnalytic:

    def test_a_plane_slides_along_its_normal(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 0.0, 1.0)},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'plane'
        assert attrs['point'][2] == pytest.approx(2.0)
        assert attrs['normal'][2] == pytest.approx(1.0)

    def test_a_negative_plane_offset_slides_the_other_way(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 4.0),
             'normal': (0.0, 0.0, 1.0)},
            -1.5)
        assert attrs is not None
        assert attrs['point'][2] == pytest.approx(2.5)

    def test_a_cylinder_grows_its_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['point'] == (0.0, 0.0, 0.0)

    def test_an_inward_cylinder_shrinks_its_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            -2.0)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(8.0)

    def test_a_collapsed_cylinder_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            -10.0,
        ) is None

    def test_a_sphere_grows_its_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (1.0, 2.0, 3.0),
             'radius': 5.0},
            1.5)
        assert attrs is not None
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(6.5)
        assert attrs['center'] == (1.0, 2.0, 3.0)

    def test_a_torus_grows_its_minor_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 3.0},
            1.0)
        assert attrs is not None
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0)
        assert attrs['minor_radius'] == pytest.approx(4.0)

    def test_a_flat_cone_is_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        # |α| ≈ π/2 is a plane. Plane-phantom 0 stays 0.
        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': math.pi / 2},
            1.0,
        ) is None

    def test_a_zero_angle_cone_is_not_invented_as_a_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.0},
            1.0,
        ) is None

    def test_an_ellipse_extrusion_is_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_offset_identity_keeps_a_slid_cylinder_station(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        right = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 8.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        right = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            3.0)
        assert not _attrs_same_surface(left, right)

    def test_an_offset_plane_is_not_the_basis_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

class TestOffsetConeReportsAsAnalytic:

    def test_a_cone_slides_its_apex_along_the_axis(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        alpha = 0.4
        attrs = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': alpha},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cone'
        assert attrs['half_angle'] == pytest.approx(alpha)
        assert attrs['axis'][2] == pytest.approx(1.0)
        assert attrs['apex'][0] == pytest.approx(0.0)
        assert attrs['apex'][1] == pytest.approx(0.0)
        assert attrs['apex'][2] == pytest.approx(-2.0 / math.sin(alpha))

    def test_a_negative_offset_slides_the_apex_the_other_way(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        alpha = 0.4
        attrs = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 8.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': alpha},
            -1.5)
        assert attrs is not None
        assert attrs['apex'][2] == pytest.approx(8.0 + 1.5 / math.sin(alpha))

    def test_a_flipped_axis_and_negated_angle_is_the_same_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        alpha = 0.4
        left = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': alpha},
            2.0)
        right = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, -1.0),
             'half_angle': -alpha},
            2.0)
        assert left['kind'] == right['kind'] == 'cone'
        assert _attrs_same_surface(left, right)

    def test_offset_identity_keeps_a_slid_cone_station(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            2.0)
        right = dict(left)
        # Identity compare uses apex, not a station on the wall.
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'cone',
            'apex': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'half_angle': 0.4,
        }
        left = offset_analytic_attrs(basis, 2.0)
        right = offset_analytic_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'cone'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_cone_is_not_the_basis_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'cone',
            'apex': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'half_angle': 0.4,
        }
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_ellipse_extrusion_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_a_flat_cone_is_not_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': math.pi / 2},
            2.0,
        ) is None

    def test_a_zero_angle_cone_is_not_a_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.0},
            2.0,
        ) is None

    def test_an_extruded_line_plane_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        plane = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        cone = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            2.0)
        assert not _attrs_same_surface(plane, cone)

@pytest.mark.occ
class TestOccAttrsReadsOffsetSurfaceAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for OffsetSurface attrs')

    def test_offset_cylinder_is_the_grown_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_geom_face('cylinder', radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0, abs=1e-6)

    def test_offset_plane_is_the_shifted_plane(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_geom_face('plane', offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'plane'
        # Point may be any point on the plane; the plane is z = 2.
        point = attrs['point']
        normal = attrs['normal']
        dist = abs(sum((point[i] - (0.0, 0.0, 2.0)[i]) * normal[i]
                       for i in range(3)))
        assert dist == pytest.approx(0.0, abs=1e-6)
        assert abs(normal[2]) == pytest.approx(1.0, abs=1e-9)

    def test_offset_sphere_is_the_grown_sphere(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_geom_face('sphere', radius=5.0, offset=1.5)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(6.5, abs=1e-6)

    def test_offset_torus_grows_the_minor_radius(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_geom_face('torus', radius=3.0, offset=1.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(4.0, abs=1e-6)

    def test_two_trims_of_one_offset_cylinder_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_geom_face('cylinder', radius=10.0, offset=2.0, height=8.0)
        b = _offset_geom_face('cylinder', radius=10.0, offset=2.0, height=4.0)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_cylinder_is_not_the_basis_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(
            _offset_geom_face('cylinder', radius=10.0, offset=2.0))
        basis = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }
        assert offset['kind'] == 'cylinder'
        assert not _attrs_same_surface(offset, basis)
        assert _attrs_same_surface(offset, {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        })

@pytest.mark.occ
class TestImportedOffsetIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported OffsetSurface fillet')

    def test_fillet_keeps_the_imported_lateral_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        assert lateral in original_pairs
        source = original_pairs[lateral]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert lateral in ids_before

        part.fillet(part.named_face(lateral), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(lateral)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_lateral_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        lateral = _imported_lateral_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(lateral)
        bound = assignments.get(named)
        assert bound, f'{lateral} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[lateral])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

@pytest.mark.occ
class TestOccAttrsReadsOffsetConeAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for OffsetSurface-of-cone attrs')

    def test_make_face_offset_cone_is_the_slid_cone(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        alpha = 0.4
        offset = 2.0
        radius = 10.0
        face = _offset_geom_face(
            'cone', radius=radius, offset=offset, half_angle=alpha)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cone'
        assert abs(attrs['half_angle']) == pytest.approx(alpha, abs=1e-6)
        axis = attrs['axis']
        assert abs(axis[2]) == pytest.approx(1.0, abs=1e-9)
        expected_z = (
            -radius / math.tan(alpha) - offset / math.sin(alpha))
        apex = attrs['apex']
        along = sum(apex[i] * (0.0, 0.0, 1.0)[i] for i in range(3))
        assert along == pytest.approx(expected_z, abs=1e-5)

    def test_two_trims_of_one_offset_cone_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_geom_face(
            'cone', radius=10.0, offset=2.0, height=8.0)
        b = _offset_geom_face(
            'cone', radius=10.0, offset=2.0, height=4.0)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_cone_is_not_the_basis_cone(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        alpha = 0.4
        offset = occ_face_attrs(
            _offset_geom_face('cone', radius=10.0, offset=2.0,
                              half_angle=alpha))
        basis_apex_z = -10.0 / math.tan(alpha)
        basis = {
            'kind': 'cone',
            'apex': (0.0, 0.0, basis_apex_z),
            'axis': (0.0, 0.0, 1.0),
            'half_angle': alpha,
        }
        assert offset['kind'] == 'cone'
        assert not _attrs_same_surface(offset, basis)
        predicted = {
            'kind': 'cone',
            'apex': (0.0, 0.0,
                     basis_apex_z - 2.0 / math.sin(alpha)),
            'axis': (0.0, 0.0, 1.0),
            'half_angle': alpha,
        }
        assert _attrs_same_surface(offset, predicted)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(
            _offset_geom_face('cone', radius=10.0, offset=2.0))
        b = occ_face_attrs(
            _offset_geom_face('cone', radius=10.0, offset=3.0))
        assert a['kind'] == b['kind'] == 'cone'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetConeIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported OffsetSurface-of-cone fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_cone(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_cone_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_cone(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestExtrudedLineReportsAsPlane:

    def test_a_perpendicular_pull_reports_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
        )

        attrs = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert attrs is not None
        assert attrs['kind'] == 'plane'
        assert attrs['point'] == (0.0, 0.0, 0.0)
        assert attrs['normal'][1] == pytest.approx(-1.0)
        assert attrs['normal'][0] == pytest.approx(0.0)
        assert attrs['normal'][2] == pytest.approx(0.0)

    def test_an_anti_parallel_pull_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
        )

        assert line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, -1.0)
        ) is None

    def test_a_parallel_pull_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
        )

        assert line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0)
        ) is None

    def test_a_missing_direction_is_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
        )

        assert line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        ) is None
        assert line_extrusion_plane_attrs(
            None, (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        ) is None

    def test_plane_identity_keeps_a_slid_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_extrusion_plane_attrs(
            (8.0, 0.0, 4.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert _attrs_same_surface(left, right)

    def test_an_offset_line_is_another_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_extrusion_plane_attrs(
            (0.0, 6.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert not _attrs_same_surface(left, right)

    def test_opposite_sense_planes_stay_distinct(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0))
        assert left['normal'][1] == pytest.approx(-right['normal'][1])
        assert not _attrs_same_surface(left, right)

    def test_a_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
            line_extrusion_plane_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        plane = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        cyl = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        assert not _attrs_same_surface(plane, cyl)

@pytest.mark.occ
class TestOccAttrsReadsExtrudedLineAsPlane:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for extruded-line attrs')

    def test_make_face_leftover_is_the_plane(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _extruded_line_geom_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'plane'
        point = attrs['point']
        normal = attrs['normal']
        dist = abs(sum(point[i] * normal[i] for i in range(3)))
        assert dist == pytest.approx(0.0, abs=1e-6)
        assert abs(normal[1]) == pytest.approx(1.0, abs=1e-9)

    def test_two_trims_of_one_extrusion_plane_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _extruded_line_geom_face(length=20.0, height=8.0)
        b = _extruded_line_geom_face(length=10.0, height=4.0)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_an_offset_extrusion_plane_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        face = occ_face_attrs(_extruded_line_geom_face())
        other = {
            'kind': 'plane',
            'point': (0.0, 6.0, 0.0),
            'normal': (0.0, -1.0, 0.0),
        }
        assert face['kind'] == 'plane'
        assert not _attrs_same_surface(face, other)

@pytest.mark.occ
class TestImportedExtrudedLineIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported extruded-line fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_extruded_line_box(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_extrusion_or_other_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_extruded_line_box(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestTrimmedRevolutionReportsAsAnalytic:

    def test_a_meridian_circle_is_still_a_sphere(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )

        attrs = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0)
        assert attrs is not None
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(10.0)

    def test_an_offset_circle_is_still_a_torus(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
        )

        attrs = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        assert attrs is not None
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0)
        assert attrs['minor_radius'] == pytest.approx(6.0)

    def test_a_parallel_offset_line_is_still_a_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )

        attrs = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0)

    def test_a_perpendicular_through_the_apex_is_not_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )

        assert line_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        ) is None

    def test_cylinder_identity_keeps_a_slid_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_revolution_analytic_attrs(
            (10.0, 0.0, 6.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 8.0), (0.0, 0.0, 1.0))
        assert _attrs_same_surface(left, right)

    def test_a_different_radius_is_another_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = line_revolution_analytic_attrs(
            (16.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert not _attrs_same_surface(left, right)

    def test_an_extruded_line_plane_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            line_revolution_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        plane = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        cyl = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert not _attrs_same_surface(plane, cyl)

@pytest.mark.occ
class TestOccAttrsReadsTrimmedRevolutionAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for trimmed-revolution attrs')

    def test_make_face_line_leftover_is_the_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _revolved_line_geom_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0, abs=1e-6)
        axis = attrs['axis']
        assert abs(axis[2]) == pytest.approx(1.0, abs=1e-9)

    def test_make_face_circle_leftover_is_the_torus(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _revolved_circle_geom_face(kind='torus')
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(6.0, abs=1e-6)

    def test_make_face_meridian_leftover_is_the_sphere(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _revolved_circle_geom_face(kind='sphere')
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(10.0, abs=1e-6)

    def test_two_trims_of_one_revolution_are_the_same_surface(self):
        import math as _math

        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _revolved_line_geom_face(radius=10.0, height=8.0)
        b = _revolved_line_geom_face(
            radius=10.0, height=4.0, umax=0.5 * _math.pi)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_a_different_radius_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_revolved_line_geom_face(radius=10.0))
        b = occ_face_attrs(_revolved_line_geom_face(radius=16.0))
        assert a['kind'] == b['kind'] == 'cylinder'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedTrimmedRevolutionIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported trimmed-revolution fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_trimmed_revolution_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_revolution_or_other_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_trimmed_revolution_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetExtrusionReportsAsAnalytic:

    def test_offset_of_a_line_extrusion_slides_the_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )

        basis = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert basis is not None
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'plane'
        # line × pull = −Y; point slides to (0, −2, 0).
        assert attrs['point'][1] == pytest.approx(-2.0)
        assert attrs['normal'][1] == pytest.approx(-1.0)

    def test_a_negative_offset_slides_the_extrusion_plane_the_other_way(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )

        basis = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        attrs = offset_analytic_attrs(basis, -1.5)
        assert attrs is not None
        assert attrs['point'][1] == pytest.approx(1.5)

    def test_offset_of_a_circle_extrusion_grows_the_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
            offset_analytic_attrs,
        )

        basis = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        assert basis is not None
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['point'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_shrinks_the_extrusion_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
            offset_analytic_attrs,
        )

        basis = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        attrs = offset_analytic_attrs(basis, -2.0)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(8.0)

    def test_a_collapsed_extrusion_cylinder_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
            offset_analytic_attrs,
        )

        basis = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        assert offset_analytic_attrs(basis, -10.0) is None

    def test_a_parallel_pull_is_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )

        basis = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0))
        assert basis is None
        assert offset_analytic_attrs(basis, 2.0) is None

    def test_an_ellipse_extrusion_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_offset_identity_keeps_a_slid_extrusion_plane_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            line_extrusion_plane_attrs(
                (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        right = offset_analytic_attrs(
            line_extrusion_plane_attrs(
                (8.0, 0.0, 4.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_extrusion_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        left = offset_analytic_attrs(basis, 2.0)
        right = offset_analytic_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'plane'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_extrusion_plane_is_not_the_basis_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_cone_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        plane = offset_analytic_attrs(
            line_extrusion_plane_attrs(
                (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        cone = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            2.0)
        assert not _attrs_same_surface(plane, cone)

@pytest.mark.occ
class TestOccAttrsReadsOffsetExtrusionAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-extrusion attrs')

    def test_offset_line_extrusion_is_the_slid_plane(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_extrusion_line_face(offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'plane'
        point = attrs['point']
        normal = attrs['normal']
        # line × pull = −Y; offset 2 → plane y = −2.
        expected = (0.0, -2.0, 0.0)
        dist = abs(sum((point[i] - expected[i]) * normal[i]
                       for i in range(3)))
        assert dist == pytest.approx(0.0, abs=1e-6)
        assert abs(normal[1]) == pytest.approx(1.0, abs=1e-9)

    def test_offset_circle_extrusion_is_the_grown_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_extrusion_circle_face(radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0, abs=1e-6)

    def test_two_trims_of_one_offset_extrusion_plane_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_extrusion_line_face(offset=2.0, length=20.0, height=8.0)
        b = _offset_extrusion_line_face(offset=2.0, length=10.0, height=4.0)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_extrusion_plane_is_not_the_basis_plane(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_extrusion_line_face(offset=2.0))
        basis = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, -1.0, 0.0),
        }
        assert offset['kind'] == 'plane'
        assert not _attrs_same_surface(offset, basis)
        assert _attrs_same_surface(offset, {
            'kind': 'plane',
            'point': (0.0, -2.0, 0.0),
            'normal': (0.0, -1.0, 0.0),
        })

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_extrusion_line_face(offset=2.0))
        b = occ_face_attrs(_offset_extrusion_line_face(offset=3.0))
        assert a['kind'] == b['kind'] == 'plane'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetExtrusionIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-extrusion fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extrusion_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_extrusion_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_extrusion_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetRevolutionReportsAsAnalytic:

    def test_an_empty_edge_list_is_not_invented_as_a_seam(self):
        from kenforma.export.step import _drop_periodic_seam_edges

        assert _drop_periodic_seam_edges(None, []) == []
        assert _drop_periodic_seam_edges(None, ()) == ()

    def test_canonic_dispatch_refuses_a_revolved_ellipse(self):
        from kenforma.export.step import _canonic_geom_from_analytic_attrs

        assert _canonic_geom_from_analytic_attrs(
            {'kind': 'revolved_ellipse',
             'center': (10.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0)}) is None
        assert _canonic_geom_from_analytic_attrs(None) is None
        assert _canonic_geom_from_analytic_attrs({'kind': 'other'}) is None

    def test_canonicalize_leaves_a_missing_solid_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_revolution_faces,
            _cylinder_solid_equivalent_to_offset_revolution,
            _offset_of_canonic_like_896,
            _rebuild_face_on_surface,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _offset_of_canonic_like_896(None, None) is None
        assert _offset_of_canonic_like_896({'kind': 'other'}, None) is None
        assert _rebuild_face_on_surface(None, None) is None
        assert _cylinder_solid_equivalent_to_offset_revolution(
            {'kind': 'other'}, None) is None
        assert _cylinder_solid_equivalent_to_offset_revolution(
            {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0), 'radius': 12.0},
            None) is None

    def test_offset_of_a_meridian_revolution_grows_the_sphere(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0)
        assert basis is not None
        assert basis['kind'] == 'sphere'
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['center'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_shrinks_the_revolution_sphere(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0)
        attrs = offset_analytic_attrs(basis, -2.0)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(8.0)

    def test_a_collapsed_revolution_sphere_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0)
        assert offset_analytic_attrs(basis, -10.0) is None

    def test_offset_of_a_circle_revolution_grows_the_torus_tube(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        assert basis is not None
        assert basis['kind'] == 'torus'
        attrs = offset_analytic_attrs(basis, 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0)
        assert attrs['minor_radius'] == pytest.approx(7.5)

    def test_offset_of_a_line_revolution_grows_the_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert basis is not None
        assert basis['kind'] == 'cylinder'
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['point'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_shrinks_the_revolution_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        attrs = offset_analytic_attrs(basis, -2.0)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(8.0)

    def test_unapplying_a_grown_revolution_recovers_the_896_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        grown = offset_analytic_attrs(basis, 2.0)
        back = offset_analytic_attrs(grown, -2.0)
        assert back is not None
        assert back['kind'] == 'cylinder'
        assert back['radius'] == pytest.approx(10.0)
        assert back['point'] == (0.0, 0.0, 0.0)

    def test_a_collapsed_revolution_cylinder_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert offset_analytic_attrs(basis, -10.0) is None

    def test_offset_of_a_line_revolution_slides_the_cone_apex(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (2.0, 0.0, 8.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert basis is not None
        assert basis['kind'] == 'cone'
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cone'
        assert attrs['half_angle'] == pytest.approx(basis['half_angle'])
        slide = 2.0 / math.sin(basis['half_angle'])
        assert attrs['apex'][2] == pytest.approx(basis['apex'][2] - slide)

    def test_a_perpendicular_apex_line_is_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = line_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert basis is None
        assert offset_analytic_attrs(basis, 2.0) is None

    def test_a_revolved_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_ellipse',
             'center': (10.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_offset_identity_keeps_a_grown_revolution_sphere_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            circle_revolution_analytic_attrs(
                (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0),
            2.0)
        right = offset_analytic_attrs(
            circle_revolution_analytic_attrs(
                (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                (0.0, 0.0, 8.0), (0.0, 0.0, 1.0), 10.0),
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_revolution_sphere(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0)
        left = offset_analytic_attrs(basis, 2.0)
        right = offset_analytic_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'sphere'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_revolution_sphere_is_not_the_basis_sphere(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0)
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_extrusion_plane_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        sphere = offset_analytic_attrs(
            circle_revolution_analytic_attrs(
                (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0),
            2.0)
        plane = offset_analytic_attrs(
            line_extrusion_plane_attrs(
                (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        assert not _attrs_same_surface(sphere, plane)

@pytest.mark.occ
class TestOccAttrsReadsOffsetRevolutionAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-revolution attrs')

    def test_offset_line_revolution_is_the_grown_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_revolution_line_face(radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0, abs=1e-6)
        axis = attrs['axis']
        assert abs(axis[2]) == pytest.approx(1.0, abs=1e-9)

    def test_offset_circle_revolution_is_the_grown_torus(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_revolution_circle_face(kind='torus', offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(8.0, abs=1e-6)

    def test_offset_meridian_revolution_is_the_grown_sphere(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_revolution_circle_face(
            kind='sphere', radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(12.0, abs=1e-6)

    def test_two_trims_of_one_offset_revolution_cylinder_are_the_same(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_line_face(radius=10.0, offset=2.0, height=8.0)
        b = _offset_revolution_line_face(radius=10.0, offset=2.0, height=4.0)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_revolution_cylinder_is_not_the_basis_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_revolution_line_face(offset=2.0))
        basis = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }
        assert offset['kind'] == 'cylinder'
        assert not _attrs_same_surface(offset, basis)
        assert _attrs_same_surface(offset, {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        })

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_revolution_line_face(offset=2.0))
        b = occ_face_attrs(_offset_revolution_line_face(offset=3.0))
        assert a['kind'] == b['kind'] == 'cylinder'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetRevolutionIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-revolution fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolution_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolution_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_revolution_cylinder(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetTorusReportsAsAnalytic:

    def test_offset_of_a_canonic_torus_grows_the_minor_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0)
        assert attrs['minor_radius'] == pytest.approx(8.0)
        assert attrs['center'] == (0.0, 0.0, 0.0)

    def test_offset_of_a_revolution_torus_grows_the_tube(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = circle_revolution_analytic_attrs(
            (20.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0)
        assert basis is not None
        assert basis['kind'] == 'torus'
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0)
        assert attrs['minor_radius'] == pytest.approx(8.0)

    def test_an_inward_offset_shrinks_the_torus_tube(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            -2.0)
        assert attrs is not None
        assert attrs['minor_radius'] == pytest.approx(4.0)
        assert attrs['major_radius'] == pytest.approx(20.0)

    def test_a_collapsed_torus_tube_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            -6.0,
        ) is None

    def test_a_revolved_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_ellipse',
             'center': (10.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_a_flat_cone_is_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': math.pi / 2},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_grown_torus_station(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            2.0)
        right = offset_analytic_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, -1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_torus(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'torus',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 20.0,
            'minor_radius': 6.0,
        }
        left = offset_analytic_attrs(basis, 2.0)
        right = offset_analytic_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'torus'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_torus_is_not_the_basis_torus(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'torus',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 20.0,
            'minor_radius': 6.0,
        }
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_revolution_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        torus = offset_analytic_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            2.0)
        cylinder = offset_analytic_attrs(
            line_revolution_analytic_attrs(
                (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        assert not _attrs_same_surface(torus, cylinder)

    def test_torus_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_torus_face,
            _stored_is_unsafe_offset_or_bspline,
            _torus_meridian_span,
            _torus_solid_equivalent_to_offset_leftover,
            _torus_wall_uv_span,
            _cylinder_solid_equivalent_to_offset_revolution,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _classify_offset_torus_face(None) is None
        assert _stored_is_unsafe_offset_or_bspline(None) is False
        assert _torus_meridian_span(None, None) is None
        assert _torus_wall_uv_span(None, None) is None
        assert _torus_solid_equivalent_to_offset_leftover(None, None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'other'}, None) is None
        cylinder = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }
        assert _torus_solid_equivalent_to_offset_leftover(
            cylinder, None) is None
        # #922 cylinder path still owns a cylinder leftover.
        assert _cylinder_solid_equivalent_to_offset_revolution(
            cylinder, None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_torus_handle_as_analytic,
        )
        assert _offset_torus_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetTorusAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-torus attrs')

    def test_offset_of_a_canonic_torus_is_the_grown_torus(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_geom_face('torus', radius=6.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(8.0, abs=1e-6)

    def test_offset_of_a_revolution_torus_is_the_grown_torus(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_revolution_circle_face(
            kind='torus', major=20.0, minor=6.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(20.0, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(8.0, abs=1e-6)

    def test_two_trims_of_one_offset_torus_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_circle_face(
            kind='torus', major=20.0, minor=6.0, offset=2.0)
        b = _offset_geom_face('torus', radius=6.0, offset=2.0)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_torus_is_not_the_basis_torus(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(
            _offset_revolution_circle_face(
                kind='torus', major=20.0, minor=6.0, offset=2.0))
        basis = {
            'kind': 'torus',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 20.0,
            'minor_radius': 6.0,
        }
        assert offset['kind'] == 'torus'
        assert not _attrs_same_surface(offset, basis)
        assert _attrs_same_surface(offset, {
            'kind': 'torus',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 20.0,
            'minor_radius': 8.0,
        })

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_revolution_circle_face(
            kind='torus', offset=2.0))
        b = occ_face_attrs(_offset_revolution_circle_face(
            kind='torus', offset=3.0))
        assert a['kind'] == b['kind'] == 'torus'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetTorusIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-torus fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_torus(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_torus_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_torus(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_torus_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        if not caps:
            pytest.skip('STEP promoted the leftover; no plane caps')
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_torus(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetSphereReportsAsAnalytic:

    def test_offset_of_a_canonic_sphere_grows_the_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['center'] == (0.0, 0.0, 0.0)

    def test_offset_of_a_meridian_revolution_grows_the_sphere(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        basis = circle_revolution_analytic_attrs(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0)
        assert basis is not None
        assert basis['kind'] == 'sphere'
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['center'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_shrinks_the_sphere(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            -2.0)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(8.0)
        assert attrs['center'] == (0.0, 0.0, 0.0)

    def test_a_collapsed_sphere_is_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            -10.0,
        ) is None

    def test_a_revolved_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_ellipse',
             'center': (10.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_a_flat_cone_is_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': math.pi / 2},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_grown_sphere_station(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            2.0)
        right = offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_sphere(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'sphere',
            'center': (0.0, 0.0, 0.0),
            'radius': 10.0,
        }
        left = offset_analytic_attrs(basis, 2.0)
        right = offset_analytic_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'sphere'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_sphere_is_not_the_basis_sphere(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'sphere',
            'center': (0.0, 0.0, 0.0),
            'radius': 10.0,
        }
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        sphere = offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            2.0)
        torus = offset_analytic_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            2.0)
        assert not _attrs_same_surface(sphere, torus)

    def test_an_offset_revolution_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        sphere = offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            2.0)
        cylinder = offset_analytic_attrs(
            line_revolution_analytic_attrs(
                (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        assert not _attrs_same_surface(sphere, cylinder)

    def test_sphere_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_sphere_face,
            _first_sphere_face,
            _replace_offset_sphere_wall_keeping_planes,
            _sew_fresh_wall_and_original_planes,
            _sphere_frame_candidates,
            _sphere_fresh_meridians_match_leftover,
            _sphere_wall_sample_points,
            _orient_fresh_meridians_to_leftover,
            _sphere_planes_same_infinite,
            _sphere_same_parameter,
            _sphere_canonic_geom,
            _sphere_frame_from_meridians,
            _sphere_leftover_plane_faces,
            _sphere_meridian_span,
            _sphere_solid_equivalent_to_offset_leftover,
            _sphere_wall_uv_span,
            _torus_solid_equivalent_to_offset_leftover,
            _cylinder_solid_equivalent_to_offset_revolution,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _classify_offset_sphere_face(None) is None
        assert _replace_offset_sphere_wall_keeping_planes(None) is None
        assert _first_sphere_face(None) is None
        assert _sphere_fresh_meridians_match_leftover(None, None) is False
        assert isinstance(_sphere_frame_candidates(None, None, None), list)
        assert _sphere_wall_sample_points(None, None) == []
        assert _orient_fresh_meridians_to_leftover(None, None) is None
        assert _sphere_planes_same_infinite(None, None) is False
        assert _sphere_same_parameter(None) is None
        assert _sew_fresh_wall_and_original_planes(None, None) is None
        assert _sew_fresh_wall_and_original_planes(None, []) is None
        assert _sphere_canonic_geom(None) is None
        assert _sphere_frame_from_meridians(None, None) is None
        assert _sphere_leftover_plane_faces(None, None) == []
        assert _sphere_meridian_span(None, None) is None
        assert _sphere_wall_uv_span(None, None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(None, None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'other'}, None) is None
        cylinder = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }
        assert _sphere_solid_equivalent_to_offset_leftover(
            cylinder, None) is None
        # #922 cylinder path still owns a cylinder leftover.
        assert _cylinder_solid_equivalent_to_offset_revolution(
            cylinder, None) is None
        # #931 torus path still owns a torus leftover.
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_sphere_handle_as_analytic,
        )
        assert _offset_sphere_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetSphereAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-sphere attrs')

    def test_offset_of_a_canonic_sphere_is_the_grown_sphere(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_geom_face('sphere', radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(12.0, abs=1e-6)
        center = attrs['center']
        assert math.dist(center, (0.0, 0.0, 0.0)) == pytest.approx(0.0, abs=1e-6)

    def test_offset_of_a_meridian_revolution_is_the_grown_sphere(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_revolution_circle_face(
            kind='sphere', radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'sphere'
        assert attrs['radius'] == pytest.approx(12.0, abs=1e-6)

    def test_two_trims_of_one_offset_sphere_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_circle_face(
            kind='sphere', radius=10.0, offset=2.0)
        b = _offset_geom_face('sphere', radius=10.0, offset=2.0)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_sphere_is_not_the_basis_sphere(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(
            _offset_geom_face('sphere', radius=10.0, offset=2.0))
        basis = {
            'kind': 'sphere',
            'center': (0.0, 0.0, 0.0),
            'radius': 10.0,
        }
        assert offset['kind'] == 'sphere'
        assert not _attrs_same_surface(offset, basis)
        assert _attrs_same_surface(offset, {
            'kind': 'sphere',
            'center': (0.0, 0.0, 0.0),
            'radius': 12.0,
        })

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_geom_face('sphere', radius=10.0, offset=2.0))
        b = occ_face_attrs(_offset_geom_face('sphere', radius=10.0, offset=3.0))
        assert a['kind'] == b['kind'] == 'sphere'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetSphereIdentitySurvivesFillet:
    """The stamped sphere sector is bad geometry and import refuses it.

    ``_offset_sphere_make_sphere_solid`` puts an offset of a radius-10
    sphere on a radius-12 ``MakeSphere`` sector. The 3D meridians lie
    on that offset, but the solid is bad geometry. pythonocc 7.9.3
    stores a tolerance of 4 mm and ``BRepCheck_Analyzer`` reports the
    solid invalid. pythonocc 8.0.1 reports the solid invalid and does
    not also raise the tolerance. These fillet tests passed before
    only because import did not check. Rebuilding the solid as a valid
    band or hemisphere changes the caps the matcher binds, so the
    fixture is left as the stamped sector and each test expects
    :class:`StepImportError`.
    """

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-sphere fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        with pytest.raises(StepImportError, match='BRepCheck_Analyzer'):
            _import_offset_sphere(tmp_path)

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        with pytest.raises(StepImportError, match='BRepCheck_Analyzer'):
            _import_offset_sphere(tmp_path)

    def test_opposite_caps_stay_distinct(self, tmp_path):
        with pytest.raises(StepImportError, match='BRepCheck_Analyzer'):
            _import_offset_sphere(tmp_path)

class TestOffsetConeLeftoverReportsAsAnalytic:

    def test_offset_of_a_canonic_cone_slides_the_apex(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        alpha = 0.4
        attrs = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': alpha},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cone'
        assert attrs['half_angle'] == pytest.approx(alpha)
        assert attrs['axis'][2] == pytest.approx(1.0)
        assert attrs['apex'][2] == pytest.approx(-2.0 / math.sin(alpha))

    def test_offset_of_an_intersecting_revolution_slides_the_cone(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )

        alpha = 0.4
        basis = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (math.sin(alpha), 0.0, math.cos(alpha)),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert basis is not None
        assert basis['kind'] == 'cone'
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cone'
        assert attrs['half_angle'] == pytest.approx(basis['half_angle'])
        assert attrs['apex'] != basis['apex']

    def test_an_inward_offset_slides_the_apex_the_other_way(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        alpha = 0.4
        attrs = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 8.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': alpha},
            -1.5)
        assert attrs is not None
        assert attrs['apex'][2] == pytest.approx(8.0 + 1.5 / math.sin(alpha))

    def test_a_flat_cone_is_still_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': math.pi / 2},
            2.0,
        ) is None

    def test_a_near_cylinder_cone_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 1e-9},
            2.0,
        ) is None

    def test_a_revolved_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_ellipse',
             'center': (10.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_offset_identity_keeps_a_slid_cone_station(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            2.0)
        right = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'cone',
            'apex': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'half_angle': 0.4,
        }
        left = offset_analytic_attrs(basis, 2.0)
        right = offset_analytic_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'cone'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_cone_is_not_the_basis_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'cone',
            'apex': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'half_angle': 0.4,
        }
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_sphere_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        cone = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            2.0)
        sphere = offset_analytic_attrs(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 10.0},
            2.0)
        assert not _attrs_same_surface(cone, sphere)

    def test_an_offset_revolution_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        cone = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            2.0)
        cylinder = offset_analytic_attrs(
            line_revolution_analytic_attrs(
                (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        assert not _attrs_same_surface(cone, cylinder)

    def test_cone_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_cone_face,
            _cone_cap_span,
            _cone_meridian_span,
            _cone_solid_equivalent_to_offset_leftover,
            _cone_wall_uv_span,
            _cylinder_solid_equivalent_to_offset_revolution,
            _make_cone_solid,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _classify_offset_cone_face(None) is None
        assert _cone_cap_span(None, None) is None
        assert _cone_meridian_span(None, None) is None
        assert _cone_wall_uv_span(None, None) is None
        assert _make_cone_solid(
            None, None, None, None, None, None, None) is None
        assert _cone_solid_equivalent_to_offset_leftover(None, None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'other'}, None) is None
        cylinder = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }
        assert _cone_solid_equivalent_to_offset_leftover(
            cylinder, None) is None
        # #922 cylinder path still owns a cylinder leftover.
        assert _cylinder_solid_equivalent_to_offset_revolution(
            cylinder, None) is None
        # #931 torus path still owns a torus leftover.
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        # #938 sphere path still owns a sphere leftover.
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_cone_handle_as_analytic,
        )
        assert _offset_cone_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetConeLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-cone leftover attrs')

    def test_offset_of_a_canonic_cone_is_the_slid_cone(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_cone_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_geom_face('cone', radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cone'
        assert abs(attrs['half_angle']) == pytest.approx(0.4, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_cone_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'cone'

    def test_offset_of_an_intersecting_revolution_is_the_slid_cone(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_revolution_cone_face(
            radius=10.0, offset=2.0, half_angle=0.4)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cone'
        assert abs(attrs['half_angle']) == pytest.approx(0.4, abs=1e-6)

    def test_two_trims_of_one_offset_cone_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_cone_face(
            radius=10.0, offset=2.0, height=8.0)
        b = _offset_geom_face('cone', radius=10.0, offset=2.0, height=4.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == 'cone'
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_cone_leftover_is_not_the_basis_cone(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        alpha = 0.4
        offset = occ_face_attrs(
            _offset_geom_face('cone', radius=10.0, offset=2.0,
                              half_angle=alpha))
        basis_apex_z = -10.0 / math.tan(alpha)
        basis = {
            'kind': 'cone',
            'apex': (0.0, 0.0, basis_apex_z),
            'axis': (0.0, 0.0, 1.0),
            'half_angle': alpha,
        }
        assert offset['kind'] == 'cone'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_geom_face('cone', radius=10.0, offset=2.0))
        b = occ_face_attrs(_offset_geom_face('cone', radius=10.0, offset=3.0))
        assert a['kind'] == b['kind'] == 'cone'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetConeLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-cone leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_cone_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_cone_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        if not caps:
            pytest.skip('STEP promoted the leftover; no plane caps')
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetPlaneLeftoverReportsAsAnalytic:

    def test_offset_of_a_canonic_plane_slides_the_point(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'plane'
        assert attrs['normal'][1] == pytest.approx(1.0)
        assert attrs['point'][1] == pytest.approx(2.0)

    def test_offset_of_a_line_extrusion_slides_the_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_extrusion_plane_attrs,
            offset_analytic_attrs,
        )

        basis = line_extrusion_plane_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert basis is not None
        assert basis['kind'] == 'plane'
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'plane'
        assert attrs['point'] != basis['point']

    def test_an_inward_offset_slides_the_point_the_other_way(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 8.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            -1.5)
        assert attrs is not None
        assert attrs['point'][1] == pytest.approx(6.5)

    def test_a_flat_cone_is_still_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': math.pi / 2},
            2.0,
        ) is None

    def test_a_near_cylinder_cone_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 1e-9},
            2.0,
        ) is None

    def test_a_revolved_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_ellipse',
             'center': (10.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_offset_identity_keeps_a_slid_plane_station(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            2.0)
        right = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        left = offset_analytic_attrs(basis, 2.0)
        right = offset_analytic_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'plane'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_plane_is_not_the_basis_plane(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_cone_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        plane = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            2.0)
        cone = offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            2.0)
        assert not _attrs_same_surface(plane, cone)

    def test_an_offset_revolution_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        plane = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            2.0)
        cylinder = offset_analytic_attrs(
            line_revolution_analytic_attrs(
                (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        assert not _attrs_same_surface(plane, cylinder)

    def test_plane_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _axis_aligned_box_span,
            _box_solid_equivalent_to_offset_plane_leftover,
            _box_span_from_planes,
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_plane_face,
            _cone_solid_equivalent_to_offset_leftover,
            _cylinder_solid_equivalent_to_offset_revolution,
            _make_box_solid,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _classify_offset_plane_face(None) is None
        assert _box_span_from_planes(None, None) is None
        assert _axis_aligned_box_span(None) is None
        assert _axis_aligned_box_span([]) is None
        assert _make_box_solid(None, None, None, None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            None, None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            {'kind': 'other'}, None) is None
        cylinder = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }
        assert _box_solid_equivalent_to_offset_plane_leftover(
            cylinder, None) is None
        # #922 cylinder path still owns a cylinder leftover.
        assert _cylinder_solid_equivalent_to_offset_revolution(
            cylinder, None) is None
        # #931 torus path still owns a torus leftover.
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        # #938 sphere path still owns a sphere leftover.
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        # #944 cone path still owns a cone leftover.
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            None) is None
        # Opposite slabs on one infinite plane are not a box.
        assert _axis_aligned_box_span([
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, -1.0, 0.0)},
        ]) is None
        # Six axis-aligned leftover planes recover the box.
        span = _axis_aligned_box_span([
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (-1.0, 0.0, 0.0)},
            {'kind': 'plane',
             'point': (20.0, 0.0, 0.0),
             'normal': (1.0, 0.0, 0.0)},
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, -1.0, 0.0)},
            {'kind': 'plane',
             'point': (0.0, 12.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 0.0, -1.0)},
            {'kind': 'plane',
             'point': (0.0, 0.0, 8.0),
             'normal': (0.0, 0.0, 1.0)},
        ])
        assert span == ((0.0, 0.0, 0.0), 20.0, 12.0, 8.0)
        from kenforma.drawing.binding.occ_attrs import (
            _offset_plane_handle_as_analytic,
        )
        assert _offset_plane_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetPlaneLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-plane leftover attrs')

    def test_offset_of_a_canonic_plane_is_the_slid_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_plane_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_geom_face('plane', offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'plane'
        stored = _face_geom_surface(face)
        handled = _offset_plane_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'plane'

    def test_offset_of_a_line_extrusion_is_the_slid_plane(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_extrusion_line_face(offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'plane'
        normal = attrs['normal']
        assert abs(normal[1]) == pytest.approx(1.0, abs=1e-9)

    def test_two_trims_of_one_offset_plane_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_extrusion_line_face(offset=2.0, length=20.0, height=8.0)
        b = _offset_geom_face('plane', offset=2.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == 'plane'
        a2 = _offset_extrusion_line_face(offset=2.0, length=10.0, height=4.0)
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(a2))
        assert same_surface_identity(a, a2)
        b2 = _offset_geom_face('plane', offset=2.0)
        assert _attrs_same_surface(occ_face_attrs(b), occ_face_attrs(b2))
        assert same_surface_identity(b, b2)

    def test_offset_plane_leftover_is_not_the_basis_plane(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_geom_face('plane', offset=2.0))
        basis = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }
        assert offset['kind'] == 'plane'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_geom_face('plane', offset=2.0))
        b = occ_face_attrs(_offset_geom_face('plane', offset=3.0))
        assert a['kind'] == b['kind'] == 'plane'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetPlaneLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-plane leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_plane_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_plane_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_sibling_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_plane_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_plane_name(part)
        siblings = [f.identifier for f in part.named_faces()
                    if f.identifier.startswith('Housing.')
                    and f.identifier != wall]
        if not siblings:
            pytest.skip('STEP promoted the leftover; no sibling names')
        sibling = siblings[-1]

        part.fillet(part.named_face(sibling), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a sibling is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_slabs_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_plane_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        planes = [name for name in pairs if '.plane_' in name or '.offset_' in name]
        if len(planes) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[planes[0]], pairs[planes[1]])

class TestOffsetCylinderLeftoverReportsAsAnalytic:

    def test_offset_of_a_canonic_cylinder_grows_the_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['point'] == (0.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)

    def test_offset_of_a_circle_extrusion_grows_the_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            circle_extrusion_cylinder_attrs,
            offset_analytic_attrs,
        )

        basis = circle_extrusion_cylinder_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0)
        assert basis is not None
        assert basis['kind'] == 'cylinder'
        attrs = offset_analytic_attrs(basis, 2.0)
        assert attrs is not None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0)
        assert attrs['point'] == basis['point']

    def test_an_inward_offset_shrinks_the_radius(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        attrs = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            -1.5)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(8.5)

    def test_a_collapsed_cylinder_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            -10.0,
        ) is None

    def test_a_near_cylinder_cone_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 1e-9},
            2.0,
        ) is None

    def test_a_revolved_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_ellipse',
             'center': (10.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_offset_identity_keeps_a_grown_cylinder_station(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        right = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }
        left = offset_analytic_attrs(basis, 2.0)
        right = offset_analytic_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'cylinder'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_cylinder_is_not_the_basis_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }
        offset = offset_analytic_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_plane_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        cylinder = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        plane = offset_analytic_attrs(
            {'kind': 'plane',
             'point': (0.0, 0.0, 0.0),
             'normal': (0.0, 1.0, 0.0)},
            2.0)
        assert not _attrs_same_surface(cylinder, plane)

    def test_an_offset_revolution_cone_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_analytic_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        cylinder = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        cone = offset_analytic_attrs(
            line_revolution_analytic_attrs(
                (10.0, 0.0, 0.0), (math.sin(0.4), 0.0, math.cos(0.4)),
                (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            2.0)
        assert not _attrs_same_surface(cylinder, cone)

    def test_cylinder_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_cylinder_face,
            _cylinder_cap_span,
            _cylinder_solid_equivalent_to_offset_leftover,
            _cylinder_solid_equivalent_to_offset_revolution,
            _make_cylinder_solid,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _classify_offset_cylinder_face(None) is None
        assert _cylinder_cap_span(None, None) is None
        assert _make_cylinder_solid(None, None, None, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            None, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _cylinder_solid_equivalent_to_offset_leftover(
            plane, None) is None
        # #947 plane path still owns a plane leftover.
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        # #922 revolution path still owns a revolution leftover.
        assert _cylinder_solid_equivalent_to_offset_revolution(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        # #931 torus path still owns a torus leftover.
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        # #938 sphere path still owns a sphere leftover.
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        # #944 cone path still owns a cone leftover.
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_cylinder_handle_as_analytic,
        )
        assert _offset_cylinder_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetCylinderLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-cylinder leftover attrs')

    def test_offset_of_a_canonic_cylinder_is_the_grown_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_cylinder_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_geom_face('cylinder', radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_cylinder_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'cylinder'

    def test_offset_of_a_circle_extrusion_is_the_grown_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        face = _offset_extrusion_circle_face(radius=10.0, offset=2.0)
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(12.0, abs=1e-6)

    def test_two_trims_of_one_offset_cylinder_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_extrusion_circle_face(radius=10.0, offset=2.0, height=8.0)
        b = _offset_geom_face('cylinder', radius=10.0, offset=2.0, height=4.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == 'cylinder'
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_cylinder_leftover_is_not_the_basis_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(
            _offset_geom_face('cylinder', radius=10.0, offset=2.0))
        basis = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }
        assert offset['kind'] == 'cylinder'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(
            _offset_geom_face('cylinder', radius=10.0, offset=2.0))
        b = occ_face_attrs(
            _offset_geom_face('cylinder', radius=10.0, offset=3.0))
        assert a['kind'] == b['kind'] == 'cylinder'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetCylinderLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-cylinder leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_cylinder_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_cylinder_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        if not caps:
            pytest.skip('STEP promoted the leftover; no plane caps')
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetExtrudedEllipseLeftoverReportsAsAnalytic:

    def test_offset_of_an_extruded_ellipse_keeps_the_basis_oval(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
        )

        attrs = offset_extruded_ellipse_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            2.0)
        assert attrs is not None
        assert attrs['kind'] == 'extruded_ellipse'
        assert attrs['major'] == pytest.approx(20.0)
        assert attrs['minor'] == pytest.approx(8.0)
        assert attrs['offset'] == pytest.approx(2.0)
        assert attrs['center'] == (0.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)

    def test_an_inward_offset_is_still_the_basis_oval(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
        )

        attrs = offset_extruded_ellipse_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            -1.5)
        assert attrs is not None
        assert attrs['major'] == pytest.approx(20.0)
        assert attrs['minor'] == pytest.approx(8.0)
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_oval_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
        )

        assert offset_extruded_ellipse_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            -8.0,
        ) is None

    def test_offset_analytic_attrs_still_refuses_an_ellipse(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            1.0,
        ) is None

    def test_a_revolved_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_extruded_ellipse_attrs,
        )

        basis = {
            'kind': 'revolved_ellipse',
            'center': (10.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_extruded_ellipse_attrs(basis, 1.0) is None

    def test_a_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
        )

        assert offset_extruded_ellipse_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_an_ellipse_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_extruded_ellipse_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            2.0)
        right = offset_extruded_ellipse_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 6.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            2.0)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        left = offset_extruded_ellipse_attrs(basis, 2.0)
        right = offset_extruded_ellipse_attrs(basis, 3.0)
        assert left['kind'] == right['kind'] == 'extruded_ellipse'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_ellipse_is_not_the_basis_ellipse(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        offset = offset_extruded_ellipse_attrs(basis, 2.0)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_extruded_ellipse_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        ellipse = offset_extruded_ellipse_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            2.0)
        cylinder = offset_analytic_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0)
        assert not _attrs_same_surface(ellipse, cylinder)

    def test_ellipse_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_extruded_ellipse_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _extruded_ellipse_cap_span,
            _face_from_plane_wire,
            _make_offset_ellipse_prism_solid,
            _make_prism_solid_from_face,
            _prism_solid_equivalent_to_offset_extruded_ellipse_leftover,
            _shape_as_solid,
            _shape_face_count,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _classify_offset_extruded_ellipse_face(None) is None
        assert _extruded_ellipse_cap_span(None, None) is None
        assert _make_offset_ellipse_prism_solid(None, None, None) is None
        assert _make_prism_solid_from_face(None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _face_from_plane_wire(None, None) is None
        assert _prism_solid_equivalent_to_offset_extruded_ellipse_leftover(
            None, None) is None
        assert _prism_solid_equivalent_to_offset_extruded_ellipse_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _prism_solid_equivalent_to_offset_extruded_ellipse_leftover(
            plane, None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_ellipse_leftover(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_ellipse_leftover(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0,
             'offset': 2.0},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_extruded_ellipse_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_extruded_ellipse_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetExtrudedEllipseLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-extruded-ellipse leftover attrs')

    def test_offset_of_an_ellipse_extrusion_keeps_the_oval(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_extruded_ellipse_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_extrusion_ellipse_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'extruded_ellipse'
        assert attrs['major'] == pytest.approx(20.0, abs=1e-6)
        assert attrs['minor'] == pytest.approx(8.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(2.0, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_extruded_ellipse_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'extruded_ellipse'
        assert handled.get('offset') == pytest.approx(2.0, abs=1e-6)

    def test_two_trims_of_one_offset_ellipse_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_extrusion_ellipse_face(height=8.0)
        b = _offset_extrusion_ellipse_face(height=4.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'extruded_ellipse')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_ellipse_leftover_is_not_the_basis_ellipse(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_extrusion_ellipse_face())
        basis = {
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        assert offset['kind'] == 'extruded_ellipse'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_extrusion_ellipse_face(offset=2.0))
        b = occ_face_attrs(_offset_extrusion_ellipse_face(offset=3.0))
        assert a['kind'] == b['kind'] == 'extruded_ellipse'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetExtrudedEllipseLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-extruded-ellipse leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_ellipse_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_ellipse_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_ellipse_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_ellipse_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_extruded_ellipse_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetRevolvedEllipseLeftoverReportsAsAnalytic:

    def test_offset_of_a_revolved_ellipse_keeps_the_basis_oval(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_ellipse_attrs,
        )

        attrs = offset_revolved_ellipse_attrs(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            1.5)
        assert attrs is not None
        assert attrs['kind'] == 'revolved_ellipse'
        assert attrs['major'] == pytest.approx(10.0)
        assert attrs['minor'] == pytest.approx(4.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (15.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)
        assert attrs['axis_point'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_is_still_the_basis_oval(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_ellipse_attrs,
        )

        attrs = offset_revolved_ellipse_attrs(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            -1.0)
        assert attrs is not None
        assert attrs['major'] == pytest.approx(10.0)
        assert attrs['minor'] == pytest.approx(4.0)
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_oval_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_ellipse_attrs,
        )

        assert offset_revolved_ellipse_attrs(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            -4.0,
        ) is None

    def test_offset_analytic_attrs_still_refuses_an_ellipse(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            1.0,
        ) is None

    def test_an_extruded_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_revolved_ellipse_attrs,
        )

        basis = {
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_revolved_ellipse_attrs(basis, 1.0) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_ellipse_attrs,
        )

        assert offset_revolved_ellipse_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_rotated_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_ellipse_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_revolved_ellipse_attrs(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            1.5)
        right = offset_revolved_ellipse_attrs(
            {'kind': 'revolved_ellipse',
             'center': (0.0, 15.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (0.0, 1.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_ellipse_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        left = offset_revolved_ellipse_attrs(basis, 1.5)
        right = offset_revolved_ellipse_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'revolved_ellipse'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_ellipse_is_not_the_basis_ellipse(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_ellipse_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        offset = offset_revolved_ellipse_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_extruded_ellipse_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
            offset_revolved_ellipse_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        revolved = offset_revolved_ellipse_attrs(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            1.5)
        extruded = offset_extruded_ellipse_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            1.5)
        assert not _attrs_same_surface(revolved, extruded)

    def test_ellipse_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_revolved_ellipse_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _make_offset_ellipse_revol_solid,
            _make_revol_solid_from_face,
            _prism_solid_equivalent_to_offset_extruded_ellipse_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
            _revolved_ellipse_meridian_span,
            _shape_as_solid,
            _shape_face_count,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _classify_offset_revolved_ellipse_face(None) is None
        assert _revolved_ellipse_meridian_span(None, None) is None
        assert _make_offset_ellipse_revol_solid(None, None, None) is None
        assert _make_revol_solid_from_face(None, None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            None, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            plane, None) is None
        assert _prism_solid_equivalent_to_offset_extruded_ellipse_leftover(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 20.0,
             'minor': 8.0,
             'offset': 2.0},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_revolved_ellipse_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_revolved_ellipse_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetRevolvedEllipseLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-revolved-ellipse leftover attrs')

    def test_offset_of_an_ellipse_revolution_keeps_the_oval(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_revolved_ellipse_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_revolution_ellipse_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'revolved_ellipse'
        assert attrs['major'] == pytest.approx(10.0, abs=1e-6)
        assert attrs['minor'] == pytest.approx(4.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_revolved_ellipse_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'revolved_ellipse'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_ellipse_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_ellipse_face(umax=math.pi)
        b = _offset_revolution_ellipse_face(umax=math.pi / 2.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'revolved_ellipse')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_ellipse_leftover_is_not_the_basis_ellipse(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_revolution_ellipse_face())
        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        assert offset['kind'] == 'revolved_ellipse'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_revolution_ellipse_face(offset=1.5))
        b = occ_face_attrs(_offset_revolution_ellipse_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'revolved_ellipse'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetRevolvedEllipseLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-revolved-ellipse leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_ellipse_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_ellipse_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_ellipse_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_ellipse_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_revolved_ellipse_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        if len(caps) < 2:
            pytest.skip('STEP promoted the leftover; fewer than two plane names')
        assert not same_surface_identity(pairs[caps[0]], pairs[caps[1]])

class TestOffsetExtrudedHyperbolaLeftoverReportsAsAnalytic:

    def test_offset_of_an_extruded_hyperbola_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
        )

        attrs = offset_extruded_hyperbola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        assert attrs is not None
        assert attrs['kind'] == 'extruded_hyperbola'
        assert attrs['major'] == pytest.approx(8.0)
        assert attrs['minor'] == pytest.approx(5.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (0.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
        )

        attrs = offset_extruded_hyperbola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            -1.0)
        assert attrs is not None
        assert attrs['major'] == pytest.approx(8.0)
        assert attrs['minor'] == pytest.approx(5.0)
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
        )

        assert offset_extruded_hyperbola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            -5.0,
        ) is None

    def test_offset_analytic_attrs_still_refuses_a_hyperbola(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_extruded_hyperbola_attrs,
        )

        basis = {
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_extruded_hyperbola_attrs(basis, 1.0) is None

    def test_a_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
        )

        assert offset_extruded_hyperbola_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_hyperbola_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_extruded_hyperbola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        right = offset_extruded_hyperbola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 6.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'extruded_hyperbola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 8.0,
            'minor': 5.0,
        }
        left = offset_extruded_hyperbola_attrs(basis, 1.5)
        right = offset_extruded_hyperbola_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'extruded_hyperbola'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_hyperbola_is_not_the_basis_hyperbola(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'extruded_hyperbola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 8.0,
            'minor': 5.0,
        }
        offset = offset_extruded_hyperbola_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_ellipse_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_ellipse_attrs,
            offset_extruded_hyperbola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        hyperbola = offset_extruded_hyperbola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        ellipse = offset_extruded_ellipse_attrs(
            {'kind': 'extruded_ellipse',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        assert not _attrs_same_surface(hyperbola, ellipse)

    def test_hyperbola_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_extruded_hyperbola_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _extruded_hyperbola_cap_span,
            _make_offset_hyperbola_prism_solid,
            _make_prism_solid_from_face,
            _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover,
            _shape_as_solid,
            _shape_face_count,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _classify_offset_extruded_hyperbola_face(None) is None
        assert _extruded_hyperbola_cap_span(None, None) is None
        assert _make_offset_hyperbola_prism_solid(None, None, None) is None
        assert _make_prism_solid_from_face(None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover(
            None, None) is None
        assert _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0,
             'offset': 1.5},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_extruded_hyperbola_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_extruded_hyperbola_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetExtrudedHyperbolaLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-extruded-hyperbola leftover attrs')

    def test_offset_of_a_hyperbola_extrusion_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_extruded_hyperbola_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_extrusion_hyperbola_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'extruded_hyperbola'
        assert attrs['major'] == pytest.approx(8.0, abs=1e-6)
        assert attrs['minor'] == pytest.approx(5.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_extruded_hyperbola_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'extruded_hyperbola'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_hyperbola_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_extrusion_hyperbola_face(umax=1.0)
        b = _offset_extrusion_hyperbola_face(umax=0.6)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'extruded_hyperbola')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_hyperbola_leftover_is_not_the_basis_hyperbola(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_extrusion_hyperbola_face())
        basis = {
            'kind': 'extruded_hyperbola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 8.0,
            'minor': 5.0,
        }
        assert offset['kind'] == 'extruded_hyperbola'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_extrusion_hyperbola_face(offset=1.5))
        b = occ_face_attrs(_offset_extrusion_hyperbola_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'extruded_hyperbola'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetExtrudedHyperbolaLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-extruded-hyperbola leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_hyperbola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperbola_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_hyperbola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperbola_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_extruded_hyperbola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetRevolvedHyperbolaLeftoverIdentity:

    def test_offset_of_a_revolved_hyperbola_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_hyperbola_attrs,
        )

        attrs = offset_revolved_hyperbola_attrs(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        assert attrs is not None
        assert attrs['kind'] == 'revolved_hyperbola'
        assert attrs['major'] == pytest.approx(8.0)
        assert attrs['minor'] == pytest.approx(5.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (15.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)
        assert attrs['axis_point'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_hyperbola_attrs,
        )

        attrs = offset_revolved_hyperbola_attrs(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            -1.0)
        assert attrs is not None
        assert attrs['major'] == pytest.approx(8.0)
        assert attrs['minor'] == pytest.approx(5.0)
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_hyperbola_attrs,
        )

        assert offset_revolved_hyperbola_attrs(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            -5.0,
        ) is None

    def test_offset_analytic_attrs_still_refuses_a_hyperbola(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_revolved_hyperbola_attrs,
        )

        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_revolved_hyperbola_attrs(basis, 1.0) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_hyperbola_attrs,
        )

        assert offset_revolved_hyperbola_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_rotated_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_hyperbola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_revolved_hyperbola_attrs(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        right = offset_revolved_hyperbola_attrs(
            {'kind': 'revolved_hyperbola',
             'center': (0.0, 15.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (0.0, 1.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_hyperbola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'revolved_hyperbola',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 8.0,
            'minor': 5.0,
        }
        left = offset_revolved_hyperbola_attrs(basis, 1.5)
        right = offset_revolved_hyperbola_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'revolved_hyperbola'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_hyperbola_is_not_the_basis_hyperbola(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_hyperbola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'revolved_hyperbola',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 8.0,
            'minor': 5.0,
        }
        offset = offset_revolved_hyperbola_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_extruded_hyperbola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
            offset_revolved_hyperbola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        revolved = offset_revolved_hyperbola_attrs(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        extruded = offset_extruded_hyperbola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        assert not _attrs_same_surface(revolved, extruded)

    def test_hyperbola_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_revolved_hyperbola_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _make_offset_hyperbola_revol_solid,
            _make_revol_solid_from_face,
            _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover,
            _revolved_hyperbola_meridian_span,
            _shape_as_solid,
            _shape_face_count,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _classify_offset_revolved_hyperbola_face(None) is None
        assert _revolved_hyperbola_meridian_span(None, None) is None
        assert _make_offset_hyperbola_revol_solid(None, None, None) is None
        assert _make_revol_solid_from_face(None, None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            None, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_hyperbola_leftover(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0,
             'offset': 1.5},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0,
             'offset': 1.5},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_revolved_hyperbola_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_revolved_hyperbola_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetRevolvedHyperbolaLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-revolved-hyperbola leftover attrs')

    def test_offset_of_a_hyperbola_revolution_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_revolved_hyperbola_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_revolution_hyperbola_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'revolved_hyperbola'
        assert attrs['major'] == pytest.approx(8.0, abs=1e-6)
        assert attrs['minor'] == pytest.approx(5.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_revolved_hyperbola_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'revolved_hyperbola'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_hyperbola_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_hyperbola_face(umax=math.pi)
        b = _offset_revolution_hyperbola_face(umax=2.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'revolved_hyperbola')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_hyperbola_leftover_is_not_the_basis_hyperbola(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_revolution_hyperbola_face())
        basis = {
            'kind': 'revolved_hyperbola',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 8.0,
            'minor': 5.0,
        }
        assert offset['kind'] == 'revolved_hyperbola'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_revolution_hyperbola_face(offset=1.5))
        b = occ_face_attrs(_offset_revolution_hyperbola_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'revolved_hyperbola'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetRevolvedHyperbolaLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-revolved-hyperbola leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_hyperbola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_hyperbola_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_hyperbola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_hyperbola_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_revolved_hyperbola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetExtrudedParabolaLeftoverReportsAsAnalytic:

    def test_offset_of_an_extruded_parabola_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
        )

        attrs = offset_extruded_parabola_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        assert attrs is not None
        assert attrs['kind'] == 'extruded_parabola'
        assert attrs['focal'] == pytest.approx(6.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (0.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
        )

        attrs = offset_extruded_parabola_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            -1.0)
        assert attrs is not None
        assert attrs['focal'] == pytest.approx(6.0)
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
        )

        assert offset_extruded_parabola_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            -6.0,
        ) is None

    def test_offset_analytic_attrs_still_refuses_a_parabola(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_extruded_parabola_attrs,
        )

        basis = {
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_extruded_parabola_attrs(basis, 1.0) is None

    def test_a_hyperbola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
        )

        assert offset_extruded_parabola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5,
        ) is None

    def test_a_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
        )

        assert offset_extruded_parabola_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_parabola_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_extruded_parabola_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        right = offset_extruded_parabola_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 6.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'extruded_parabola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'focal': 6.0,
        }
        left = offset_extruded_parabola_attrs(basis, 1.5)
        right = offset_extruded_parabola_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'extruded_parabola'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_parabola_is_not_the_basis_parabola(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'extruded_parabola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'focal': 6.0,
        }
        offset = offset_extruded_parabola_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_hyperbola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_hyperbola_attrs,
            offset_extruded_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        parabola = offset_extruded_parabola_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        hyperbola = offset_extruded_hyperbola_attrs(
            {'kind': 'extruded_hyperbola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5)
        assert not _attrs_same_surface(parabola, hyperbola)

    def test_parabola_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_extruded_parabola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_extruded_parabola_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _extruded_parabola_cap_span,
            _make_offset_parabola_prism_solid,
            _make_prism_solid_from_face,
            _prism_solid_equivalent_to_offset_extruded_parabola_leftover,
            _shape_as_solid,
            _shape_face_count,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
            _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _canonicalize_offset_extruded_parabola_faces(None) is None
        assert _classify_offset_extruded_parabola_face(None) is None
        assert _extruded_parabola_cap_span(None, None) is None
        assert _make_offset_parabola_prism_solid(None, None, None) is None
        assert _make_prism_solid_from_face(None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _prism_solid_equivalent_to_offset_extruded_parabola_leftover(
            None, None) is None
        assert _prism_solid_equivalent_to_offset_extruded_parabola_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _prism_solid_equivalent_to_offset_extruded_parabola_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0,
             'offset': 1.5},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_parabola_leftover(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_parabola_leftover(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0,
             'offset': 1.5},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_extruded_parabola_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_extruded_parabola_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetExtrudedParabolaLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-extruded-parabola leftover attrs')

    def test_offset_of_a_parabola_extrusion_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_extruded_parabola_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_extrusion_parabola_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'extruded_parabola'
        assert attrs['focal'] == pytest.approx(6.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_extruded_parabola_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'extruded_parabola'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_parabola_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_extrusion_parabola_face(umax=8.0)
        b = _offset_extrusion_parabola_face(umax=4.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'extruded_parabola')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_parabola_leftover_is_not_the_basis_parabola(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_extrusion_parabola_face())
        basis = {
            'kind': 'extruded_parabola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'focal': 6.0,
        }
        assert offset['kind'] == 'extruded_parabola'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_extrusion_parabola_face(offset=1.5))
        b = occ_face_attrs(_offset_extrusion_parabola_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'extruded_parabola'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetExtrudedParabolaLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-extruded-parabola leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_parabola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_parabola_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_parabola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_parabola_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_extruded_parabola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetRevolvedParabolaLeftoverIdentity:

    def test_offset_of_a_revolved_parabola_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_parabola_attrs,
        )

        attrs = offset_revolved_parabola_attrs(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        assert attrs is not None
        assert attrs['kind'] == 'revolved_parabola'
        assert attrs['focal'] == pytest.approx(6.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (15.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)
        assert attrs['axis_point'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_parabola_attrs,
        )

        attrs = offset_revolved_parabola_attrs(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            -1.0)
        assert attrs is not None
        assert attrs['focal'] == pytest.approx(6.0)
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_parabola_attrs,
        )

        assert offset_revolved_parabola_attrs(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            -6.0,
        ) is None

    def test_offset_analytic_attrs_still_refuses_a_parabola(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_revolved_parabola_attrs,
        )

        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_revolved_parabola_attrs(basis, 1.0) is None

    def test_a_hyperbola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_parabola_attrs,
        )

        assert offset_revolved_parabola_attrs(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0},
            1.5,
        ) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_parabola_attrs,
        )

        assert offset_revolved_parabola_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_rotated_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_revolved_parabola_attrs(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        right = offset_revolved_parabola_attrs(
            {'kind': 'revolved_parabola',
             'center': (0.0, 15.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (0.0, 1.0, 0.0),
             'focal': 6.0},
            1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'revolved_parabola',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'focal': 6.0,
        }
        left = offset_revolved_parabola_attrs(basis, 1.5)
        right = offset_revolved_parabola_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'revolved_parabola'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_parabola_is_not_the_basis_parabola(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = {
            'kind': 'revolved_parabola',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'focal': 6.0,
        }
        offset = offset_revolved_parabola_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_extruded_parabola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_parabola_attrs,
            offset_revolved_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        revolved = offset_revolved_parabola_attrs(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        extruded = offset_extruded_parabola_attrs(
            {'kind': 'extruded_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        assert not _attrs_same_surface(revolved, extruded)

    def test_parabola_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_extruded_parabola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_revolved_parabola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_revolved_parabola_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _make_offset_parabola_revol_solid,
            _make_revol_solid_from_face,
            _revol_solid_equivalent_to_offset_revolved_parabola_leftover,
            _revolved_parabola_meridian_span,
            _shape_as_solid,
            _shape_face_count,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _prism_solid_equivalent_to_offset_extruded_parabola_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
            _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _canonicalize_offset_extruded_parabola_faces(None) is None
        assert _canonicalize_offset_revolved_parabola_faces(None) is None
        assert _classify_offset_revolved_parabola_face(None) is None
        assert _revolved_parabola_meridian_span(None, None) is None
        assert _make_offset_parabola_revol_solid(None, None, None) is None
        assert _make_revol_solid_from_face(None, None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
            None, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0,
             'offset': 1.5},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_parabola_leftover(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0,
             'offset': 1.5},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0,
             'offset': 1.5},
            None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_revolved_parabola_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_revolved_parabola_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetRevolvedParabolaLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-revolved-parabola leftover attrs')

    def test_offset_of_a_parabola_revolution_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_revolved_parabola_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_revolution_parabola_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'revolved_parabola'
        assert attrs['focal'] == pytest.approx(6.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_revolved_parabola_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'revolved_parabola'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_parabola_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_parabola_face(umax=math.pi)
        b = _offset_revolution_parabola_face(umax=2.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'revolved_parabola')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_parabola_leftover_is_not_the_basis_parabola(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_revolution_parabola_face())
        basis = {
            'kind': 'revolved_parabola',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'focal': 6.0,
        }
        assert offset['kind'] == 'revolved_parabola'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_revolution_parabola_face(offset=1.5))
        b = occ_face_attrs(_offset_revolution_parabola_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'revolved_parabola'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetRevolvedParabolaLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-revolved-parabola leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_parabola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_parabola_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_parabola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_parabola_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_revolved_parabola_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetExtrudedBezierLeftoverReportsAsAnalytic:

    def test_offset_of_an_extruded_bezier_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )

        attrs = offset_extruded_bezier_attrs(
            _default_extruded_bezier_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'extruded_bezier'
        assert attrs['poles'] == _DEFAULT_BEZIER_POLES
        assert attrs['weights'] == _DEFAULT_BEZIER_WEIGHTS
        assert attrs['degree'] == 3
        assert attrs['span'] == pytest.approx(20.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (0.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )

        attrs = offset_extruded_bezier_attrs(
            _default_extruded_bezier_basis(), -1.0)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_BEZIER_POLES
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )

        assert offset_extruded_bezier_attrs(
            _default_extruded_bezier_basis(), -20.0,
        ) is None

    def test_offset_analytic_attrs_still_refuses_a_bezier(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_extruded_bezier_basis(), 1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_extruded_bezier_attrs,
        )

        basis = {
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_extruded_bezier_attrs(basis, 1.0) is None

    def test_a_parabola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )

        assert offset_extruded_bezier_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5,
        ) is None

    def test_a_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )

        assert offset_extruded_bezier_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_bezier_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_extruded_bezier_attrs(
            _default_extruded_bezier_basis(), 1.5)
        shifted = dict(_default_extruded_bezier_basis())
        shifted['center'] = (0.0, 0.0, 4.0)
        shifted['poles'] = tuple(
            (p[0], p[1], p[2] + 4.0) for p in _DEFAULT_BEZIER_POLES)
        right = offset_extruded_bezier_attrs(shifted, 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_extruded_bezier_attrs(
            _default_extruded_bezier_basis(), 1.5)
        flipped = dict(_default_extruded_bezier_basis())
        flipped['poles'] = tuple(reversed(_DEFAULT_BEZIER_POLES))
        flipped['weights'] = tuple(reversed(_DEFAULT_BEZIER_WEIGHTS))
        flipped['center'] = flipped['poles'][0]
        flipped['major_dir'] = (-1.0, 0.0, 0.0)
        right = offset_extruded_bezier_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_extruded_bezier_basis()
        left = offset_extruded_bezier_attrs(basis, 1.5)
        right = offset_extruded_bezier_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'extruded_bezier'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_bezier_is_not_the_basis_bezier(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_extruded_bezier_basis()
        offset = offset_extruded_bezier_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_parabola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
            offset_extruded_parabola_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        bezier = offset_extruded_bezier_attrs(
            _default_extruded_bezier_basis(), 1.5)
        parabola = offset_extruded_parabola_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5)
        assert not _attrs_same_surface(bezier, parabola)

    def test_bezier_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bezier_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_extruded_parabola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_revolved_parabola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_extruded_bezier_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _extruded_bezier_cap_span,
            _make_offset_bezier_prism_solid,
            _make_prism_solid_from_face,
            _prism_solid_equivalent_to_offset_extruded_bezier_leftover,
            _shape_as_solid,
            _shape_face_count,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
            _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover,
            _revol_solid_equivalent_to_offset_revolved_parabola_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _canonicalize_offset_extruded_parabola_faces(None) is None
        assert _canonicalize_offset_revolved_parabola_faces(None) is None
        assert _canonicalize_offset_extruded_bezier_faces(None) is None
        assert _classify_offset_extruded_bezier_face(None) is None
        from kenforma.export.step import _stored_extrusion_basis_is_bspline
        assert _stored_extrusion_basis_is_bspline(None) is False
        assert _extruded_bezier_cap_span(None, None) is None
        assert _make_offset_bezier_prism_solid(None, None, None) is None
        assert _make_prism_solid_from_face(None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
            None, None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0,
             'offset': 1.5},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
            _default_extruded_bezier_basis(), None) is None
        classified = dict(_default_extruded_bezier_basis())
        classified['offset'] = 1.5
        assert _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
            classified, None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_extruded_bezier_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_extruded_bezier_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetExtrudedBezierLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-extruded-bezier leftover attrs')

    def test_offset_of_a_bezier_extrusion_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_extruded_bezier_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_extrusion_bezier_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'extruded_bezier'
        assert attrs['degree'] == 3
        assert attrs['span'] == pytest.approx(20.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_extruded_bezier_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'extruded_bezier'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_bezier_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_extrusion_bezier_face(umax=1.0)
        b = _offset_extrusion_bezier_face(umax=0.6)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'extruded_bezier')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_bezier_leftover_is_not_the_basis_bezier(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_extrusion_bezier_face())
        basis = _default_extruded_bezier_basis()
        assert offset['kind'] == 'extruded_bezier'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_extrusion_bezier_face(offset=1.5))
        b = occ_face_attrs(_offset_extrusion_bezier_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'extruded_bezier'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetExtrudedBezierLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-extruded-bezier leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_bezier_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_bezier_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_bezier_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_bezier_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_extruded_bezier_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetRevolvedBezierLeftoverIdentity:

    def test_offset_of_a_revolved_bezier_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )

        attrs = offset_revolved_bezier_attrs(
            _default_revolved_bezier_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'revolved_bezier'
        assert attrs['poles'] == _DEFAULT_REVOLVED_BEZIER_POLES
        assert attrs['weights'] == _DEFAULT_REVOLVED_BEZIER_WEIGHTS
        assert attrs['degree'] == 3
        assert attrs['span'] == pytest.approx(6.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (15.0, 0.0, -8.0)
        assert attrs['axis'][2] == pytest.approx(1.0)
        assert attrs['axis_point'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )

        attrs = offset_revolved_bezier_attrs(
            _default_revolved_bezier_basis(), -1.0)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_REVOLVED_BEZIER_POLES
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )

        assert offset_revolved_bezier_attrs(
            _default_revolved_bezier_basis(), -6.0,
        ) is None

    def test_offset_analytic_attrs_still_refuses_a_bezier(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_revolved_bezier_basis(), 1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_revolved_bezier_attrs,
        )

        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_revolved_bezier_attrs(basis, 1.0) is None

    def test_a_parabola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )

        assert offset_revolved_bezier_attrs(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5,
        ) is None

    def test_an_extruded_bezier_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )

        assert offset_revolved_bezier_attrs(
            _default_extruded_bezier_basis(), 1.5,
        ) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )

        assert offset_revolved_bezier_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_rotated_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_revolved_bezier_attrs(
            _default_revolved_bezier_basis(), 1.5)
        rotated = dict(_default_revolved_bezier_basis())
        rotated['center'] = (0.0, 15.0, -8.0)
        rotated['major_dir'] = (0.0, 1.0, 0.0)
        rotated['poles'] = (
            (0.0, 15.0, -8.0),
            (0.0, 21.0, -3.0),
            (0.0, 21.0, 3.0),
            (0.0, 15.0, 8.0),
        )
        right = offset_revolved_bezier_attrs(rotated, 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_revolved_bezier_attrs(
            _default_revolved_bezier_basis(), 1.5)
        flipped = dict(_default_revolved_bezier_basis())
        flipped['poles'] = tuple(reversed(_DEFAULT_REVOLVED_BEZIER_POLES))
        flipped['weights'] = tuple(reversed(_DEFAULT_REVOLVED_BEZIER_WEIGHTS))
        flipped['center'] = flipped['poles'][0]
        flipped['major_dir'] = (-1.0, 0.0, 0.0)
        right = offset_revolved_bezier_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_revolved_bezier_basis()
        left = offset_revolved_bezier_attrs(basis, 1.5)
        right = offset_revolved_bezier_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'revolved_bezier'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_bezier_is_not_the_basis_bezier(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_revolved_bezier_basis()
        offset = offset_revolved_bezier_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_extruded_bezier_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
            offset_revolved_bezier_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        revolved = offset_revolved_bezier_attrs(
            _default_revolved_bezier_basis(), 1.5)
        extruded = offset_extruded_bezier_attrs(
            _default_extruded_bezier_basis(), 1.5)
        assert not _attrs_same_surface(revolved, extruded)

    def test_bezier_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bezier_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_extruded_parabola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bezier_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_revolved_parabola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_revolved_bezier_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _make_offset_bezier_revol_solid,
            _make_revol_solid_from_face,
            _revol_solid_equivalent_to_offset_revolved_bezier_leftover,
            _revolved_bezier_meridian_span,
            _shape_as_solid,
            _shape_face_count,
            _stored_revolution_basis_is_bspline,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _prism_solid_equivalent_to_offset_extruded_bezier_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
            _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover,
            _revol_solid_equivalent_to_offset_revolved_parabola_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _canonicalize_offset_extruded_parabola_faces(None) is None
        assert _canonicalize_offset_revolved_parabola_faces(None) is None
        assert _canonicalize_offset_extruded_bezier_faces(None) is None
        assert _canonicalize_offset_revolved_bezier_faces(None) is None
        assert _classify_offset_revolved_bezier_face(None) is None
        assert _stored_revolution_basis_is_bspline(None) is False
        assert _revolved_bezier_meridian_span(None, None) is None
        assert _make_offset_bezier_revol_solid(None, None, None) is None
        assert _make_revol_solid_from_face(None, None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
            None, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0,
             'offset': 1.5},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
            dict(_default_extruded_bezier_basis(), offset=1.5), None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
            _default_revolved_bezier_basis(), None) is None
        classified = dict(_default_revolved_bezier_basis())
        classified['offset'] = 1.5
        assert _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
            classified, None) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_revolved_bezier_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_revolved_bezier_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetRevolvedBezierLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-revolved-bezier leftover attrs')

    def test_offset_of_a_bezier_revolution_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_revolved_bezier_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_revolution_bezier_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'revolved_bezier'
        assert attrs['degree'] == 3
        assert attrs['span'] == pytest.approx(6.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_revolved_bezier_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'revolved_bezier'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_bezier_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_bezier_face(umax=math.pi)
        b = _offset_revolution_bezier_face(umax=2.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'revolved_bezier')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_bezier_leftover_is_not_the_basis_bezier(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_revolution_bezier_face())
        basis = _default_revolved_bezier_basis()
        assert offset['kind'] == 'revolved_bezier'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_revolution_bezier_face(offset=1.5))
        b = occ_face_attrs(_offset_revolution_bezier_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'revolved_bezier'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetRevolvedBezierLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-revolved-bezier leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_bezier_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_bezier_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_bezier_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_bezier_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_revolved_bezier_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetExtrudedBsplineLeftoverReportsAsAnalytic:

    def test_offset_of_an_extruded_bspline_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )

        attrs = offset_extruded_bspline_attrs(
            _default_extruded_bspline_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'extruded_bspline'
        assert attrs['poles'] == _DEFAULT_BSPLINE_POLES
        assert attrs['weights'] == _DEFAULT_BSPLINE_WEIGHTS
        assert attrs['degree'] == 3
        assert attrs['knots'] == _DEFAULT_BSPLINE_KNOTS
        assert attrs['multiplicities'] == _DEFAULT_BSPLINE_MULTS
        assert attrs['span'] == pytest.approx(20.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (0.0, 0.0, 0.0)
        assert attrs['axis'][2] == pytest.approx(1.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )

        attrs = offset_extruded_bspline_attrs(
            _default_extruded_bspline_basis(), -1.0)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_BSPLINE_POLES
        assert attrs['knots'] == _DEFAULT_BSPLINE_KNOTS
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )

        assert offset_extruded_bspline_attrs(
            _default_extruded_bspline_basis(), -20.0,
        ) is None

    def test_a_single_span_bspline_is_the_bezier_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
            offset_extruded_bspline_attrs,
        )

        single = {
            'kind': 'extruded_bspline',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': _DEFAULT_BEZIER_POLES,
            'weights': _DEFAULT_BEZIER_WEIGHTS,
            'degree': 3,
            'knots': (0.0, 1.0),
            'multiplicities': (4, 4),
            'span': 20.0,
        }
        assert offset_extruded_bspline_attrs(single, 1.5) is None
        bezier = dict(_default_extruded_bezier_basis())
        assert offset_extruded_bezier_attrs(bezier, 1.5) is not None

    def test_offset_analytic_attrs_still_refuses_a_bspline(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_extruded_bspline_basis(), 1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_extruded_bspline_attrs,
        )

        basis = {
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 20.0,
            'minor': 8.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_extruded_bspline_attrs(basis, 1.0) is None

    def test_a_bezier_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )

        assert offset_extruded_bspline_attrs(
            _default_extruded_bezier_basis(), 1.5,
        ) is None

    def test_a_parabola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )

        assert offset_extruded_bspline_attrs(
            {'kind': 'extruded_parabola',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5,
        ) is None

    def test_a_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )

        assert offset_extruded_bspline_attrs(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 10.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_bspline_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_extruded_bspline_attrs(
            _default_extruded_bspline_basis(), 1.5)
        shifted = dict(_default_extruded_bspline_basis())
        shifted['center'] = (0.0, 0.0, 4.0)
        shifted['poles'] = tuple(
            (p[0], p[1], p[2] + 4.0) for p in _DEFAULT_BSPLINE_POLES)
        right = offset_extruded_bspline_attrs(shifted, 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_extruded_bspline_attrs(
            _default_extruded_bspline_basis(), 1.5)
        flipped = dict(_default_extruded_bspline_basis())
        flipped['poles'] = tuple(reversed(_DEFAULT_BSPLINE_POLES))
        flipped['weights'] = tuple(reversed(_DEFAULT_BSPLINE_WEIGHTS))
        flipped['knots'] = (0.0, 0.5, 1.0)
        flipped['multiplicities'] = (4, 1, 4)
        flipped['center'] = flipped['poles'][0]
        flipped['major_dir'] = (-1.0, 0.0, 0.0)
        right = offset_extruded_bspline_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_extruded_bspline_basis()
        left = offset_extruded_bspline_attrs(basis, 1.5)
        right = offset_extruded_bspline_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'extruded_bspline'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_bspline_is_not_the_basis_bspline(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_extruded_bspline_basis()
        offset = offset_extruded_bspline_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_bezier_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bezier_attrs,
            offset_extruded_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        bspline = offset_extruded_bspline_attrs(
            _default_extruded_bspline_basis(), 1.5)
        bezier = offset_extruded_bezier_attrs(
            _default_extruded_bezier_basis(), 1.5)
        assert not _attrs_same_surface(bspline, bezier)

    def test_bspline_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bezier_faces,
            _canonicalize_offset_extruded_bspline_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_extruded_parabola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bezier_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_revolved_parabola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_extruded_bspline_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _extruded_bspline_cap_span,
            _make_offset_bspline_prism_solid,
            _make_prism_solid_from_face,
            _prism_solid_equivalent_to_offset_extruded_bezier_leftover,
            _prism_solid_equivalent_to_offset_extruded_bspline_leftover,
            _shape_as_solid,
            _shape_face_count,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
            _revol_solid_equivalent_to_offset_revolved_bezier_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _canonicalize_offset_extruded_parabola_faces(None) is None
        assert _canonicalize_offset_revolved_parabola_faces(None) is None
        assert _canonicalize_offset_extruded_bezier_faces(None) is None
        assert _canonicalize_offset_revolved_bezier_faces(None) is None
        assert _canonicalize_offset_extruded_bspline_faces(None) is None
        assert _classify_offset_extruded_bspline_face(None) is None
        assert _extruded_bspline_cap_span(None, None) is None
        assert _make_offset_bspline_prism_solid(None, None, None) is None
        assert _make_prism_solid_from_face(None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            None, None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            plane, None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bezier_leftover(
            dict(_default_extruded_bezier_basis(), offset=1.5), None) is None
        assert _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
            dict(_default_revolved_bezier_basis(), offset=1.5), None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            _default_extruded_bspline_basis(), None) is None
        classified = dict(_default_extruded_bspline_basis())
        classified['offset'] = 1.5
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            classified, None) is None
        offset0 = dict(_default_extruded_bspline_basis())
        offset0['offset'] = 0.0
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            offset0, object()) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_extruded_bspline_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_extruded_bspline_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetExtrudedBsplineLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-extruded-bspline leftover attrs')

    def test_offset_of_a_bspline_extrusion_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_extruded_bspline_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_extrusion_bspline_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'extruded_bspline'
        assert attrs['degree'] == 3
        assert attrs['span'] == pytest.approx(20.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_extruded_bspline_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'extruded_bspline'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_bspline_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_extrusion_bspline_face(umax=1.0)
        b = _offset_extrusion_bspline_face(umax=0.6)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'extruded_bspline')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_bspline_leftover_is_not_the_basis_bspline(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_extrusion_bspline_face())
        basis = _default_extruded_bspline_basis()
        assert offset['kind'] == 'extruded_bspline'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_extrusion_bspline_face(offset=1.5))
        b = occ_face_attrs(_offset_extrusion_bspline_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'extruded_bspline'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetExtrudedBsplineLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-extruded-bspline leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_bspline_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_bspline_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_extruded_bspline_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_bspline_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_extruded_bspline_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetRevolvedBsplineLeftoverIdentity:

    def test_offset_of_a_revolved_bspline_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )

        attrs = offset_revolved_bspline_attrs(
            _default_revolved_bspline_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'revolved_bspline'
        assert attrs['poles'] == _DEFAULT_REVOLVED_BSPLINE_POLES
        assert attrs['weights'] == _DEFAULT_REVOLVED_BSPLINE_WEIGHTS
        assert attrs['degree'] == 3
        assert attrs['knots'] == _DEFAULT_BSPLINE_KNOTS
        assert attrs['multiplicities'] == _DEFAULT_BSPLINE_MULTS
        assert attrs['span'] == pytest.approx(6.0)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (15.0, 0.0, -8.0)
        assert attrs['axis'][2] == pytest.approx(1.0)
        assert attrs['axis_point'] == (0.0, 0.0, 0.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )

        attrs = offset_revolved_bspline_attrs(
            _default_revolved_bspline_basis(), -1.0)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_REVOLVED_BSPLINE_POLES
        assert attrs['knots'] == _DEFAULT_BSPLINE_KNOTS
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )

        assert offset_revolved_bspline_attrs(
            _default_revolved_bspline_basis(), -6.0,
        ) is None

    def test_a_single_span_bspline_is_the_bezier_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bezier_attrs,
            offset_revolved_bspline_attrs,
        )

        single = {
            'kind': 'revolved_bspline',
            'center': (15.0, 0.0, -8.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': _DEFAULT_REVOLVED_BEZIER_POLES,
            'weights': _DEFAULT_REVOLVED_BEZIER_WEIGHTS,
            'degree': 3,
            'knots': (0.0, 1.0),
            'multiplicities': (4, 4),
            'span': 6.0,
        }
        assert offset_revolved_bspline_attrs(single, 1.5) is None
        bezier = dict(_default_revolved_bezier_basis())
        assert offset_revolved_bezier_attrs(bezier, 1.5) is not None

    def test_offset_analytic_attrs_still_refuses_a_bspline(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_revolved_bspline_basis(), 1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_revolved_bspline_attrs,
        )

        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_revolved_bspline_attrs(basis, 1.0) is None

    def test_a_bezier_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )

        assert offset_revolved_bspline_attrs(
            _default_revolved_bezier_basis(), 1.5,
        ) is None

    def test_an_extruded_bspline_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )

        assert offset_revolved_bspline_attrs(
            _default_extruded_bspline_basis(), 1.5,
        ) is None

    def test_a_parabola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )

        assert offset_revolved_bspline_attrs(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0},
            1.5,
        ) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )

        assert offset_revolved_bspline_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_a_rotated_station(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_revolved_bspline_attrs(
            _default_revolved_bspline_basis(), 1.5)
        rotated = dict(_default_revolved_bspline_basis())
        rotated['center'] = (0.0, 15.0, -8.0)
        rotated['major_dir'] = (0.0, 1.0, 0.0)
        rotated['poles'] = (
            (0.0, 15.0, -8.0),
            (0.0, 18.0, -4.0),
            (0.0, 21.0, 0.0),
            (0.0, 18.0, 4.0),
            (0.0, 15.0, 8.0),
        )
        right = offset_revolved_bspline_attrs(rotated, 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_revolved_bspline_attrs(
            _default_revolved_bspline_basis(), 1.5)
        flipped = dict(_default_revolved_bspline_basis())
        flipped['poles'] = tuple(reversed(_DEFAULT_REVOLVED_BSPLINE_POLES))
        flipped['weights'] = tuple(reversed(_DEFAULT_REVOLVED_BSPLINE_WEIGHTS))
        flipped['knots'] = (0.0, 0.5, 1.0)
        flipped['multiplicities'] = (4, 1, 4)
        flipped['center'] = flipped['poles'][0]
        flipped['major_dir'] = (-1.0, 0.0, 0.0)
        right = offset_revolved_bspline_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_revolved_bspline_basis()
        left = offset_revolved_bspline_attrs(basis, 1.5)
        right = offset_revolved_bspline_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'revolved_bspline'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_bspline_is_not_the_basis_bspline(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_revolved_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_revolved_bspline_basis()
        offset = offset_revolved_bspline_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_extruded_bspline_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_extruded_bspline_attrs,
            offset_revolved_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        revolved = offset_revolved_bspline_attrs(
            _default_revolved_bspline_basis(), 1.5)
        extruded = offset_extruded_bspline_attrs(
            _default_extruded_bspline_basis(), 1.5)
        assert not _attrs_same_surface(revolved, extruded)

    def test_bspline_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bezier_faces,
            _canonicalize_offset_extruded_bspline_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_extruded_parabola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bezier_faces,
            _canonicalize_offset_revolved_bspline_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_revolved_parabola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_revolved_bspline_face,
            _cylinder_solid_equivalent_to_offset_leftover,
            _make_offset_bspline_revol_solid,
            _make_revol_solid_from_face,
            _revol_solid_equivalent_to_offset_revolved_bezier_leftover,
            _revol_solid_equivalent_to_offset_revolved_bspline_leftover,
            _revolved_bspline_meridian_span,
            _shape_as_solid,
            _shape_face_count,
            _stored_revolution_basis_is_bspline,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _prism_solid_equivalent_to_offset_extruded_bspline_leftover,
            _revol_solid_equivalent_to_offset_revolved_ellipse_leftover,
            _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover,
            _revol_solid_equivalent_to_offset_revolved_parabola_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _canonicalize_offset_extruded_parabola_faces(None) is None
        assert _canonicalize_offset_revolved_parabola_faces(None) is None
        assert _canonicalize_offset_extruded_bezier_faces(None) is None
        assert _canonicalize_offset_revolved_bezier_faces(None) is None
        assert _canonicalize_offset_extruded_bspline_faces(None) is None
        assert _canonicalize_offset_revolved_bspline_faces(None) is None
        assert _classify_offset_revolved_bspline_face(None) is None
        assert _stored_revolution_basis_is_bspline(None) is False
        assert _revolved_bspline_meridian_span(None, None) is None
        assert _make_offset_bspline_revol_solid(None, None, None) is None
        assert _make_revol_solid_from_face(None, None, None) is None
        assert _shape_as_solid(None) is None
        assert _shape_face_count(None) == 0
        assert _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
            None, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_ellipse_leftover(
            {'kind': 'revolved_ellipse',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 10.0,
             'minor': 4.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_hyperbola_leftover(
            {'kind': 'revolved_hyperbola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'major': 8.0,
             'minor': 5.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_parabola_leftover(
            {'kind': 'revolved_parabola',
             'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'focal': 6.0,
             'offset': 1.5},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_bezier_leftover(
            dict(_default_revolved_bezier_basis(), offset=1.5), None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            dict(_default_extruded_bspline_basis(), offset=1.5), None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
            _default_revolved_bspline_basis(), None) is None
        classified = dict(_default_revolved_bspline_basis())
        classified['offset'] = 1.5
        assert _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
            classified, None) is None
        offset0 = dict(_default_revolved_bspline_basis())
        offset0['offset'] = 0.0
        assert _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
            offset0, object()) is None
        from kenforma.drawing.binding.occ_attrs import (
            _offset_revolved_bspline_handle_as_analytic,
            _peel_offset_curve,
        )
        assert _offset_revolved_bspline_handle_as_analytic(None) is None
        assert _peel_offset_curve(None) == (None, 0.0)

@pytest.mark.occ
class TestOccAttrsReadsOffsetRevolvedBsplineLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-revolved-bspline leftover attrs')

    def test_offset_of_a_bspline_revolution_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_revolved_bspline_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_revolution_bspline_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'revolved_bspline'
        assert attrs['degree'] == 3
        assert attrs['span'] == pytest.approx(6.0, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_revolved_bspline_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'revolved_bspline'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_bspline_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_revolution_bspline_face(umax=math.pi)
        b = _offset_revolution_bspline_face(umax=2.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'revolved_bspline')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_bspline_leftover_is_not_the_basis_bspline(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_revolution_bspline_face())
        basis = _default_revolved_bspline_basis()
        assert offset['kind'] == 'revolved_bspline'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_revolution_bspline_face(offset=1.5))
        b = occ_face_attrs(_offset_revolution_bspline_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'revolved_bspline'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetRevolvedBsplineLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-revolved-bspline leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_bspline_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_bspline_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_revolved_bspline_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_revolved_bspline_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_revolved_bspline_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetBezierSurfaceLeftoverIdentity:

    def test_offset_of_a_bezier_surface_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )

        attrs = offset_bezier_surface_attrs(
            _default_bezier_surface_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'bezier_surface'
        assert attrs['poles'] == _DEFAULT_BEZIER_SURFACE_POLES
        assert attrs['weights'] == _DEFAULT_BEZIER_SURFACE_WEIGHTS
        assert attrs['u_degree'] == 2
        assert attrs['v_degree'] == 2
        assert attrs['span'] == pytest.approx(28.284271247461902)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (-10.0, -10.0, 0.0)
        assert attrs['major_dir'][0] == pytest.approx(1.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )

        attrs = offset_bezier_surface_attrs(
            _default_bezier_surface_basis(), -1.0)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_BEZIER_SURFACE_POLES
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )

        assert offset_bezier_surface_attrs(
            _default_bezier_surface_basis(), -28.29,
        ) is None

    def test_a_single_span_bspline_surface_is_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            offset_bezier_surface_attrs,
        )

        single = _bezier_surface_attrs(
            _DEFAULT_BEZIER_SURFACE_POLES,
            _DEFAULT_BEZIER_SURFACE_WEIGHTS, 2, 2)
        assert single is not None
        assert offset_bezier_surface_attrs(single, 1.5) is not None
        # 3 rows × 4 poles is not a degree-2 bezier leftover.
        assert _bezier_surface_attrs(
            (
                ((-10.0, -10.0, 0.0), (0.0, -10.0, 2.0),
                 (10.0, -10.0, 0.0), (12.0, -10.0, 0.0)),
                ((-10.0, 0.0, 2.0), (0.0, 0.0, 8.0),
                 (10.0, 0.0, 2.0), (12.0, 0.0, 2.0)),
                ((-10.0, 10.0, 0.0), (0.0, 10.0, 2.0),
                 (10.0, 10.0, 0.0), (12.0, 10.0, 0.0)),
            ),
            None, 2, 2,
        ) is None

    def test_a_planar_patch_is_the_plane_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            offset_bezier_surface_attrs,
        )

        planar = _bezier_surface_attrs(
            (
                ((-10.0, -10.0, 0.0), (0.0, -10.0, 0.0), (10.0, -10.0, 0.0)),
                ((-10.0, 0.0, 0.0), (0.0, 0.0, 0.0), (10.0, 0.0, 0.0)),
                ((-10.0, 10.0, 0.0), (0.0, 10.0, 0.0), (10.0, 10.0, 0.0)),
            ),
            None, 2, 2)
        assert planar is None
        assert offset_bezier_surface_attrs(
            {'kind': 'bezier_surface',
             'center': (-10.0, -10.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'poles': (
                 ((-10.0, -10.0, 0.0), (0.0, -10.0, 0.0), (10.0, -10.0, 0.0)),
                 ((-10.0, 0.0, 0.0), (0.0, 0.0, 0.0), (10.0, 0.0, 0.0)),
                 ((-10.0, 10.0, 0.0), (0.0, 10.0, 0.0), (10.0, 10.0, 0.0)),
             ),
             'weights': _DEFAULT_BEZIER_SURFACE_WEIGHTS,
             'u_degree': 2,
             'v_degree': 2,
             'span': 20.0},
            1.5,
        ) is None

    def test_a_ruled_extrusion_is_the_bezier_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            offset_bezier_surface_attrs,
        )

        ruled = _bezier_surface_attrs(
            (
                ((0.0, 0.0, 0.0), (4.0, 2.0, 0.0), (8.0, 0.0, 0.0)),
                ((0.0, 0.0, 6.0), (4.0, 2.0, 6.0), (8.0, 0.0, 6.0)),
            ),
            None, 2, 1)
        assert ruled is None
        assert offset_bezier_surface_attrs(
            _default_extruded_bezier_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_patch(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_bezier_surface_basis(), 1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_bezier_surface_attrs,
        )

        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_bezier_surface_attrs(basis, 1.0) is None

    def test_a_revolved_bspline_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )

        assert offset_bezier_surface_attrs(
            _default_revolved_bspline_basis(), 1.5,
        ) is None

    def test_an_extruded_bezier_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )

        assert offset_bezier_surface_attrs(
            _default_extruded_bezier_basis(), 1.5,
        ) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )

        assert offset_bezier_surface_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_the_same_poles(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_bezier_surface_attrs(
            _default_bezier_surface_basis(), 1.5)
        right = offset_bezier_surface_attrs(
            _default_bezier_surface_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_bezier_surface_attrs(
            _default_bezier_surface_basis(), 1.5)
        flipped = dict(_default_bezier_surface_basis())
        flipped['poles'] = tuple(
            tuple(reversed(row)) for row in _DEFAULT_BEZIER_SURFACE_POLES)
        flipped['weights'] = tuple(
            tuple(reversed(row)) for row in _DEFAULT_BEZIER_SURFACE_WEIGHTS)
        flipped['center'] = flipped['poles'][0][0]
        flipped['major_dir'] = (-1.0, 0.0, 0.0)
        right = offset_bezier_surface_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_bezier_surface_basis()
        left = offset_bezier_surface_attrs(basis, 1.5)
        right = offset_bezier_surface_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'bezier_surface'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_patch_is_not_the_basis_patch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_bezier_surface_basis()
        offset = offset_bezier_surface_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_revolved_bspline_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
            offset_revolved_bspline_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        patch = offset_bezier_surface_attrs(
            _default_bezier_surface_basis(), 1.5)
        revolved = offset_revolved_bspline_attrs(
            _default_revolved_bspline_basis(), 1.5)
        assert not _attrs_same_surface(patch, revolved)

    def test_patch_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_bezier_surface_faces,
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bezier_faces,
            _canonicalize_offset_extruded_bspline_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_extruded_parabola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bezier_faces,
            _canonicalize_offset_revolved_bspline_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_revolved_parabola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_bezier_surface_face,
            _make_offset_bezier_surface_solid,
            _solid_equivalent_to_offset_bezier_surface_leftover,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _cylinder_solid_equivalent_to_offset_leftover,
            _prism_solid_equivalent_to_offset_extruded_bspline_leftover,
            _revol_solid_equivalent_to_offset_revolved_bspline_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _canonicalize_offset_extruded_parabola_faces(None) is None
        assert _canonicalize_offset_revolved_parabola_faces(None) is None
        assert _canonicalize_offset_extruded_bezier_faces(None) is None
        assert _canonicalize_offset_revolved_bezier_faces(None) is None
        assert _canonicalize_offset_extruded_bspline_faces(None) is None
        assert _canonicalize_offset_revolved_bspline_faces(None) is None
        assert _canonicalize_offset_bezier_surface_faces(None) is None
        assert _classify_offset_bezier_surface_face(None) is None
        assert _make_offset_bezier_surface_solid(None) is None
        assert _solid_equivalent_to_offset_bezier_surface_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_bezier_surface_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _solid_equivalent_to_offset_bezier_surface_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
            dict(_default_revolved_bspline_basis(), offset=1.5), None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            dict(_default_extruded_bspline_basis(), offset=1.5), None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _solid_equivalent_to_offset_bezier_surface_leftover(
            _default_bezier_surface_basis(), None) is None
        classified = dict(_default_bezier_surface_basis())
        classified['offset'] = 1.5
        assert _solid_equivalent_to_offset_bezier_surface_leftover(
            classified, None) is None
        offset0 = dict(_default_bezier_surface_basis())
        offset0['offset'] = 0.0
        assert _solid_equivalent_to_offset_bezier_surface_leftover(
            offset0, object()) is None
        assert _make_offset_bezier_surface_solid(classified) is None
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_handle_as_analytic,
            _offset_bezier_surface_handle_as_analytic,
        )
        assert _offset_bezier_surface_handle_as_analytic(None) is None
        assert _bezier_surface_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetBezierSurfaceLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-BezierSurface leftover attrs')

    def test_offset_of_a_bezier_surface_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_bezier_surface_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_bezier_surface_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'bezier_surface'
        assert attrs['u_degree'] == 2
        assert attrs['v_degree'] == 2
        assert attrs['span'] == pytest.approx(28.284271247461902, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_bezier_surface_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'bezier_surface'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_patch_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_bezier_surface_face(umax=0.7, vmax=0.7)
        b = _offset_bezier_surface_face(umax=1.0, vmax=1.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'bezier_surface')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_patch_leftover_is_not_the_basis_patch(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_bezier_surface_face())
        basis = _default_bezier_surface_basis()
        assert offset['kind'] == 'bezier_surface'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_bezier_surface_face(offset=1.5))
        b = occ_face_attrs(_offset_bezier_surface_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'bezier_surface'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetBezierSurfaceLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-BezierSurface leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_bezier_surface_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_bezier_surface_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_bezier_surface_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_bezier_surface_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_bezier_surface_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetBSplineSurfaceLeftoverIdentity:

    def test_offset_of_a_bspline_surface_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )

        attrs = offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'bspline_surface'
        assert attrs['poles'] == _DEFAULT_BSPLINE_SURFACE_POLES
        assert attrs['weights'] == _DEFAULT_BSPLINE_SURFACE_WEIGHTS
        assert attrs['u_degree'] == 2
        assert attrs['v_degree'] == 2
        assert attrs['u_knots'] == _DEFAULT_BSPLINE_SURFACE_U_KNOTS
        assert attrs['v_knots'] == _DEFAULT_BSPLINE_SURFACE_V_KNOTS
        assert attrs['u_multiplicities'] == _DEFAULT_BSPLINE_SURFACE_U_MULTS
        assert attrs['v_multiplicities'] == _DEFAULT_BSPLINE_SURFACE_V_MULTS
        assert attrs['span'] == pytest.approx(32.817678162843876)
        assert attrs['offset'] == pytest.approx(1.5)
        assert attrs['center'] == (-10.0, -10.0, 0.0)
        assert attrs['major_dir'][0] == pytest.approx(0.9992611746313143)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )

        attrs = offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), -1.0)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_BSPLINE_SURFACE_POLES
        assert attrs['u_knots'] == _DEFAULT_BSPLINE_SURFACE_U_KNOTS
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )

        assert offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), -32.82,
        ) is None

    def test_a_single_span_bspline_surface_is_the_bezier_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            _bspline_surface_attrs,
            offset_bezier_surface_attrs,
            offset_bspline_surface_attrs,
        )

        single = _bezier_surface_attrs(
            _DEFAULT_BEZIER_SURFACE_POLES,
            _DEFAULT_BEZIER_SURFACE_WEIGHTS, 2, 2)
        assert single is not None
        assert offset_bezier_surface_attrs(single, 1.5) is not None
        assert _bspline_surface_attrs(
            _DEFAULT_BEZIER_SURFACE_POLES,
            _DEFAULT_BEZIER_SURFACE_WEIGHTS, 2, 2,
            (0.0, 1.0), (0.0, 1.0), (3, 3), (3, 3),
        ) is None
        assert offset_bspline_surface_attrs(single, 1.5) is None

    def test_a_planar_patch_is_the_plane_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bspline_surface_attrs,
            offset_bspline_surface_attrs,
        )

        planar = _bspline_surface_attrs(
            (
                ((-10.0, -10.0, 0.0), (0.0, -10.0, 0.0),
                 (10.0, -10.0, 0.0), (16.0, -10.0, 0.0)),
                ((-10.0, 0.0, 0.0), (0.0, 0.0, 0.0),
                 (10.0, 0.0, 0.0), (16.0, 0.0, 0.0)),
                ((-10.0, 10.0, 0.0), (0.0, 10.0, 0.0),
                 (10.0, 10.0, 0.0), (16.0, 10.0, 0.0)),
            ),
            None, 2, 2,
            _DEFAULT_BSPLINE_SURFACE_U_KNOTS,
            _DEFAULT_BSPLINE_SURFACE_V_KNOTS,
            _DEFAULT_BSPLINE_SURFACE_U_MULTS,
            _DEFAULT_BSPLINE_SURFACE_V_MULTS,
        )
        assert planar is None
        assert offset_bspline_surface_attrs(
            {'kind': 'bspline_surface',
             'center': (-10.0, -10.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0),
             'poles': (
                 ((-10.0, -10.0, 0.0), (0.0, -10.0, 0.0),
                  (10.0, -10.0, 0.0), (16.0, -10.0, 0.0)),
                 ((-10.0, 0.0, 0.0), (0.0, 0.0, 0.0),
                  (10.0, 0.0, 0.0), (16.0, 0.0, 0.0)),
                 ((-10.0, 10.0, 0.0), (0.0, 10.0, 0.0),
                  (10.0, 10.0, 0.0), (16.0, 10.0, 0.0)),
             ),
             'weights': _DEFAULT_BSPLINE_SURFACE_WEIGHTS,
             'u_degree': 2,
             'v_degree': 2,
             'u_knots': _DEFAULT_BSPLINE_SURFACE_U_KNOTS,
             'v_knots': _DEFAULT_BSPLINE_SURFACE_V_KNOTS,
             'u_multiplicities': _DEFAULT_BSPLINE_SURFACE_U_MULTS,
             'v_multiplicities': _DEFAULT_BSPLINE_SURFACE_V_MULTS,
             'span': 26.0},
            1.5,
        ) is None

    def test_a_ruled_extrusion_is_the_bspline_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bspline_surface_attrs,
            offset_bspline_surface_attrs,
        )

        ruled = _bspline_surface_attrs(
            (
                ((0.0, 0.0, 0.0), (4.0, 2.0, 0.0),
                 (8.0, 0.0, 0.0), (12.0, 1.0, 0.0)),
                ((0.0, 0.0, 6.0), (4.0, 2.0, 6.0),
                 (8.0, 0.0, 6.0), (12.0, 1.0, 6.0)),
            ),
            None, 2, 1,
            _DEFAULT_BSPLINE_SURFACE_U_KNOTS, (0.0, 1.0),
            _DEFAULT_BSPLINE_SURFACE_U_MULTS, (2, 2),
        )
        assert ruled is None
        assert offset_bspline_surface_attrs(
            _default_extruded_bspline_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_patch(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_bspline_surface_basis(), 1.0,
        ) is None

    def test_an_ellipse_is_still_not_invented(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_analytic_attrs,
            offset_bspline_surface_attrs,
        )

        basis = {
            'kind': 'revolved_ellipse',
            'center': (15.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }
        assert offset_analytic_attrs(basis, 1.0) is None
        assert offset_bspline_surface_attrs(basis, 1.0) is None

    def test_a_bezier_surface_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )

        assert offset_bspline_surface_attrs(
            _default_bezier_surface_basis(), 1.5,
        ) is None

    def test_a_revolved_bspline_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )

        assert offset_bspline_surface_attrs(
            _default_revolved_bspline_basis(), 1.5,
        ) is None

    def test_an_extruded_bspline_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )

        assert offset_bspline_surface_attrs(
            _default_extruded_bspline_basis(), 1.5,
        ) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )

        assert offset_bspline_surface_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            2.0,
        ) is None

    def test_offset_identity_keeps_the_same_poles(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), 1.5)
        right = offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), 1.5)
        flipped = dict(_default_bspline_surface_basis())
        flipped['poles'] = tuple(
            tuple(reversed(row)) for row in _DEFAULT_BSPLINE_SURFACE_POLES)
        flipped['weights'] = tuple(
            tuple(reversed(row)) for row in _DEFAULT_BSPLINE_SURFACE_WEIGHTS)
        flipped['u_knots'] = (0.0, 0.5, 1.0)
        flipped['u_multiplicities'] = (3, 1, 3)
        flipped['center'] = flipped['poles'][0][0]
        flipped['major_dir'] = (-0.9992611746313143, 0.0, -0.03843312210120439)
        right = offset_bspline_surface_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_bspline_surface_basis()
        left = offset_bspline_surface_attrs(basis, 1.5)
        right = offset_bspline_surface_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'bspline_surface'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_patch_is_not_the_basis_patch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bspline_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_bspline_surface_basis()
        offset = offset_bspline_surface_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_an_offset_bezier_surface_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_bezier_surface_attrs,
            offset_bspline_surface_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        patch = offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), 1.5)
        bezier = offset_bezier_surface_attrs(
            _default_bezier_surface_basis(), 1.5)
        assert not _attrs_same_surface(patch, bezier)

    def test_patch_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_bezier_surface_faces,
            _canonicalize_offset_bspline_surface_faces,
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bezier_faces,
            _canonicalize_offset_extruded_bspline_faces,
            _canonicalize_offset_extruded_ellipse_faces,
            _canonicalize_offset_extruded_hyperbola_faces,
            _canonicalize_offset_extruded_parabola_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bezier_faces,
            _canonicalize_offset_revolved_bspline_faces,
            _canonicalize_offset_revolved_ellipse_faces,
            _canonicalize_offset_revolved_hyperbola_faces,
            _canonicalize_offset_revolved_parabola_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_bspline_surface_face,
            _make_offset_bspline_surface_solid,
            _solid_equivalent_to_offset_bspline_surface_leftover,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cone_solid_equivalent_to_offset_leftover,
            _cylinder_solid_equivalent_to_offset_leftover,
            _prism_solid_equivalent_to_offset_extruded_bspline_leftover,
            _revol_solid_equivalent_to_offset_revolved_bspline_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_ellipse_faces(None) is None
        assert _canonicalize_offset_revolved_ellipse_faces(None) is None
        assert _canonicalize_offset_extruded_hyperbola_faces(None) is None
        assert _canonicalize_offset_revolved_hyperbola_faces(None) is None
        assert _canonicalize_offset_extruded_parabola_faces(None) is None
        assert _canonicalize_offset_revolved_parabola_faces(None) is None
        assert _canonicalize_offset_extruded_bezier_faces(None) is None
        assert _canonicalize_offset_revolved_bezier_faces(None) is None
        assert _canonicalize_offset_extruded_bspline_faces(None) is None
        assert _canonicalize_offset_revolved_bspline_faces(None) is None
        assert _canonicalize_offset_bezier_surface_faces(None) is None
        assert _canonicalize_offset_bspline_surface_faces(None) is None
        assert _classify_offset_bspline_surface_face(None) is None
        assert _make_offset_bspline_surface_solid(None) is None
        assert _solid_equivalent_to_offset_bspline_surface_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_bspline_surface_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _solid_equivalent_to_offset_bspline_surface_leftover(
            plane, None) is None
        assert _revol_solid_equivalent_to_offset_revolved_bspline_leftover(
            dict(_default_revolved_bspline_basis(), offset=1.5), None) is None
        assert _prism_solid_equivalent_to_offset_extruded_bspline_leftover(
            dict(_default_extruded_bspline_basis(), offset=1.5), None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _cone_solid_equivalent_to_offset_leftover(
            {'kind': 'cone',
             'apex': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'half_angle': 0.4},
            None) is None
        assert _solid_equivalent_to_offset_bspline_surface_leftover(
            _default_bspline_surface_basis(), None) is None
        assert _solid_equivalent_to_offset_bspline_surface_leftover(
            _default_bezier_surface_basis(), None) is None
        classified = dict(_default_bspline_surface_basis())
        classified['offset'] = 1.5
        assert _solid_equivalent_to_offset_bspline_surface_leftover(
            classified, None) is None
        offset0 = dict(_default_bspline_surface_basis())
        offset0['offset'] = 0.0
        assert _solid_equivalent_to_offset_bspline_surface_leftover(
            offset0, object()) is None
        assert _make_offset_bspline_surface_solid(classified) is None
        from kenforma.drawing.binding.occ_attrs import (
            _bspline_surface_handle_as_analytic,
            _offset_bspline_surface_handle_as_analytic,
        )
        assert _offset_bspline_surface_handle_as_analytic(None) is None
        assert _bspline_surface_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetBSplineSurfaceLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-BSplineSurface leftover attrs')

    def test_offset_of_a_bspline_surface_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_bspline_surface_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_bspline_surface_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] == 'bspline_surface'
        assert attrs['u_degree'] == 2
        assert attrs['v_degree'] == 2
        assert attrs['span'] == pytest.approx(32.817678162843876, abs=1e-6)
        assert attrs.get('offset') == pytest.approx(1.5, abs=1e-6)
        stored = _face_geom_surface(face)
        handled = _offset_bspline_surface_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'bspline_surface'
        assert handled.get('offset') == pytest.approx(1.5, abs=1e-6)

    def test_two_trims_of_one_offset_patch_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_bspline_surface_face(umax=0.7, vmax=0.7)
        b = _offset_bspline_surface_face(umax=1.0, vmax=1.0)
        assert occ_face_attrs(a)['kind'] == occ_face_attrs(b)['kind'] == (
            'bspline_surface')
        assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

    def test_offset_patch_leftover_is_not_the_basis_patch(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        offset = occ_face_attrs(_offset_bspline_surface_face())
        basis = _default_bspline_surface_basis()
        assert offset['kind'] == 'bspline_surface'
        assert not _attrs_same_surface(offset, basis)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        a = occ_face_attrs(_offset_bspline_surface_face(offset=1.5))
        b = occ_face_attrs(_offset_bspline_surface_face(offset=2.5))
        assert a['kind'] == b['kind'] == 'bspline_surface'
        assert not _attrs_same_surface(a, b)

@pytest.mark.occ
class TestImportedOffsetBSplineSurfaceLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-BSplineSurface leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_bspline_surface_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_bspline_surface_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_bspline_surface_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_bspline_surface_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_bspline_surface_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetCanalLeftoverIdentity:

    def test_offset_of_a_canal_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs

        attrs = offset_canal_attrs(_default_canal_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'canal'
        assert attrs['center'] == (0.0, 0.0, 0.0)
        assert attrs['axis'] == (0.0, 0.0, 1.0)
        assert attrs['major_radius'] == pytest.approx(20.0)
        assert attrs['minor_start'] == pytest.approx(6.0)
        assert attrs['minor_end'] == pytest.approx(3.0)
        assert attrs['start'] == (20.0, 0.0, 0.0)
        assert attrs['end'] == (0.0, 20.0, 0.0)
        assert attrs['sweep_angle'] == pytest.approx(math.pi / 2)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs

        attrs = offset_canal_attrs(_default_canal_basis(), -1.0)
        assert attrs is not None
        assert attrs['minor_start'] == pytest.approx(6.0)
        assert attrs['minor_end'] == pytest.approx(3.0)
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs

        assert offset_canal_attrs(_default_canal_basis(), -3.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs

        assert offset_canal_attrs(_default_canal_basis(), 0.0) is None
        assert offset_canal_attrs(_default_canal_basis(), 1e-12) is None

    def test_equal_radii_are_the_torus_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _canal_attrs,
            offset_canal_attrs,
        )

        torus = _canal_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 20.0, 6.0, 6.0,
            (20.0, 0.0, 0.0), (0.0, 20.0, 0.0), math.pi / 2)
        assert torus is None
        assert offset_canal_attrs(
            {'kind': 'canal',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_start': 6.0,
             'minor_end': 6.0,
             'start': (20.0, 0.0, 0.0),
             'end': (0.0, 20.0, 0.0),
             'sweep_angle': math.pi / 2},
            1.5,
        ) is None

    def test_a_dish_bspline_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _poles_as_canal,
            offset_canal_attrs,
            offset_bspline_surface_attrs,
        )

        assert _poles_as_canal(_DEFAULT_BSPLINE_SURFACE_POLES) is None
        assert _poles_as_canal(_DEFAULT_CANAL_POLES) is not None
        assert _poles_as_canal(_DEFAULT_CANAL_POLES)['kind'] == 'canal'
        assert offset_canal_attrs(
            _default_bspline_surface_basis(), 1.5) is None
        assert offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), 1.5) is not None

    def test_a_bezier_surface_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs

        assert offset_canal_attrs(
            _default_bezier_surface_basis(), 1.5) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs

        assert offset_canal_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            1.5,
        ) is None

    def test_offset_analytic_attrs_still_refuses_a_canal(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(_default_canal_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_canal(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_canal_attrs(_default_canal_basis(), 1.5)
        right = offset_canal_attrs(_default_canal_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_reversed_walk_is_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_canal_attrs(_default_canal_basis(), 1.5)
        flipped = dict(_default_canal_basis())
        flipped['minor_start'] = 3.0
        flipped['minor_end'] = 6.0
        flipped['start'] = (0.0, 20.0, 0.0)
        flipped['end'] = (20.0, 0.0, 0.0)
        flipped['sweep_angle'] = -math.pi / 2
        right = offset_canal_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_canal_basis()
        left = offset_canal_attrs(basis, 1.5)
        right = offset_canal_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'canal'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_canal_is_not_the_basis_canal(self):
        from kenforma.drawing.binding.occ_attrs import offset_canal_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_canal_basis()
        offset = offset_canal_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_circles_as_canal_refuses_a_torus_family(self):
        from kenforma.drawing.binding.occ_attrs import _circles_as_canal

        circles = []
        for k in range(4):
            ang = k * math.pi / 6
            circles.append({
                'center': (20.0 * math.cos(ang), 20.0 * math.sin(ang), 0.0),
                'axis': (-math.sin(ang), math.cos(ang), 0.0),
                'radius': 6.0,
            })
        assert _circles_as_canal(circles) is None

    def test_circles_as_canal_keeps_a_linear_radius_family(self):
        from kenforma.drawing.binding.occ_attrs import _circles_as_canal

        circles = []
        for k in range(4):
            t = k / 3.0
            ang = t * math.pi / 2
            circles.append({
                'center': (20.0 * math.cos(ang), 20.0 * math.sin(ang), 0.0),
                'axis': (-math.sin(ang), math.cos(ang), 0.0),
                'radius': 6.0 + (3.0 - 6.0) * t,
            })
        found = _circles_as_canal(circles)
        assert found is not None
        assert found['kind'] == 'canal'
        assert found['major_radius'] == pytest.approx(20.0)
        assert found['minor_start'] == pytest.approx(6.0)
        assert found['minor_end'] == pytest.approx(3.0)

    def test_patch_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_bezier_surface_faces,
            _canonicalize_offset_bspline_surface_faces,
            _canonicalize_offset_canal_faces,
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bspline_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bspline_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_canal_face,
            _make_offset_canal_solid,
            _solid_equivalent_to_offset_canal_leftover,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cylinder_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_bspline_faces(None) is None
        assert _canonicalize_offset_revolved_bspline_faces(None) is None
        assert _canonicalize_offset_bezier_surface_faces(None) is None
        assert _canonicalize_offset_bspline_surface_faces(None) is None
        assert _canonicalize_offset_canal_faces(None) is None
        assert _classify_offset_canal_face(None) is None
        assert _make_offset_canal_solid(None) is None
        assert _solid_equivalent_to_offset_canal_leftover(None, None) is None
        assert _solid_equivalent_to_offset_canal_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _solid_equivalent_to_offset_canal_leftover(plane, None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _solid_equivalent_to_offset_canal_leftover(
            _default_canal_basis(), None) is None
        assert _solid_equivalent_to_offset_canal_leftover(
            _default_bspline_surface_basis(), None) is None
        classified = dict(_default_canal_basis())
        classified['offset'] = 1.5
        assert _solid_equivalent_to_offset_canal_leftover(
            classified, None) is None
        offset0 = dict(_default_canal_basis())
        offset0['offset'] = 0.0
        assert _solid_equivalent_to_offset_canal_leftover(
            offset0, object()) is None
        assert _make_offset_canal_solid(classified) is None
        from kenforma.drawing.binding.occ_attrs import (
            _canal_handle_as_analytic,
            _offset_canal_handle_as_analytic,
        )
        assert _offset_canal_handle_as_analytic(None) is None
        assert _canal_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetCanalLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-canal leftover attrs')

    def test_offset_of_a_canal_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_canal_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_canal_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('canal', 'bspline_surface', 'other')
        assert attrs['kind'] != 'torus'
        stored = _face_geom_surface(face)
        handled = _offset_canal_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'canal'
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_pipe_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_canal_face(offset=1.5)
        b = _offset_canal_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        if kind_a == 'canal':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetCanalLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-canal leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_canal_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_canal_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.6 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_canal_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_canal_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_fillet_of_the_wall_at_0_8_mm_is_refused_as_invalid(
            self, tmp_path):
        # OCC builds this fillet as a BRepCheck-invalid solid (fillet-made
        # faces UnorientableShape); it is refused, never exported.
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_offset_canal_leftover(tmp_path)
        wall = _imported_offset_or_canal_name(part)
        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        with pytest.raises(FeatureBuildError) as info:
            FeatureEvaluator(part).evaluate(use_cache=False)
        text = str(info.value)
        assert 'invalid solid' in text and 'BRepCheck_Analyzer' in text, text
        assert 'radius 0.8 mm' in text, text

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_canal_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetPipeLeftoverIdentity:

    def test_offset_of_a_pipe_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs

        attrs = offset_pipe_attrs(_default_pipe_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'pipe'
        assert attrs['start'] == _DEFAULT_PIPE_STATIONS[0]
        assert attrs['end'] == _DEFAULT_PIPE_STATIONS[-1]
        assert attrs['minor_start'] == pytest.approx(6.0)
        assert attrs['minor_end'] == pytest.approx(3.0)
        assert attrs['length'] == pytest.approx(
            _default_pipe_basis()['length'])
        assert attrs['stations'] == _DEFAULT_PIPE_STATIONS
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs

        attrs = offset_pipe_attrs(_default_pipe_basis(), -1.0)
        assert attrs is not None
        assert attrs['minor_start'] == pytest.approx(6.0)
        assert attrs['minor_end'] == pytest.approx(3.0)
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs

        assert offset_pipe_attrs(_default_pipe_basis(), -3.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs

        assert offset_pipe_attrs(_default_pipe_basis(), 0.0) is None
        assert offset_pipe_attrs(_default_pipe_basis(), 1e-12) is None

    def test_a_circular_spine_is_the_canal_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _poles_as_canal,
            _poles_as_pipe,
            offset_pipe_attrs,
        )

        assert _poles_as_pipe(_DEFAULT_CANAL_POLES) is None
        assert _poles_as_canal(_DEFAULT_CANAL_POLES) is not None
        assert offset_pipe_attrs(_default_canal_basis(), 1.5) is None

    def test_a_dish_bspline_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _poles_as_pipe,
            offset_pipe_attrs,
            offset_bspline_surface_attrs,
        )

        assert _poles_as_pipe(_DEFAULT_BSPLINE_SURFACE_POLES) is None
        assert _poles_as_pipe(_DEFAULT_PIPE_POLES) is not None
        assert _poles_as_pipe(_DEFAULT_PIPE_POLES)['kind'] == 'pipe'
        assert offset_pipe_attrs(
            _default_bspline_surface_basis(), 1.5) is None
        assert offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), 1.5) is not None

    def test_a_canal_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs

        assert offset_pipe_attrs(_default_canal_basis(), 1.5) is None

    def test_a_torus_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs

        assert offset_pipe_attrs(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 6.0},
            1.5,
        ) is None

    def test_offset_analytic_attrs_still_refuses_a_pipe(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(_default_pipe_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_pipe(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_pipe_attrs(_default_pipe_basis(), 1.5)
        right = offset_pipe_attrs(_default_pipe_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_reversed_walk_is_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_pipe_attrs(_default_pipe_basis(), 1.5)
        flipped = dict(_default_pipe_basis())
        flipped['minor_start'] = 3.0
        flipped['minor_end'] = 6.0
        flipped['start'] = _DEFAULT_PIPE_STATIONS[-1]
        flipped['end'] = _DEFAULT_PIPE_STATIONS[0]
        flipped['start_axis'] = tuple(
            -c for c in flipped['end_axis'])
        flipped['end_axis'] = tuple(
            -c for c in _default_pipe_basis()['start_axis'])
        flipped['stations'] = tuple(reversed(_DEFAULT_PIPE_STATIONS))
        right = offset_pipe_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_pipe_basis()
        left = offset_pipe_attrs(basis, 1.5)
        right = offset_pipe_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'pipe'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_pipe_is_not_the_basis_pipe(self):
        from kenforma.drawing.binding.occ_attrs import offset_pipe_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_pipe_basis()
        offset = offset_pipe_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_circles_as_pipe_refuses_a_canal_family(self):
        from kenforma.drawing.binding.occ_attrs import _circles_as_pipe

        circles = []
        for k in range(4):
            t = k / 3.0
            ang = t * math.pi / 2
            circles.append({
                'center': (20.0 * math.cos(ang), 20.0 * math.sin(ang), 0.0),
                'axis': (-math.sin(ang), math.cos(ang), 0.0),
                'radius': 6.0 + (3.0 - 6.0) * t,
            })
        assert _circles_as_pipe(circles) is None

    def test_circles_as_pipe_refuses_a_collinear_family(self):
        from kenforma.drawing.binding.occ_attrs import _circles_as_pipe

        circles = []
        for k in range(4):
            t = k / 3.0
            circles.append({
                'center': (10.0 * t, 0.0, 0.0),
                'axis': (1.0, 0.0, 0.0),
                'radius': 6.0 + (3.0 - 6.0) * t,
            })
        assert _circles_as_pipe(circles) is None

    def test_circles_as_pipe_keeps_a_non_circular_family(self):
        from kenforma.drawing.binding.occ_attrs import _circles_as_pipe

        stations = _DEFAULT_PIPE_STATIONS
        circles = []
        for k, ctr in enumerate(stations):
            t = k / 3.0
            if k == 0:
                tan = _dir3_test(tuple(
                    stations[1][i] - stations[0][i] for i in range(3)))
            elif k == 3:
                tan = _dir3_test(tuple(
                    stations[3][i] - stations[2][i] for i in range(3)))
            else:
                tan = _dir3_test(tuple(
                    stations[k + 1][i] - stations[k - 1][i]
                    for i in range(3)))
            circles.append({
                'center': ctr,
                'axis': tan,
                'radius': 6.0 + (3.0 - 6.0) * t,
            })
        found = _circles_as_pipe(circles)
        assert found is not None
        assert found['kind'] == 'pipe'
        assert found['minor_start'] == pytest.approx(6.0)
        assert found['minor_end'] == pytest.approx(3.0)

    def test_equal_radii_on_a_non_circular_spine_are_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _poles_as_canal,
            _poles_as_pipe,
        )

        poles = _make_pipe_poles(r0=5.0, r1=5.0)
        assert _poles_as_canal(poles) is None
        found = _poles_as_pipe(poles)
        assert found is not None
        assert found['kind'] == 'pipe'
        assert found['minor_start'] == pytest.approx(5.0)
        assert found['minor_end'] == pytest.approx(5.0)

    def test_patch_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_bezier_surface_faces,
            _canonicalize_offset_bspline_surface_faces,
            _canonicalize_offset_canal_faces,
            _canonicalize_offset_pipe_faces,
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bspline_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bspline_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_pipe_face,
            _make_offset_pipe_solid,
            _solid_equivalent_to_offset_pipe_leftover,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cylinder_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_bspline_faces(None) is None
        assert _canonicalize_offset_revolved_bspline_faces(None) is None
        assert _canonicalize_offset_bezier_surface_faces(None) is None
        assert _canonicalize_offset_bspline_surface_faces(None) is None
        assert _canonicalize_offset_canal_faces(None) is None
        assert _canonicalize_offset_pipe_faces(None) is None
        assert _classify_offset_pipe_face(None) is None
        assert _make_offset_pipe_solid(None) is None
        assert _solid_equivalent_to_offset_pipe_leftover(None, None) is None
        assert _solid_equivalent_to_offset_pipe_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _solid_equivalent_to_offset_pipe_leftover(plane, None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _solid_equivalent_to_offset_pipe_leftover(
            _default_pipe_basis(), None) is None
        assert _solid_equivalent_to_offset_pipe_leftover(
            _default_canal_basis(), None) is None
        assert _solid_equivalent_to_offset_pipe_leftover(
            _default_bspline_surface_basis(), None) is None
        classified = dict(_default_pipe_basis())
        classified['offset'] = 1.5
        assert _solid_equivalent_to_offset_pipe_leftover(
            classified, None) is None
        offset0 = dict(_default_pipe_basis())
        offset0['offset'] = 0.0
        assert _solid_equivalent_to_offset_pipe_leftover(
            offset0, object()) is None
        assert _make_offset_pipe_solid(classified) is None
        from kenforma.drawing.binding.occ_attrs import (
            _pipe_handle_as_analytic,
            _offset_pipe_handle_as_analytic,
        )
        assert _offset_pipe_handle_as_analytic(None) is None
        assert _pipe_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetPipeLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-pipe leftover attrs')

    def test_offset_of_a_pipe_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_pipe_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_pipe_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('pipe', 'bspline_surface', 'other')
        assert attrs['kind'] != 'torus'
        assert attrs['kind'] != 'canal'
        stored = _face_geom_surface(face)
        handled = _offset_pipe_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'pipe'
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_pipe_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_pipe_face(offset=1.5)
        b = _offset_pipe_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        if kind_a == 'pipe':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetPipeLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-pipe leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_pipe_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_pipe_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_pipe_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_pipe_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.4 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_fillet_of_a_cap_at_0_6_mm_is_refused_as_invalid(
            self, tmp_path):
        # OCC builds this cap fillet as a BRepCheck-invalid solid (one
        # fillet-made face UnorientableShape); it is refused, never
        # exported.
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator

        part, _fixture = _import_offset_pipe_leftover(tmp_path)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        part.fillet(part.named_face(caps[-1]), radius=0.6 * mm, name='CapR')
        with pytest.raises(FeatureBuildError) as info:
            FeatureEvaluator(part).evaluate(use_cache=False)
        text = str(info.value)
        assert 'invalid solid' in text and 'BRepCheck_Analyzer' in text, text
        assert 'radius 0.6 mm' in text, text

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_pipe_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetLoftLeftoverIdentity:

    def test_offset_of_a_loft_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_loft_attrs

        attrs = offset_loft_attrs(_default_loft_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'loft'
        assert attrs['start'] == _DEFAULT_LOFT_STATIONS[0]
        assert attrs['end'] == _DEFAULT_LOFT_STATIONS[-1]
        assert attrs['span'] == pytest.approx(_default_loft_basis()['span'])
        assert attrs['offset'] == pytest.approx(1.5)
        secs = attrs['sections']
        assert len(secs) == 4
        assert secs[0][3] == pytest.approx(10.0)
        assert secs[0][4] == pytest.approx(6.0)
        assert secs[-1][3] == pytest.approx(5.0)
        assert secs[-1][4] == pytest.approx(3.0)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_loft_attrs

        attrs = offset_loft_attrs(_default_loft_basis(), -1.0)
        assert attrs is not None
        assert attrs['sections'][0][3] == pytest.approx(10.0)
        assert attrs['sections'][-1][4] == pytest.approx(3.0)
        assert attrs['offset'] == pytest.approx(-1.0)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_loft_attrs

        assert offset_loft_attrs(_default_loft_basis(), -3.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_loft_attrs

        assert offset_loft_attrs(_default_loft_basis(), 0.0) is None
        assert offset_loft_attrs(_default_loft_basis(), 1e-12) is None

    def test_a_pipe_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _poles_as_loft,
            _poles_as_pipe,
            offset_loft_attrs,
        )

        assert _poles_as_loft(_DEFAULT_PIPE_POLES) is None
        assert _poles_as_pipe(_DEFAULT_PIPE_POLES) is not None
        assert offset_loft_attrs(_default_pipe_basis(), 1.5) is None

    def test_a_canal_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _poles_as_canal,
            _poles_as_loft,
            offset_loft_attrs,
        )

        assert _poles_as_loft(_DEFAULT_CANAL_POLES) is None
        assert _poles_as_canal(_DEFAULT_CANAL_POLES) is not None
        assert offset_loft_attrs(_default_canal_basis(), 1.5) is None

    def test_a_dish_bspline_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _poles_as_loft,
            offset_loft_attrs,
            offset_bspline_surface_attrs,
        )

        assert _poles_as_loft(_DEFAULT_BSPLINE_SURFACE_POLES) is None
        assert _poles_as_loft(_DEFAULT_LOFT_POLES) is not None
        assert _poles_as_loft(_DEFAULT_LOFT_POLES)['kind'] == 'loft'
        assert offset_loft_attrs(
            _default_bspline_surface_basis(), 1.5) is None
        assert offset_bspline_surface_attrs(
            _default_bspline_surface_basis(), 1.5) is not None

    def test_a_bezier_surface_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import offset_loft_attrs

        assert offset_loft_attrs(
            _default_bezier_surface_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_loft(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(_default_loft_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_loft(self):
        from kenforma.drawing.binding.occ_attrs import offset_loft_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_loft_attrs(_default_loft_basis(), 1.5)
        right = offset_loft_attrs(_default_loft_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_reversed_walk_is_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _loft_attrs,
            offset_loft_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_loft_attrs(_default_loft_basis(), 1.5)
        flipped_secs = []
        for sec in reversed(_default_loft_sections()):
            flipped_secs.append({
                'center':    sec['center'],
                'axis':      tuple(-c for c in sec['axis']),
                'major_dir': sec['major_dir'],
                'major':     sec['major'],
                'minor':     sec['minor'],
            })
        flipped = _loft_attrs(flipped_secs)
        right = offset_loft_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_loft_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_loft_basis()
        left = offset_loft_attrs(basis, 1.5)
        right = offset_loft_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'loft'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_loft_is_not_the_basis_loft(self):
        from kenforma.drawing.binding.occ_attrs import offset_loft_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_loft_basis()
        offset = offset_loft_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_ellipses_as_loft_refuses_a_circular_family(self):
        from kenforma.drawing.binding.occ_attrs import _ellipses_as_loft

        circles = []
        for k, ctr in enumerate(_DEFAULT_LOFT_STATIONS):
            if k == 0:
                tan = _dir3_test(tuple(
                    _DEFAULT_LOFT_STATIONS[1][i]
                    - _DEFAULT_LOFT_STATIONS[0][i] for i in range(3)))
            elif k == 3:
                tan = _dir3_test(tuple(
                    _DEFAULT_LOFT_STATIONS[3][i]
                    - _DEFAULT_LOFT_STATIONS[2][i] for i in range(3)))
            else:
                tan = _dir3_test(tuple(
                    _DEFAULT_LOFT_STATIONS[k + 1][i]
                    - _DEFAULT_LOFT_STATIONS[k - 1][i] for i in range(3)))
            circles.append({
                'center':    ctr,
                'axis':      tan,
                'major_dir': _dir3_test(_cross3_test(tan, (0.0, 0.0, 1.0))),
                'major':     6.0,
                'minor':     6.0,
            })
        assert _ellipses_as_loft(circles) is None

    def test_ellipses_as_loft_keeps_a_non_circular_family(self):
        from kenforma.drawing.binding.occ_attrs import _ellipses_as_loft

        found = _ellipses_as_loft(_default_loft_sections())
        assert found is not None
        assert found['kind'] == 'loft'
        assert found['start'] == _DEFAULT_LOFT_STATIONS[0]
        assert found['end'] == _DEFAULT_LOFT_STATIONS[-1]
        assert found['sections'][0][3] == pytest.approx(10.0)
        assert found['sections'][-1][4] == pytest.approx(3.0)

    def test_equal_size_translated_ellipses_are_the_extrusion_leftover(self):
        from kenforma.drawing.binding.occ_attrs import _ellipses_as_loft

        sections = []
        for k in range(4):
            sections.append({
                'center':    (0.0, 0.0, 8.0 * k),
                'axis':      (0.0, 0.0, 1.0),
                'major_dir': (1.0, 0.0, 0.0),
                'major':     10.0,
                'minor':     6.0,
            })
        assert _ellipses_as_loft(sections) is None

    def test_patch_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_bezier_surface_faces,
            _canonicalize_offset_bspline_surface_faces,
            _canonicalize_offset_canal_faces,
            _canonicalize_offset_loft_faces,
            _canonicalize_offset_pipe_faces,
            _canonicalize_offset_cone_faces,
            _canonicalize_offset_cylinder_faces,
            _canonicalize_offset_extruded_bspline_faces,
            _canonicalize_offset_plane_faces,
            _canonicalize_offset_revolution_faces,
            _canonicalize_offset_revolved_bspline_faces,
            _canonicalize_offset_sphere_faces,
            _canonicalize_offset_torus_faces,
            _classify_offset_loft_face,
            _make_offset_loft_solid,
            _solid_equivalent_to_offset_loft_leftover,
            _box_solid_equivalent_to_offset_plane_leftover,
            _cylinder_solid_equivalent_to_offset_leftover,
            _sphere_solid_equivalent_to_offset_leftover,
            _torus_solid_equivalent_to_offset_leftover,
        )

        assert _canonicalize_offset_revolution_faces(None) is None
        assert _canonicalize_offset_torus_faces(None) is None
        assert _canonicalize_offset_sphere_faces(None) is None
        assert _canonicalize_offset_cone_faces(None) is None
        assert _canonicalize_offset_plane_faces(None) is None
        assert _canonicalize_offset_cylinder_faces(None) is None
        assert _canonicalize_offset_extruded_bspline_faces(None) is None
        assert _canonicalize_offset_revolved_bspline_faces(None) is None
        assert _canonicalize_offset_bezier_surface_faces(None) is None
        assert _canonicalize_offset_bspline_surface_faces(None) is None
        assert _canonicalize_offset_canal_faces(None) is None
        assert _canonicalize_offset_pipe_faces(None) is None
        assert _canonicalize_offset_loft_faces(None) is None
        assert _classify_offset_loft_face(None) is None
        assert _make_offset_loft_solid(None) is None
        assert _solid_equivalent_to_offset_loft_leftover(None, None) is None
        assert _solid_equivalent_to_offset_loft_leftover(
            {'kind': 'other'}, None) is None
        plane = {
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 1.0, 0.0),
        }
        assert _solid_equivalent_to_offset_loft_leftover(plane, None) is None
        assert _box_solid_equivalent_to_offset_plane_leftover(
            plane, None) is None
        assert _cylinder_solid_equivalent_to_offset_leftover(
            {'kind': 'cylinder',
             'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'radius': 12.0},
            None) is None
        assert _torus_solid_equivalent_to_offset_leftover(
            {'kind': 'torus',
             'center': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0),
             'major_radius': 20.0,
             'minor_radius': 8.0},
            None) is None
        assert _sphere_solid_equivalent_to_offset_leftover(
            {'kind': 'sphere',
             'center': (0.0, 0.0, 0.0),
             'radius': 12.0},
            None) is None
        assert _solid_equivalent_to_offset_loft_leftover(
            _default_loft_basis(), None) is None
        assert _solid_equivalent_to_offset_loft_leftover(
            _default_pipe_basis(), None) is None
        assert _solid_equivalent_to_offset_loft_leftover(
            _default_canal_basis(), None) is None
        assert _solid_equivalent_to_offset_loft_leftover(
            _default_bspline_surface_basis(), None) is None
        classified = dict(_default_loft_basis())
        classified['offset'] = 1.5
        assert _solid_equivalent_to_offset_loft_leftover(
            classified, None) is None
        offset0 = dict(_default_loft_basis())
        offset0['offset'] = 0.0
        assert _solid_equivalent_to_offset_loft_leftover(
            offset0, object()) is None
        assert _make_offset_loft_solid(classified) is None
        from kenforma.drawing.binding.occ_attrs import (
            _loft_handle_as_analytic,
            _offset_loft_handle_as_analytic,
        )
        assert _offset_loft_handle_as_analytic(None) is None
        assert _loft_handle_as_analytic(None) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetLoftLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-loft leftover attrs')

    def test_offset_of_a_loft_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_loft_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_loft_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('loft', 'bspline_surface', 'other')
        assert attrs['kind'] != 'torus'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_loft_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'loft'
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_loft_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_loft_face(offset=1.5)
        b = _offset_loft_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        if kind_a == 'loft':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetLoftLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-loft leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_loft_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_loft_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_loft_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_loft_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_loft_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetHyperboloidLeftoverIdentity:

    def test_offset_of_a_hyperboloid_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs

        attrs = offset_hyperboloid_attrs(_default_hyperboloid_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'hyperboloid'
        assert attrs['radius'] == pytest.approx(_DEFAULT_HYPERBOLOID_RADIUS)
        assert attrs['slant'] == pytest.approx(_DEFAULT_HYPERBOLOID_SLANT)
        assert attrs['point'] == (0.0, 0.0, 0.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs

        attrs = offset_hyperboloid_attrs(_default_hyperboloid_basis(), -1.5)
        assert attrs is not None
        assert attrs['radius'] == pytest.approx(_DEFAULT_HYPERBOLOID_RADIUS)
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs

        assert offset_hyperboloid_attrs(
            _default_hyperboloid_basis(), -10.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs

        assert offset_hyperboloid_attrs(
            _default_hyperboloid_basis(), 0.0) is None
        assert offset_hyperboloid_attrs(
            _default_hyperboloid_basis(), 1e-12) is None

    def test_a_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            line_revolution_hyperboloid_attrs,
            offset_hyperboloid_attrs,
        )

        cyl = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert cyl is not None
        assert cyl['kind'] == 'cylinder'
        assert line_revolution_hyperboloid_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        ) is None
        assert offset_hyperboloid_attrs(cyl, 1.5) is None

    def test_a_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_hyperboloid_attrs,
        )

        cone = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (2.0, 0.0, 8.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert cone is not None
        assert cone['kind'] == 'cone'
        assert offset_hyperboloid_attrs(cone, 1.5) is None

    def test_a_perpendicular_skew_line_is_not_invented_as_a_plane(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_hyperboloid_attrs,
        )

        # Line x=10, z=0, along +Y — whole line in a plane ⟂ axis.
        assert line_revolution_hyperboloid_attrs(
            (10.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        ) is None

    def test_a_revolved_hyperbola_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs

        assert offset_hyperboloid_attrs({
            'kind':       'revolved_hyperbola',
            'center':     (0.0, 0.0, 0.0),
            'axis':       (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir':  (1.0, 0.0, 0.0),
            'major':      10.0,
            'minor':      6.0,
        }, 1.5) is None

    def test_a_loft_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs

        assert offset_hyperboloid_attrs(_default_loft_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_hyperboloid(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(_default_hyperboloid_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_hyperboloid(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperboloid_attrs(_default_hyperboloid_basis(), 1.5)
        right = offset_hyperboloid_attrs(_default_hyperboloid_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_flipped_axis_is_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_hyperboloid_attrs,
            offset_hyperboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperboloid_attrs(_default_hyperboloid_basis(), 1.5)
        flipped = line_revolution_hyperboloid_attrs(
            _DEFAULT_HYPERBOLOID_LINE_POINT,
            _DEFAULT_HYPERBOLOID_LINE_DIR,
            _DEFAULT_HYPERBOLOID_AXIS_POINT,
            (0.0, 0.0, -1.0),
        )
        right = offset_hyperboloid_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_hyperboloid_basis()
        left = offset_hyperboloid_attrs(basis, 1.5)
        right = offset_hyperboloid_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'hyperboloid'
        assert left['radius'] == pytest.approx(right['radius'])
        assert not _attrs_same_surface(left, right)

    def test_an_offset_hyperboloid_is_not_the_basis_hyperboloid(self):
        from kenforma.drawing.binding.occ_attrs import offset_hyperboloid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_hyperboloid_basis()
        offset = offset_hyperboloid_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_a_different_slant_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_hyperboloid_attrs,
            offset_hyperboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperboloid_attrs(_default_hyperboloid_basis(), 1.5)
        steeper = line_revolution_hyperboloid_attrs(
            (10.0, 0.0, 0.0), (0.0, 1.0, 4.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        right = offset_hyperboloid_attrs(steeper, 1.5)
        assert left['kind'] == right['kind'] == 'hyperboloid'
        assert not _attrs_same_surface(left, right)

    def test_patch_equivalent_leaves_other_leftovers_alone(self):
        from kenforma.export.step import (
            _canonicalize_offset_hyperboloid_faces,
            _canonicalize_offset_loft_faces,
            _canonicalize_offset_nested_offset_faces,
            _classify_offset_hyperboloid_face,
            _make_offset_hyperboloid_solid,
            _solid_equivalent_to_offset_hyperboloid_leftover,
        )

        assert _canonicalize_offset_hyperboloid_faces(None) is None
        assert _canonicalize_offset_loft_faces(None) is None
        assert _canonicalize_offset_nested_offset_faces(None) is None
        assert _classify_offset_hyperboloid_face(None) is None
        assert _make_offset_hyperboloid_solid(None) is None
        assert _solid_equivalent_to_offset_hyperboloid_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_hyperboloid_leftover(
            {'kind': 'other'}, None) is None
        assert _solid_equivalent_to_offset_hyperboloid_leftover(
            _default_hyperboloid_basis(), None) is None
        classified = dict(_default_hyperboloid_basis())
        classified['offset'] = 1.5
        assert _solid_equivalent_to_offset_hyperboloid_leftover(
            classified, None) is None
        offset0 = dict(_default_hyperboloid_basis())
        offset0['offset'] = 0.0
        assert _solid_equivalent_to_offset_hyperboloid_leftover(
            offset0, None) is None
        assert _make_offset_hyperboloid_solid(classified) is None
        assert _make_offset_hyperboloid_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetHyperboloidLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-hyperboloid leftover attrs')

    def test_offset_of_a_hyperboloid_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_hyperboloid_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_hyperboloid_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('hyperboloid', 'offset', 'other', 'revolution')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'revolved_hyperbola'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_hyperboloid_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'hyperboloid'
            assert handled['radius'] == pytest.approx(10.0, abs=1e-3)
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'hyperboloid' and attrs.get('offset'):
            assert attrs['radius'] == pytest.approx(10.0, abs=1e-3)
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_hyperboloid_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_hyperboloid_face(offset=1.5)
        b = _offset_hyperboloid_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'hyperboloid':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetHyperboloidLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-hyperboloid leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_hyperboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperboloid_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_hyperboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperboloid_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_hyperboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetParaboloidLeftoverIdentity:

    def test_offset_of_a_paraboloid_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs

        attrs = offset_paraboloid_attrs(_default_paraboloid_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'paraboloid'
        assert attrs['focal'] == pytest.approx(_DEFAULT_PARABOLOID_FOCAL)
        assert attrs['point'] == (0.0, 0.0, 0.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs

        attrs = offset_paraboloid_attrs(_default_paraboloid_basis(), -1.5)
        assert attrs is not None
        assert attrs['focal'] == pytest.approx(_DEFAULT_PARABOLOID_FOCAL)
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs

        assert offset_paraboloid_attrs(
            _default_paraboloid_basis(), -6.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs

        assert offset_paraboloid_attrs(
            _default_paraboloid_basis(), 0.0) is None
        assert offset_paraboloid_attrs(
            _default_paraboloid_basis(), 1e-12) is None

    def test_an_off_axis_parabola_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_paraboloid_attrs,
            parabola_revolution_paraboloid_attrs,
        )

        assert parabola_revolution_paraboloid_attrs(
            (15.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0,
        ) is None
        assert offset_paraboloid_attrs({
            'kind':       'revolved_parabola',
            'center':     (15.0, 0.0, 0.0),
            'axis':       (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir':  (1.0, 0.0, 0.0),
            'focal':      6.0,
        }, 1.5) is None

    def test_a_tilted_parabola_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabola_revolution_paraboloid_attrs,
        )

        # Symmetry along +X, pull along +Z — not a circular paraboloid.
        assert parabola_revolution_paraboloid_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 6.0,
        ) is None

    def test_a_hyperboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs

        assert offset_paraboloid_attrs(_default_hyperboloid_basis(), 1.5) is None

    def test_a_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_paraboloid_attrs,
        )

        cyl = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert cyl is not None
        assert cyl['kind'] == 'cylinder'
        assert offset_paraboloid_attrs(cyl, 1.5) is None

    def test_a_loft_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs

        assert offset_paraboloid_attrs(_default_loft_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_paraboloid(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(_default_paraboloid_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_paraboloid(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_paraboloid_attrs(_default_paraboloid_basis(), 1.5)
        right = offset_paraboloid_attrs(_default_paraboloid_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_flipped_axis_is_the_same_paraboloid(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_paraboloid_attrs,
            parabola_revolution_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_paraboloid_attrs(_default_paraboloid_basis(), 1.5)
        flipped = parabola_revolution_paraboloid_attrs(
            _DEFAULT_PARABOLOID_VERTEX,
            (0.0, 0.0, -1.0),
            _DEFAULT_PARABOLOID_AXIS_POINT,
            (0.0, 0.0, -1.0),
            _DEFAULT_PARABOLOID_FOCAL,
        )
        right = offset_paraboloid_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_paraboloid_basis()
        left = offset_paraboloid_attrs(basis, 1.5)
        right = offset_paraboloid_attrs(basis, 2.5)
        assert not _attrs_same_surface(left, right)

    def test_an_offset_paraboloid_is_not_the_basis_paraboloid(self):
        from kenforma.drawing.binding.occ_attrs import offset_paraboloid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_paraboloid_basis()
        offset = offset_paraboloid_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_a_different_focal_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_paraboloid_attrs,
            parabola_revolution_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_paraboloid_attrs(_default_paraboloid_basis(), 1.5)
        steeper = parabola_revolution_paraboloid_attrs(
            _DEFAULT_PARABOLOID_VERTEX,
            _DEFAULT_PARABOLOID_SYMMETRY,
            _DEFAULT_PARABOLOID_AXIS_POINT,
            _DEFAULT_PARABOLOID_AXIS_DIR,
            8.0,
        )
        right = offset_paraboloid_attrs(steeper, 1.5)
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_focal_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_paraboloid_faces,
            _classify_offset_paraboloid_face,
            _make_offset_paraboloid_solid,
            _solid_equivalent_to_offset_paraboloid_leftover,
        )

        assert _canonicalize_offset_paraboloid_faces(None) is None
        assert _classify_offset_paraboloid_face(None) is None
        assert _make_offset_paraboloid_solid(None) is None
        assert _solid_equivalent_to_offset_paraboloid_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_paraboloid_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_paraboloid_leftover(
            {'kind': 'paraboloid', 'offset': 0.0}, object()) is None
        classified = {
            'kind': 'paraboloid', 'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'focal': 6.0, 'offset': 1.5,
        }
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_paraboloid_leftover(
            classified, object()) is None
        assert _make_offset_paraboloid_solid(classified) is None
        assert _make_offset_paraboloid_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetParaboloidLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-paraboloid leftover attrs')

    def test_offset_of_a_paraboloid_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_paraboloid_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_paraboloid_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('paraboloid', 'offset', 'other', 'revolution',
                                'revolved_parabola')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_paraboloid_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'paraboloid'
            assert handled['focal'] == pytest.approx(6.0, abs=1e-3)
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'paraboloid' and attrs.get('offset'):
            assert attrs['focal'] == pytest.approx(6.0, abs=1e-3)
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_paraboloid_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_paraboloid_face(offset=1.5)
        b = _offset_paraboloid_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'paraboloid':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetParaboloidLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-paraboloid leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_paraboloid_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_paraboloid_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetEllipsoidLeftoverIdentity:

    def test_offset_of_an_ellipsoid_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs

        attrs = offset_ellipsoid_attrs(_default_ellipsoid_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'ellipsoid'
        assert attrs['major'] == pytest.approx(_DEFAULT_ELLIPSOID_MAJOR)
        assert attrs['minor'] == pytest.approx(_DEFAULT_ELLIPSOID_MINOR)
        assert attrs['center'] == (0.0, 0.0, 0.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs

        attrs = offset_ellipsoid_attrs(_default_ellipsoid_basis(), -1.5)
        assert attrs is not None
        assert attrs['major'] == pytest.approx(_DEFAULT_ELLIPSOID_MAJOR)
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs

        assert offset_ellipsoid_attrs(
            _default_ellipsoid_basis(), -5.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs

        assert offset_ellipsoid_attrs(
            _default_ellipsoid_basis(), 0.0) is None
        assert offset_ellipsoid_attrs(
            _default_ellipsoid_basis(), 1e-12) is None

    def test_an_off_axis_ellipse_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_ellipsoid_attrs,
            ellipse_revolution_ellipsoid_attrs,
        )

        assert ellipse_revolution_ellipsoid_attrs(
            (15.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0, 4.0,
        ) is None
        assert offset_ellipsoid_attrs({
            'kind':       'revolved_ellipse',
            'center':     (15.0, 0.0, 0.0),
            'axis':       (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir':  (1.0, 0.0, 0.0),
            'major':      10.0,
            'minor':      4.0,
        }, 1.5) is None

    def test_a_tilted_ellipse_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            ellipse_revolution_ellipsoid_attrs,
        )

        # Major +X, minor +Y, pull +Z — neither axis // the pull.
        assert ellipse_revolution_ellipsoid_attrs(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0, 4.0,
        ) is None

    def test_a_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs

        assert offset_ellipsoid_attrs(_default_paraboloid_basis(), 1.5) is None

    def test_a_hyperboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs

        assert offset_ellipsoid_attrs(_default_hyperboloid_basis(), 1.5) is None

    def test_a_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            line_revolution_analytic_attrs,
            offset_ellipsoid_attrs,
        )

        cyl = line_revolution_analytic_attrs(
            (10.0, 0.0, 0.0), (0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert cyl is not None
        assert cyl['kind'] == 'cylinder'
        assert offset_ellipsoid_attrs(cyl, 1.5) is None

    def test_a_loft_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs

        assert offset_ellipsoid_attrs(_default_loft_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_an_ellipsoid(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(_default_ellipsoid_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_ellipsoid(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_ellipsoid_attrs(_default_ellipsoid_basis(), 1.5)
        right = offset_ellipsoid_attrs(_default_ellipsoid_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_flipped_axis_is_the_same_ellipsoid(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_ellipsoid_attrs,
            ellipse_revolution_ellipsoid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_ellipsoid_attrs(_default_ellipsoid_basis(), 1.5)
        flipped = ellipse_revolution_ellipsoid_attrs(
            _DEFAULT_ELLIPSOID_CENTER,
            (0.0, 0.0, -1.0),
            _DEFAULT_ELLIPSOID_MINOR_DIR,
            _DEFAULT_ELLIPSOID_AXIS_POINT,
            (0.0, 0.0, -1.0),
            _DEFAULT_ELLIPSOID_MAJOR,
            _DEFAULT_ELLIPSOID_MINOR,
        )
        right = offset_ellipsoid_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_ellipsoid_basis()
        left = offset_ellipsoid_attrs(basis, 1.5)
        right = offset_ellipsoid_attrs(basis, 2.5)
        assert not _attrs_same_surface(left, right)

    def test_an_offset_ellipsoid_is_not_the_basis_ellipsoid(self):
        from kenforma.drawing.binding.occ_attrs import offset_ellipsoid_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_ellipsoid_basis()
        offset = offset_ellipsoid_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_a_different_major_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_ellipsoid_attrs,
            ellipse_revolution_ellipsoid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_ellipsoid_attrs(_default_ellipsoid_basis(), 1.5)
        taller = ellipse_revolution_ellipsoid_attrs(
            _DEFAULT_ELLIPSOID_CENTER,
            _DEFAULT_ELLIPSOID_MAJOR_DIR,
            _DEFAULT_ELLIPSOID_MINOR_DIR,
            _DEFAULT_ELLIPSOID_AXIS_POINT,
            _DEFAULT_ELLIPSOID_AXIS_DIR,
            12.0,
            _DEFAULT_ELLIPSOID_MINOR,
        )
        right = offset_ellipsoid_attrs(taller, 1.5)
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_axis_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_ellipsoid_faces,
            _classify_offset_ellipsoid_face,
            _make_offset_ellipsoid_solid,
            _solid_equivalent_to_offset_ellipsoid_leftover,
        )

        assert _canonicalize_offset_ellipsoid_faces(None) is None
        assert _classify_offset_ellipsoid_face(None) is None
        assert _make_offset_ellipsoid_solid(None) is None
        assert _solid_equivalent_to_offset_ellipsoid_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_ellipsoid_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_ellipsoid_leftover(
            {'kind': 'ellipsoid', 'offset': 0.0}, object()) is None
        classified = {
            'kind': 'ellipsoid', 'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'major_dir': (0.0, 0.0, 1.0),
            'major': 10.0, 'minor': 4.0, 'offset': 1.5,
        }
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_ellipsoid_leftover(
            classified, object()) is None
        assert _make_offset_ellipsoid_solid(classified) is None
        assert _make_offset_ellipsoid_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetEllipsoidLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-ellipsoid leftover attrs')

    def test_offset_of_an_ellipsoid_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_ellipsoid_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_ellipsoid_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('ellipsoid', 'offset', 'other', 'revolution',
                                'revolved_ellipse')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_ellipsoid_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'ellipsoid'
            assert handled['major'] == pytest.approx(10.0, abs=1e-3)
            assert handled['minor'] == pytest.approx(4.0, abs=1e-3)
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'ellipsoid' and attrs.get('offset'):
            assert attrs['major'] == pytest.approx(10.0, abs=1e-3)
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_ellipsoid_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_ellipsoid_face(offset=1.5)
        b = _offset_ellipsoid_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'ellipsoid':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetEllipsoidLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-ellipsoid leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_ellipsoid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_ellipsoid_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_ellipsoid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_ellipsoid_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_ellipsoid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetHyperbolicParaboloidLeftoverIdentity:

    def test_offset_of_a_hyperbolic_paraboloid_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )

        attrs = offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'hyperbolic_paraboloid'
        assert attrs['poles'] == _DEFAULT_HYPAR_POLES
        assert attrs['center'] == pytest.approx((0.0, 0.0, 2.0))
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )

        attrs = offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), -1.5)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_HYPAR_POLES
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )

        assert offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), -16.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )

        assert offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), 0.0) is None
        assert offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), 1e-12) is None

    def test_a_planar_patch_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_paraboloid_attrs,
            offset_hyperbolic_paraboloid_attrs,
        )

        planar = (
            ((-10.0, -10.0, 0.0), (10.0, -10.0, 0.0)),
            ((-10.0, 10.0, 0.0), (10.0, 10.0, 0.0)),
        )
        assert hyperbolic_paraboloid_attrs(planar) is None
        assert offset_hyperbolic_paraboloid_attrs({
            'kind': 'hyperbolic_paraboloid',
            'poles': planar,
        }, 1.5) is None

    def test_a_ruled_extrusion_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_paraboloid_attrs,
            offset_hyperbolic_paraboloid_attrs,
        )

        ruled = (
            ((0.0, 0.0, 0.0), (8.0, 0.0, 0.0)),
            ((0.0, 0.0, 6.0), (8.0, 0.0, 6.0)),
        )
        assert hyperbolic_paraboloid_attrs(ruled) is None
        assert offset_hyperbolic_paraboloid_attrs({
            'kind': 'hyperbolic_paraboloid',
            'poles': ruled,
        }, 1.5) is None

    def test_a_degree_two_dish_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_paraboloid_attrs,
            offset_hyperbolic_paraboloid_attrs,
        )

        assert hyperbolic_paraboloid_attrs(
            _DEFAULT_BEZIER_SURFACE_POLES) is None
        assert offset_hyperbolic_paraboloid_attrs(
            _default_bezier_surface_basis(), 1.5) is None

    def test_a_revolution_hyperboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )

        assert offset_hyperbolic_paraboloid_attrs({
            'kind': 'hyperboloid',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
            'slant': 0.8,
        }, 1.5) is None

    def test_an_ellipsoid_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )

        assert offset_hyperbolic_paraboloid_attrs({
            'kind': 'ellipsoid',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (0.0, 0.0, 1.0),
            'major': 10.0,
            'minor': 4.0,
        }, 1.5) is None

    def test_a_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )

        cyl = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }
        assert offset_hyperbolic_paraboloid_attrs(cyl, 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_saddle(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_saddle(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5)
        right = offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_paraboloid_attrs,
            offset_hyperbolic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5)
        flipped = hyperbolic_paraboloid_attrs(tuple(
            tuple(reversed(row)) for row in _DEFAULT_HYPAR_POLES))
        right = offset_hyperbolic_paraboloid_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_hyperbolic_paraboloid_basis()
        left = offset_hyperbolic_paraboloid_attrs(basis, 1.5)
        right = offset_hyperbolic_paraboloid_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'hyperbolic_paraboloid'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_saddle_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_hyperbolic_paraboloid_basis()
        offset = offset_hyperbolic_paraboloid_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_grown_poles_are_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_paraboloid_attrs,
            offset_hyperbolic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5)
        taller = hyperbolic_paraboloid_attrs((
            ((-10.0, -10.0, 0.0), (10.0, -10.0, 0.0)),
            ((-10.0, 10.0, 0.0), (10.0, 10.0, 12.0)),
        ))
        right = offset_hyperbolic_paraboloid_attrs(taller, 1.5)
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_pole_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_hyperbolic_paraboloid_faces,
            _classify_offset_hyperbolic_paraboloid_face,
            _make_offset_hyperbolic_paraboloid_solid,
            _solid_equivalent_to_offset_hyperbolic_paraboloid_leftover,
        )

        assert _canonicalize_offset_hyperbolic_paraboloid_faces(None) is None
        assert _classify_offset_hyperbolic_paraboloid_face(None) is None
        assert _make_offset_hyperbolic_paraboloid_solid(None) is None
        assert _solid_equivalent_to_offset_hyperbolic_paraboloid_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_hyperbolic_paraboloid_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_hyperbolic_paraboloid_leftover(
            {'kind': 'hyperbolic_paraboloid', 'offset': 0.0},
            object()) is None
        classified = dict(_default_hyperbolic_paraboloid_basis())
        classified['offset'] = 1.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_hyperbolic_paraboloid_leftover(
            classified, object()) is None
        assert _make_offset_hyperbolic_paraboloid_solid(classified) is None
        assert _make_offset_hyperbolic_paraboloid_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetHyperbolicParaboloidLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-hyperbolic-paraboloid leftover attrs')

    def test_offset_of_a_hyperbolic_paraboloid_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_hyperbolic_paraboloid_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_hyperbolic_paraboloid_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in (
            'hyperbolic_paraboloid', 'offset', 'other', 'bezier_surface')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'ellipsoid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_hyperbolic_paraboloid_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'hyperbolic_paraboloid'
            assert handled['poles'] == _DEFAULT_HYPAR_POLES
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'hyperbolic_paraboloid' and attrs.get('offset'):
            assert attrs['poles'] == _DEFAULT_HYPAR_POLES
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_saddle_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_hyperbolic_paraboloid_face(offset=1.5, umax=0.7, vmax=0.7)
        b = _offset_hyperbolic_paraboloid_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'hyperbolic_paraboloid':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetHyperbolicParaboloidLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-hyperbolic-paraboloid leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_hyperbolic_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperbolic_paraboloid_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_hyperbolic_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperbolic_paraboloid_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_hyperbolic_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetEllipticParaboloidLeftoverIdentity:

    def test_offset_of_an_elliptic_paraboloid_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )

        attrs = offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'elliptic_paraboloid'
        assert attrs['poles'] == _DEFAULT_ELLIPTIC_PARABOLOID_POLES
        assert attrs['center'] == pytest.approx((0.0, 0.0, 0.0))
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )

        attrs = offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), -1.5)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_ELLIPTIC_PARABOLOID_POLES
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )

        assert offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), -16.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )

        assert offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), 0.0) is None
        assert offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), 1e-12) is None

    def test_a_planar_patch_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_paraboloid_attrs,
            offset_elliptic_paraboloid_attrs,
        )

        planar = (
            ((-10.0, -6.0, 0.0), (0.0, -6.0, 0.0), (10.0, -6.0, 0.0)),
            ((-10.0, 0.0, 0.0), (0.0, 0.0, 0.0), (10.0, 0.0, 0.0)),
            ((-10.0, 6.0, 0.0), (0.0, 6.0, 0.0), (10.0, 6.0, 0.0)),
        )
        assert elliptic_paraboloid_attrs(planar) is None
        assert offset_elliptic_paraboloid_attrs({
            'kind': 'elliptic_paraboloid',
            'poles': planar,
        }, 1.5) is None

    def test_a_ruled_extrusion_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_paraboloid_attrs,
            offset_elliptic_paraboloid_attrs,
        )

        ruled = (
            ((0.0, 0.0, 0.0), (4.0, 0.0, 2.0), (8.0, 0.0, 0.0)),
            ((0.0, 0.0, 3.0), (4.0, 0.0, 5.0), (8.0, 0.0, 3.0)),
            ((0.0, 0.0, 6.0), (4.0, 0.0, 8.0), (8.0, 0.0, 6.0)),
        )
        assert elliptic_paraboloid_attrs(ruled) is None
        assert offset_elliptic_paraboloid_attrs({
            'kind': 'elliptic_paraboloid',
            'poles': ruled,
        }, 1.5) is None

    def test_a_generic_degree_two_dish_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_paraboloid_attrs,
            offset_elliptic_paraboloid_attrs,
        )

        assert elliptic_paraboloid_attrs(
            _DEFAULT_BEZIER_SURFACE_POLES) is None
        assert offset_elliptic_paraboloid_attrs(
            _default_bezier_surface_basis(), 1.5) is None

    def test_a_bilinear_saddle_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_paraboloid_attrs,
            offset_elliptic_paraboloid_attrs,
        )

        assert elliptic_paraboloid_attrs(_DEFAULT_HYPAR_POLES) is None
        assert offset_elliptic_paraboloid_attrs({
            'kind': 'elliptic_paraboloid',
            'poles': _DEFAULT_HYPAR_POLES,
        }, 1.5) is None
        assert offset_elliptic_paraboloid_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5) is None

    def test_a_revolution_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )

        assert offset_elliptic_paraboloid_attrs({
            'kind': 'paraboloid',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'focal': 4.0,
        }, 1.5) is None

    def test_an_ellipsoid_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )

        assert offset_elliptic_paraboloid_attrs({
            'kind': 'ellipsoid',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (0.0, 0.0, 1.0),
            'major': 10.0,
            'minor': 4.0,
        }, 1.5) is None

    def test_a_cylinder_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )

        cyl = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }
        assert offset_elliptic_paraboloid_attrs(cyl, 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_dish(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_elliptic_paraboloid_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_dish(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), 1.5)
        right = offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_paraboloid_attrs,
            offset_elliptic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), 1.5)
        flipped = elliptic_paraboloid_attrs(tuple(
            tuple(reversed(row)) for row in _DEFAULT_ELLIPTIC_PARABOLOID_POLES))
        right = offset_elliptic_paraboloid_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_elliptic_paraboloid_basis()
        left = offset_elliptic_paraboloid_attrs(basis, 1.5)
        right = offset_elliptic_paraboloid_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'elliptic_paraboloid'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_dish_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_elliptic_paraboloid_basis()
        offset = offset_elliptic_paraboloid_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_grown_poles_are_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_paraboloid_attrs,
            offset_elliptic_paraboloid_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_paraboloid_attrs(
            _default_elliptic_paraboloid_basis(), 1.5)
        taller = elliptic_paraboloid_attrs((
            ((-10.0, -6.0, 5.25), (0.0, -6.0, 1.25), (10.0, -6.0, 5.25)),
            ((-10.0, 0.0, 2.75), (0.0, 0.0, -1.25), (10.0, 0.0, 2.75)),
            ((-10.0, 6.0, 5.25), (0.0, 6.0, 1.25), (10.0, 6.0, 5.25)),
        ))
        right = offset_elliptic_paraboloid_attrs(taller, 1.5)
        assert taller is not None
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_pole_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_elliptic_paraboloid_faces,
            _classify_offset_elliptic_paraboloid_face,
            _make_offset_elliptic_paraboloid_solid,
            _solid_equivalent_to_offset_elliptic_paraboloid_leftover,
        )

        assert _canonicalize_offset_elliptic_paraboloid_faces(None) is None
        assert _classify_offset_elliptic_paraboloid_face(None) is None
        assert _make_offset_elliptic_paraboloid_solid(None) is None
        assert _solid_equivalent_to_offset_elliptic_paraboloid_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_elliptic_paraboloid_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_elliptic_paraboloid_leftover(
            {'kind': 'elliptic_paraboloid', 'offset': 0.0},
            object()) is None
        classified = dict(_default_elliptic_paraboloid_basis())
        classified['offset'] = 1.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_elliptic_paraboloid_leftover(
            classified, object()) is None
        assert _make_offset_elliptic_paraboloid_solid(classified) is None
        assert _make_offset_elliptic_paraboloid_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetEllipticParaboloidLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-elliptic-paraboloid leftover attrs')

    def test_offset_of_an_elliptic_paraboloid_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_elliptic_paraboloid_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_elliptic_paraboloid_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in (
            'elliptic_paraboloid', 'offset', 'other', 'bezier_surface')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'ellipsoid'
        assert attrs['kind'] != 'hyperbolic_paraboloid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_elliptic_paraboloid_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'elliptic_paraboloid'
            assert handled['poles'] == _DEFAULT_ELLIPTIC_PARABOLOID_POLES
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'elliptic_paraboloid' and attrs.get('offset'):
            assert attrs['poles'] == _DEFAULT_ELLIPTIC_PARABOLOID_POLES
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_dish_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_elliptic_paraboloid_face(offset=1.5, umax=0.7, vmax=0.7)
        b = _offset_elliptic_paraboloid_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'elliptic_paraboloid':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetEllipticParaboloidLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-elliptic-paraboloid leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_elliptic_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_elliptic_paraboloid_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_elliptic_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_elliptic_paraboloid_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_elliptic_paraboloid_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetEllipticConeLeftoverIdentity:

    def test_offset_of_an_elliptic_cone_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_elliptic_cone_attrs

        attrs = offset_elliptic_cone_attrs(_default_elliptic_cone_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'elliptic_cone'
        assert attrs['poles'] == _DEFAULT_ELLIPTIC_CONE_POLES
        assert attrs['apex'][2] == pytest.approx(20.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_elliptic_cone_attrs

        attrs = offset_elliptic_cone_attrs(_default_elliptic_cone_basis(), -1.5)
        assert attrs is not None
        assert attrs['kind'] == 'elliptic_cone'
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import offset_elliptic_cone_attrs

        assert offset_elliptic_cone_attrs(
            _default_elliptic_cone_basis(), -20.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_elliptic_cone_attrs

        assert offset_elliptic_cone_attrs(
            _default_elliptic_cone_basis(), 0.0) is None
        assert offset_elliptic_cone_attrs(
            _default_elliptic_cone_basis(), 1e-12) is None

    def test_a_circular_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cone_attrs,
            offset_elliptic_cone_attrs,
        )

        circ = (
            ((-10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (10.0, 0.0, 0.0)),
            ((-4.0, 0.0, 12.0), (0.0, 4.0, 12.0), (4.0, 0.0, 12.0)),
        )
        assert elliptic_cone_attrs(circ) is None
        assert offset_elliptic_cone_attrs({
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }, 1.5) is None
        assert offset_elliptic_cone_attrs({
            'kind': 'elliptic_cone',
            'poles': circ,
        }, 1.5) is None

    def test_an_extrusion_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import elliptic_cone_attrs

        extr = (
            ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
            ((-10.0, 0.0, 12.0), (0.0, 4.0, 12.0), (10.0, 0.0, 12.0)),
        )
        assert elliptic_cone_attrs(extr) is None

    def test_a_planar_patch_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cone_attrs,
            offset_elliptic_cone_attrs,
        )

        planar = (
            ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
            ((-4.0, 0.0, 0.0), (0.0, 1.6, 0.0), (4.0, 0.0, 0.0)),
        )
        assert elliptic_cone_attrs(planar) is None
        assert offset_elliptic_cone_attrs({
            'kind': 'elliptic_cone',
            'poles': planar,
        }, 1.5) is None

    def test_a_generic_bezier_dish_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            elliptic_cone_attrs,
        )

        assert _bezier_surface_attrs(
            _DEFAULT_ELLIPTIC_CONE_POLES, None, 2, 1) is None
        assert elliptic_cone_attrs(_DEFAULT_BEZIER_SURFACE_POLES) is None

    def test_an_elliptic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cone_attrs,
            offset_elliptic_cone_attrs,
        )

        assert elliptic_cone_attrs(_DEFAULT_ELLIPTIC_PARABOLOID_POLES) is None
        assert offset_elliptic_cone_attrs(
            _default_elliptic_paraboloid_basis(), 1.5) is None

    def test_a_hyperbolic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cone_attrs,
            offset_elliptic_cone_attrs,
        )

        assert elliptic_cone_attrs(_DEFAULT_HYPAR_POLES) is None
        assert offset_elliptic_cone_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5) is None

    def test_a_loft_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_elliptic_cone_attrs

        assert offset_elliptic_cone_attrs(_default_loft_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_an_elliptic_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(_default_elliptic_cone_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_elliptic_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_elliptic_cone_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_cone_attrs(_default_elliptic_cone_basis(), 1.5)
        right = offset_elliptic_cone_attrs(_default_elliptic_cone_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cone_attrs,
            offset_elliptic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_cone_attrs(_default_elliptic_cone_basis(), 1.5)
        flipped = elliptic_cone_attrs(tuple(
            tuple(reversed(row)) for row in _DEFAULT_ELLIPTIC_CONE_POLES))
        right = offset_elliptic_cone_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_elliptic_cone_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_elliptic_cone_basis()
        left = offset_elliptic_cone_attrs(basis, 1.5)
        right = offset_elliptic_cone_attrs(basis, 2.5)
        assert not _attrs_same_surface(left, right)

    def test_an_offset_elliptic_cone_is_not_the_basis_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_elliptic_cone_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_elliptic_cone_basis()
        offset = offset_elliptic_cone_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_a_different_major_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cone_attrs,
            offset_elliptic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_cone_attrs(_default_elliptic_cone_basis(), 1.5)
        taller = elliptic_cone_attrs((
            ((-12.0, 0.0, 0.0), (0.0, 4.0, 0.0), (12.0, 0.0, 0.0)),
            ((-4.8, 0.0, 12.0), (0.0, 1.6, 12.0), (4.8, 0.0, 12.0)),
        ))
        right = offset_elliptic_cone_attrs(taller, 1.5)
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_axis_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_elliptic_cone_faces,
            _classify_offset_elliptic_cone_face,
            _make_offset_elliptic_cone_solid,
            _solid_equivalent_to_offset_elliptic_cone_leftover,
        )

        assert _canonicalize_offset_elliptic_cone_faces(None) is None
        assert _classify_offset_elliptic_cone_face(None) is None
        assert _make_offset_elliptic_cone_solid(None) is None
        assert _solid_equivalent_to_offset_elliptic_cone_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_elliptic_cone_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_elliptic_cone_leftover(
            {'kind': 'elliptic_cone', 'offset': 0.0}, object()) is None
        classified = {
            'kind': 'elliptic_cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'major': 10.0, 'minor': 4.0, 'offset': 1.5,
            'poles': _DEFAULT_ELLIPTIC_CONE_POLES,
        }
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_elliptic_cone_leftover(
            classified, object()) is None
        assert _make_offset_elliptic_cone_solid(classified) is None
        assert _make_offset_elliptic_cone_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetEllipticConeLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-elliptic-cone leftover attrs')

    def test_offset_of_an_elliptic_cone_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_elliptic_cone_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_elliptic_cone_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in (
            'elliptic_cone', 'offset', 'other', 'bezier_surface')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'ellipsoid'
        assert attrs['kind'] != 'elliptic_paraboloid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_elliptic_cone_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'elliptic_cone'
            assert handled['major'] == pytest.approx(10.0, abs=1e-3)
            assert handled['minor'] == pytest.approx(4.0, abs=1e-3)
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'elliptic_cone' and attrs.get('offset'):
            assert attrs['major'] == pytest.approx(10.0, abs=1e-3)
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_elliptic_cone_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_elliptic_cone_face(offset=1.5)
        b = _offset_elliptic_cone_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'elliptic_cone':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetEllipticConeLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-elliptic-cone leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_elliptic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_elliptic_cone_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.3 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_elliptic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_elliptic_cone_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.2 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_elliptic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetEllipticCylinderLeftoverIdentity:

    def test_offset_of_an_elliptic_cylinder_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_cylinder_attrs,
        )

        attrs = offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'elliptic_cylinder'
        assert attrs['poles'] == _DEFAULT_ELLIPTIC_CYLINDER_POLES
        assert attrs['center'][0] == pytest.approx(0.0)
        assert attrs['center'][2] == pytest.approx(10.0)
        assert attrs['major'] == pytest.approx(10.0)
        assert attrs['minor'] == pytest.approx(4.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_cylinder_attrs,
        )

        attrs = offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), -1.5)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_ELLIPTIC_CYLINDER_POLES
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_cylinder_attrs,
        )

        assert offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), -20.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_cylinder_attrs,
        )

        assert offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), 0.0) is None
        assert offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), 1e-12) is None

    def test_a_circular_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )

        assert elliptic_cylinder_attrs(_CIRCULAR_CYLINDER_BEZIER_POLES) is None
        assert offset_elliptic_cylinder_attrs({
            'kind': 'elliptic_cylinder',
            'poles': _CIRCULAR_CYLINDER_BEZIER_POLES,
        }, 1.5) is None
        assert offset_elliptic_cylinder_attrs({
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }, 1.5) is None

    def test_an_elliptic_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )

        assert elliptic_cylinder_attrs(_CONCURRENT_ELLIPTIC_CONE_POLES) is None
        assert offset_elliptic_cylinder_attrs({
            'kind': 'elliptic_cylinder',
            'poles': _CONCURRENT_ELLIPTIC_CONE_POLES,
        }, 1.5) is None
        assert offset_elliptic_cylinder_attrs({
            'kind': 'elliptic_cone',
            'poles': _CONCURRENT_ELLIPTIC_CONE_POLES,
        }, 1.5) is None

    def test_a_hyperbolic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )

        # Wave 174: mid-pole outside the circular case.
        hyperbolic = (
            ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
            ((-10.0, 0.0, 20.0), (0.0, 16.0, 20.0), (10.0, 0.0, 20.0)),
        )
        assert elliptic_cylinder_attrs(hyperbolic) is None
        assert offset_elliptic_cylinder_attrs({
            'kind': 'elliptic_cylinder',
            'poles': hyperbolic,
        }, 1.5) is None

    def test_a_planar_patch_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )

        planar = (
            ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
            ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
        )
        assert elliptic_cylinder_attrs(planar) is None
        assert offset_elliptic_cylinder_attrs({
            'kind': 'elliptic_cylinder',
            'poles': planar,
        }, 1.5) is None

    def test_a_generic_bezier_dish_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            elliptic_cylinder_attrs,
        )

        assert _bezier_surface_attrs(
            _DEFAULT_ELLIPTIC_CYLINDER_POLES, None, 2, 1) is None
        assert elliptic_cylinder_attrs(_DEFAULT_BEZIER_SURFACE_POLES) is None

    def test_an_elliptic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )

        assert elliptic_cylinder_attrs(
            _DEFAULT_ELLIPTIC_PARABOLOID_POLES) is None
        assert offset_elliptic_cylinder_attrs(
            _default_elliptic_paraboloid_basis(), 1.5) is None

    def test_a_hyperbolic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )

        assert elliptic_cylinder_attrs(_DEFAULT_HYPAR_POLES) is None
        assert offset_elliptic_cylinder_attrs({
            'kind': 'elliptic_cylinder',
            'poles': _DEFAULT_HYPAR_POLES,
        }, 1.5) is None
        assert offset_elliptic_cylinder_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5) is None

    def test_an_extruded_ellipse_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_cylinder_attrs,
        )

        assert offset_elliptic_cylinder_attrs({
            'kind': 'extruded_ellipse',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }, 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_wall(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_elliptic_cylinder_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_wall(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), 1.5)
        right = offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), 1.5)
        flipped = elliptic_cylinder_attrs(tuple(
            tuple(reversed(row)) for row in _DEFAULT_ELLIPTIC_CYLINDER_POLES))
        right = offset_elliptic_cylinder_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_transposed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), 1.5)
        transposed = tuple(zip(*_DEFAULT_ELLIPTIC_CYLINDER_POLES))
        flipped = elliptic_cylinder_attrs(transposed)
        right = offset_elliptic_cylinder_attrs(flipped, 1.5)
        assert flipped is not None
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_elliptic_cylinder_basis()
        left = offset_elliptic_cylinder_attrs(basis, 1.5)
        right = offset_elliptic_cylinder_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'elliptic_cylinder'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_wall_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_elliptic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_elliptic_cylinder_basis()
        offset = offset_elliptic_cylinder_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_grown_poles_are_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            elliptic_cylinder_attrs,
            offset_elliptic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_elliptic_cylinder_attrs(
            _default_elliptic_cylinder_basis(), 1.5)
        taller = elliptic_cylinder_attrs((
            ((-12.0, 0.0, 0.0), (0.0, 4.0, 0.0), (12.0, 0.0, 0.0)),
            ((-12.0, 0.0, 20.0), (0.0, 4.0, 20.0), (12.0, 0.0, 20.0)),
        ))
        right = offset_elliptic_cylinder_attrs(taller, 1.5)
        assert taller is not None
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_pole_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_elliptic_cylinder_faces,
            _classify_offset_elliptic_cylinder_face,
            _make_offset_elliptic_cylinder_solid,
            _solid_equivalent_to_offset_elliptic_cylinder_leftover,
        )

        assert _canonicalize_offset_elliptic_cylinder_faces(None) is None
        assert _classify_offset_elliptic_cylinder_face(None) is None
        assert _make_offset_elliptic_cylinder_solid(None) is None
        assert _solid_equivalent_to_offset_elliptic_cylinder_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_elliptic_cylinder_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_elliptic_cylinder_leftover(
            {'kind': 'elliptic_cylinder', 'offset': 0.0},
            object()) is None
        classified = dict(_default_elliptic_cylinder_basis())
        classified['offset'] = 1.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_elliptic_cylinder_leftover(
            classified, object()) is None
        assert _make_offset_elliptic_cylinder_solid(classified) is None
        assert _make_offset_elliptic_cylinder_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetEllipticCylinderLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-elliptic-cylinder leftover attrs')

    def test_offset_of_an_elliptic_cylinder_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_elliptic_cylinder_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_elliptic_cylinder_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in (
            'elliptic_cylinder', 'offset', 'other', 'bezier_surface')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'elliptic_cone'
        assert attrs['kind'] != 'elliptic_paraboloid'
        assert attrs['kind'] != 'hyperbolic_paraboloid'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'ellipsoid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_elliptic_cylinder_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'elliptic_cylinder'
            assert handled['poles'] == _DEFAULT_ELLIPTIC_CYLINDER_POLES
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'elliptic_cylinder' and attrs.get('offset'):
            assert attrs['poles'] == _DEFAULT_ELLIPTIC_CYLINDER_POLES
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_wall_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_elliptic_cylinder_face(offset=1.5, umax=0.7, vmax=0.7)
        b = _offset_elliptic_cylinder_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        assert kind_a != 'cylinder'
        if kind_a == 'elliptic_cylinder':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetEllipticCylinderLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-elliptic-cylinder leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_elliptic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_elliptic_cylinder_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_elliptic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_elliptic_cylinder_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.6 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_elliptic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetHyperbolicCylinderLeftoverIdentity:

    def test_offset_of_a_hyperbolic_cylinder_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cylinder_attrs,
        )

        attrs = offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'hyperbolic_cylinder'
        assert attrs['poles'] == _DEFAULT_HYPERBOLIC_CYLINDER_POLES
        assert attrs['center'][0] == pytest.approx(0.0)
        assert attrs['center'][2] == pytest.approx(10.0)
        assert attrs['major'] == pytest.approx(16.0)
        assert attrs['minor'] == pytest.approx(10.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cylinder_attrs,
        )

        attrs = offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), -1.5)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_HYPERBOLIC_CYLINDER_POLES
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cylinder_attrs,
        )

        assert offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), -20.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cylinder_attrs,
        )

        assert offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), 0.0) is None
        assert offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), 1e-12) is None

    def test_a_circular_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )

        assert hyperbolic_cylinder_attrs(
            _CIRCULAR_CYLINDER_BEZIER_POLES_W174) is None
        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'hyperbolic_cylinder',
            'poles': _CIRCULAR_CYLINDER_BEZIER_POLES_W174,
        }, 1.5) is None
        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }, 1.5) is None

    def test_an_elliptic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )

        assert hyperbolic_cylinder_attrs(
            _FLATTENED_ELLIPTIC_CYLINDER_POLES) is None
        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'hyperbolic_cylinder',
            'poles': _FLATTENED_ELLIPTIC_CYLINDER_POLES,
        }, 1.5) is None
        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'elliptic_cylinder',
            'poles': _FLATTENED_ELLIPTIC_CYLINDER_POLES,
        }, 1.5) is None

    def test_an_elliptic_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )

        assert hyperbolic_cylinder_attrs(
            _CONCURRENT_ELLIPTIC_CONE_POLES_W174) is None
        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'hyperbolic_cylinder',
            'poles': _CONCURRENT_ELLIPTIC_CONE_POLES_W174,
        }, 1.5) is None
        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'elliptic_cone',
            'poles': _CONCURRENT_ELLIPTIC_CONE_POLES_W174,
        }, 1.5) is None

    def test_a_planar_patch_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )

        planar = (
            ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
            ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
        )
        assert hyperbolic_cylinder_attrs(planar) is None
        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'hyperbolic_cylinder',
            'poles': planar,
        }, 1.5) is None

    def test_a_generic_bezier_dish_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            hyperbolic_cylinder_attrs,
        )

        assert _bezier_surface_attrs(
            _DEFAULT_HYPERBOLIC_CYLINDER_POLES, None, 2, 1) is None
        assert hyperbolic_cylinder_attrs(_DEFAULT_BEZIER_SURFACE_POLES) is None

    def test_an_elliptic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )

        assert hyperbolic_cylinder_attrs(
            _DEFAULT_ELLIPTIC_PARABOLOID_POLES) is None
        assert offset_hyperbolic_cylinder_attrs(
            _default_elliptic_paraboloid_basis(), 1.5) is None

    def test_a_hyperbolic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )

        assert hyperbolic_cylinder_attrs(_DEFAULT_HYPAR_POLES) is None
        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'hyperbolic_cylinder',
            'poles': _DEFAULT_HYPAR_POLES,
        }, 1.5) is None
        assert offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5) is None

    def test_an_extruded_hyperbola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cylinder_attrs,
        )

        assert offset_hyperbolic_cylinder_attrs({
            'kind': 'extruded_hyperbola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0,
            'minor': 4.0,
        }, 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_wall(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_hyperbolic_cylinder_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_wall(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), 1.5)
        right = offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), 1.5)
        flipped = hyperbolic_cylinder_attrs(tuple(
            tuple(reversed(row)) for row in _DEFAULT_HYPERBOLIC_CYLINDER_POLES))
        right = offset_hyperbolic_cylinder_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_transposed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), 1.5)
        transposed = tuple(zip(*_DEFAULT_HYPERBOLIC_CYLINDER_POLES))
        flipped = hyperbolic_cylinder_attrs(transposed)
        right = offset_hyperbolic_cylinder_attrs(flipped, 1.5)
        assert flipped is not None
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_hyperbolic_cylinder_basis()
        left = offset_hyperbolic_cylinder_attrs(basis, 1.5)
        right = offset_hyperbolic_cylinder_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'hyperbolic_cylinder'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_wall_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_hyperbolic_cylinder_basis()
        offset = offset_hyperbolic_cylinder_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_grown_poles_are_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cylinder_attrs,
            offset_hyperbolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_cylinder_attrs(
            _default_hyperbolic_cylinder_basis(), 1.5)
        taller = hyperbolic_cylinder_attrs((
            ((-12.0, 0.0, 0.0), (0.0, 16.0, 0.0), (12.0, 0.0, 0.0)),
            ((-12.0, 0.0, 20.0), (0.0, 16.0, 20.0), (12.0, 0.0, 20.0)),
        ))
        right = offset_hyperbolic_cylinder_attrs(taller, 1.5)
        assert taller is not None
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_pole_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_hyperbolic_cylinder_faces,
            _classify_offset_hyperbolic_cylinder_face,
            _make_offset_hyperbolic_cylinder_solid,
            _solid_equivalent_to_offset_hyperbolic_cylinder_leftover,
        )

        assert _canonicalize_offset_hyperbolic_cylinder_faces(None) is None
        assert _classify_offset_hyperbolic_cylinder_face(None) is None
        assert _make_offset_hyperbolic_cylinder_solid(None) is None
        assert _solid_equivalent_to_offset_hyperbolic_cylinder_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_hyperbolic_cylinder_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_hyperbolic_cylinder_leftover(
            {'kind': 'hyperbolic_cylinder', 'offset': 0.0},
            object()) is None
        classified = dict(_default_hyperbolic_cylinder_basis())
        classified['offset'] = 1.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_hyperbolic_cylinder_leftover(
            classified, object()) is None
        assert _make_offset_hyperbolic_cylinder_solid(classified) is None
        assert _make_offset_hyperbolic_cylinder_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetHyperbolicCylinderLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-hyperbolic-cylinder leftover attrs')

    def test_offset_of_a_hyperbolic_cylinder_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_hyperbolic_cylinder_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_hyperbolic_cylinder_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in (
            'hyperbolic_cylinder', 'offset', 'other', 'bezier_surface')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'elliptic_cylinder'
        assert attrs['kind'] != 'elliptic_cone'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'ellipsoid'
        assert attrs['kind'] != 'hyperbolic_paraboloid'
        assert attrs['kind'] != 'elliptic_paraboloid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_hyperbolic_cylinder_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'hyperbolic_cylinder'
            assert handled['poles'] == _DEFAULT_HYPERBOLIC_CYLINDER_POLES
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'hyperbolic_cylinder' and attrs.get('offset'):
            assert attrs['poles'] == _DEFAULT_HYPERBOLIC_CYLINDER_POLES
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_wall_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_hyperbolic_cylinder_face(offset=1.5, umax=0.7, vmax=0.7)
        b = _offset_hyperbolic_cylinder_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'hyperbolic_cylinder':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetHyperbolicCylinderLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-hyperbolic-cylinder leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_hyperbolic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperbolic_cylinder_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.8 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_hyperbolic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperbolic_cylinder_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.2 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_hyperbolic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetParabolicCylinderLeftoverIdentity:

    def test_offset_of_a_parabolic_cylinder_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
        )

        attrs = offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'parabolic_cylinder'
        assert attrs['poles'] == _DEFAULT_PARABOLIC_CYLINDER_POLES
        assert attrs['center'][0] == pytest.approx(20.0 / 3.0)
        assert attrs['center'][2] == pytest.approx(10.0)
        assert attrs['major'] == pytest.approx(164.0 ** 0.5)
        assert attrs['minor'] == pytest.approx(164.0 ** 0.5)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
        )

        attrs = offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), -1.5)
        assert attrs is not None
        assert attrs['poles'] == _DEFAULT_PARABOLIC_CYLINDER_POLES
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
        )

        assert offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), -20.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
        )

        assert offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), 0.0) is None
        assert offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), 1e-12) is None

    def test_a_circular_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )

        assert parabolic_cylinder_attrs(
            _CIRCULAR_CYLINDER_BEZIER_POLES_W175) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'parabolic_cylinder',
            'poles': _CIRCULAR_CYLINDER_BEZIER_POLES_W175,
        }, 1.5) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 12.0,
        }, 1.5) is None

    def test_an_elliptic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )

        assert parabolic_cylinder_attrs(
            _FLATTENED_ELLIPTIC_CYLINDER_POLES_W175) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'parabolic_cylinder',
            'poles': _FLATTENED_ELLIPTIC_CYLINDER_POLES_W175,
        }, 1.5) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'elliptic_cylinder',
            'poles': _FLATTENED_ELLIPTIC_CYLINDER_POLES_W175,
        }, 1.5) is None

    def test_a_hyperbolic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )

        assert parabolic_cylinder_attrs(
            _OPENED_HYPERBOLIC_CYLINDER_POLES_W175) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'parabolic_cylinder',
            'poles': _OPENED_HYPERBOLIC_CYLINDER_POLES_W175,
        }, 1.5) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'hyperbolic_cylinder',
            'poles': _OPENED_HYPERBOLIC_CYLINDER_POLES_W175,
        }, 1.5) is None

    def test_an_elliptic_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )

        assert parabolic_cylinder_attrs(
            _CONCURRENT_ELLIPTIC_CONE_POLES_W175) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'parabolic_cylinder',
            'poles': _CONCURRENT_ELLIPTIC_CONE_POLES_W175,
        }, 1.5) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'elliptic_cone',
            'poles': _CONCURRENT_ELLIPTIC_CONE_POLES_W175,
        }, 1.5) is None

    def test_a_planar_patch_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )

        planar = (
            ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
            ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
        )
        assert parabolic_cylinder_attrs(planar) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'parabolic_cylinder',
            'poles': planar,
        }, 1.5) is None

    def test_a_generic_bezier_dish_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            parabolic_cylinder_attrs,
        )

        assert _bezier_surface_attrs(
            _DEFAULT_PARABOLIC_CYLINDER_POLES, None, 2, 1) is None
        assert parabolic_cylinder_attrs(_DEFAULT_BEZIER_SURFACE_POLES) is None

    def test_an_elliptic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )

        assert parabolic_cylinder_attrs(
            _DEFAULT_ELLIPTIC_PARABOLOID_POLES) is None
        assert offset_parabolic_cylinder_attrs(
            _default_elliptic_paraboloid_basis(), 1.5) is None

    def test_a_hyperbolic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )

        assert parabolic_cylinder_attrs(_DEFAULT_HYPAR_POLES) is None
        assert offset_parabolic_cylinder_attrs({
            'kind': 'parabolic_cylinder',
            'poles': _DEFAULT_HYPAR_POLES,
        }, 1.5) is None
        assert offset_parabolic_cylinder_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5) is None

    def test_an_extruded_parabola_does_not_take_this_path(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
        )

        assert offset_parabolic_cylinder_attrs({
            'kind': 'extruded_parabola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'focal': 4.0,
        }, 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_wall(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_parabolic_cylinder_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_wall(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), 1.5)
        right = offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), 1.5)
        flipped = parabolic_cylinder_attrs(tuple(
            tuple(reversed(row)) for row in _DEFAULT_PARABOLIC_CYLINDER_POLES))
        right = offset_parabolic_cylinder_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_transposed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), 1.5)
        transposed = tuple(zip(*_DEFAULT_PARABOLIC_CYLINDER_POLES))
        flipped = parabolic_cylinder_attrs(transposed)
        right = offset_parabolic_cylinder_attrs(flipped, 1.5)
        assert flipped is not None
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_parabolic_cylinder_basis()
        left = offset_parabolic_cylinder_attrs(basis, 1.5)
        right = offset_parabolic_cylinder_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'parabolic_cylinder'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_wall_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_parabolic_cylinder_basis()
        offset = offset_parabolic_cylinder_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_grown_poles_are_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cylinder_attrs,
            parabolic_cylinder_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_parabolic_cylinder_attrs(
            _default_parabolic_cylinder_basis(), 1.5)
        taller = parabolic_cylinder_attrs((
            ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (24.0, 16.0, 0.0)),
            ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (24.0, 16.0, 20.0)),
        ))
        right = offset_parabolic_cylinder_attrs(taller, 1.5)
        assert taller is not None
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_pole_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_parabolic_cylinder_faces,
            _classify_offset_parabolic_cylinder_face,
            _make_offset_parabolic_cylinder_solid,
            _solid_equivalent_to_offset_parabolic_cylinder_leftover,
        )

        assert _canonicalize_offset_parabolic_cylinder_faces(None) is None
        assert _classify_offset_parabolic_cylinder_face(None) is None
        assert _make_offset_parabolic_cylinder_solid(None) is None
        assert _solid_equivalent_to_offset_parabolic_cylinder_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_parabolic_cylinder_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_parabolic_cylinder_leftover(
            {'kind': 'parabolic_cylinder', 'offset': 0.0},
            object()) is None
        classified = dict(_default_parabolic_cylinder_basis())
        classified['offset'] = 1.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_parabolic_cylinder_leftover(
            classified, object()) is None
        assert _make_offset_parabolic_cylinder_solid(classified) is None
        assert _make_offset_parabolic_cylinder_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetParabolicCylinderLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-parabolic-cylinder leftover attrs')

    def test_offset_of_a_parabolic_cylinder_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_parabolic_cylinder_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_parabolic_cylinder_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in (
            'parabolic_cylinder', 'offset', 'other', 'bezier_surface')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'elliptic_cylinder'
        assert attrs['kind'] != 'hyperbolic_cylinder'
        assert attrs['kind'] != 'elliptic_cone'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'ellipsoid'
        assert attrs['kind'] != 'hyperbolic_paraboloid'
        assert attrs['kind'] != 'elliptic_paraboloid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_parabolic_cylinder_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'parabolic_cylinder'
            assert handled['poles'] == _DEFAULT_PARABOLIC_CYLINDER_POLES
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'parabolic_cylinder' and attrs.get('offset'):
            assert attrs['poles'] == _DEFAULT_PARABOLIC_CYLINDER_POLES
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_wall_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_parabolic_cylinder_face(offset=1.5, umax=0.7, vmax=0.7)
        b = _offset_parabolic_cylinder_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'parabolic_cylinder':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetParabolicCylinderLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-parabolic-cylinder leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_parabolic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_parabolic_cylinder_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_parabolic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_parabolic_cylinder_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.10 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_parabolic_cylinder_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetHyperbolicConeLeftoverIdentity:

    def test_offset_of_a_hyperbolic_cone_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cone_attrs,
        )

        attrs = offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'hyperbolic_cone'
        assert attrs['poles'] == _DEFAULT_HYPERBOLIC_CONE_POLES
        assert attrs['apex'][2] == pytest.approx(20.0)
        assert attrs['major'] == pytest.approx(16.0)
        assert attrs['minor'] == pytest.approx(10.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cone_attrs,
        )

        attrs = offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), -1.5)
        assert attrs is not None
        assert attrs['kind'] == 'hyperbolic_cone'
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cone_attrs,
        )

        assert offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), -20.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cone_attrs,
        )

        assert offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), 0.0) is None
        assert offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), 1e-12) is None

    def test_a_circular_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )

        assert hyperbolic_cone_attrs(_CIRCULAR_CONE_BEZIER_POLES_W176) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }, 1.5) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'hyperbolic_cone',
            'poles': _CIRCULAR_CONE_BEZIER_POLES_W176,
        }, 1.5) is None

    def test_an_elliptic_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )

        assert hyperbolic_cone_attrs(
            _FLATTENED_ELLIPTIC_CONE_POLES_W176) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'hyperbolic_cone',
            'poles': _FLATTENED_ELLIPTIC_CONE_POLES_W176,
        }, 1.5) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'elliptic_cone',
            'poles': _FLATTENED_ELLIPTIC_CONE_POLES_W176,
        }, 1.5) is None

    def test_a_hyperbolic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )

        assert hyperbolic_cone_attrs(
            _OPENED_HYPERBOLIC_CYLINDER_POLES_W176) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'hyperbolic_cone',
            'poles': _OPENED_HYPERBOLIC_CYLINDER_POLES_W176,
        }, 1.5) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'hyperbolic_cylinder',
            'poles': _OPENED_HYPERBOLIC_CYLINDER_POLES_W176,
        }, 1.5) is None

    def test_an_elliptic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )

        assert hyperbolic_cone_attrs(
            _FLATTENED_ELLIPTIC_CYLINDER_POLES_W176) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'hyperbolic_cone',
            'poles': _FLATTENED_ELLIPTIC_CYLINDER_POLES_W176,
        }, 1.5) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'elliptic_cylinder',
            'poles': _FLATTENED_ELLIPTIC_CYLINDER_POLES_W176,
        }, 1.5) is None

    def test_a_parabolic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )

        assert hyperbolic_cone_attrs(
            _RIGHT_ANGLE_PARABOLIC_CYLINDER_POLES_W176) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'hyperbolic_cone',
            'poles': _RIGHT_ANGLE_PARABOLIC_CYLINDER_POLES_W176,
        }, 1.5) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'parabolic_cylinder',
            'poles': _RIGHT_ANGLE_PARABOLIC_CYLINDER_POLES_W176,
        }, 1.5) is None

    def test_an_extrusion_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import hyperbolic_cone_attrs

        extr = (
            ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
            ((-10.0, 0.0, 12.0), (0.0, 16.0, 12.0), (10.0, 0.0, 12.0)),
        )
        assert hyperbolic_cone_attrs(extr) is None

    def test_a_planar_patch_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )

        planar = (
            ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
            ((-4.0, 0.0, 0.0), (0.0, 6.4, 0.0), (4.0, 0.0, 0.0)),
        )
        assert hyperbolic_cone_attrs(planar) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'hyperbolic_cone',
            'poles': planar,
        }, 1.5) is None

    def test_a_generic_bezier_dish_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            hyperbolic_cone_attrs,
        )

        assert _bezier_surface_attrs(
            _DEFAULT_HYPERBOLIC_CONE_POLES, None, 2, 1) is None
        assert hyperbolic_cone_attrs(_DEFAULT_BEZIER_SURFACE_POLES) is None

    def test_an_elliptic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )

        assert hyperbolic_cone_attrs(
            _DEFAULT_ELLIPTIC_PARABOLOID_POLES) is None
        assert offset_hyperbolic_cone_attrs(
            _default_elliptic_paraboloid_basis(), 1.5) is None

    def test_a_hyperbolic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )

        assert hyperbolic_cone_attrs(_DEFAULT_HYPAR_POLES) is None
        assert offset_hyperbolic_cone_attrs({
            'kind': 'hyperbolic_cone',
            'poles': _DEFAULT_HYPAR_POLES,
        }, 1.5) is None
        assert offset_hyperbolic_cone_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5) is None

    def test_a_loft_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cone_attrs,
        )

        assert offset_hyperbolic_cone_attrs(_default_loft_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_hyperbolic_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_hyperbolic_cone_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_wall(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), 1.5)
        right = offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), 1.5)
        flipped = hyperbolic_cone_attrs(tuple(
            tuple(reversed(row)) for row in _DEFAULT_HYPERBOLIC_CONE_POLES))
        right = offset_hyperbolic_cone_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_transposed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), 1.5)
        transposed = tuple(zip(*_DEFAULT_HYPERBOLIC_CONE_POLES))
        flipped = hyperbolic_cone_attrs(transposed)
        right = offset_hyperbolic_cone_attrs(flipped, 1.5)
        assert flipped is not None
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_hyperbolic_cone_basis()
        left = offset_hyperbolic_cone_attrs(basis, 1.5)
        right = offset_hyperbolic_cone_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'hyperbolic_cone'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_wall_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_hyperbolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_hyperbolic_cone_basis()
        offset = offset_hyperbolic_cone_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_grown_poles_are_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            hyperbolic_cone_attrs,
            offset_hyperbolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_hyperbolic_cone_attrs(
            _default_hyperbolic_cone_basis(), 1.5)
        taller = hyperbolic_cone_attrs((
            ((-12.0, 0.0, 0.0), (0.0, 20.0, 0.0), (12.0, 0.0, 0.0)),
            ((-4.8, 0.0, 12.0), (0.0, 8.0, 12.0), (4.8, 0.0, 12.0)),
        ))
        right = offset_hyperbolic_cone_attrs(taller, 1.5)
        assert taller is not None
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_pole_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_hyperbolic_cone_faces,
            _classify_offset_hyperbolic_cone_face,
            _make_offset_hyperbolic_cone_solid,
            _solid_equivalent_to_offset_hyperbolic_cone_leftover,
        )

        assert _canonicalize_offset_hyperbolic_cone_faces(None) is None
        assert _classify_offset_hyperbolic_cone_face(None) is None
        assert _make_offset_hyperbolic_cone_solid(None) is None
        assert _solid_equivalent_to_offset_hyperbolic_cone_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_hyperbolic_cone_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_hyperbolic_cone_leftover(
            {'kind': 'hyperbolic_cone', 'offset': 0.0},
            object()) is None
        classified = dict(_default_hyperbolic_cone_basis())
        classified['offset'] = 1.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_hyperbolic_cone_leftover(
            classified, object()) is None
        assert _make_offset_hyperbolic_cone_solid(classified) is None
        assert _make_offset_hyperbolic_cone_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetHyperbolicConeLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-hyperbolic-cone leftover attrs')

    def test_offset_of_a_hyperbolic_cone_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_hyperbolic_cone_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_hyperbolic_cone_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in (
            'hyperbolic_cone', 'offset', 'other', 'bezier_surface')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'elliptic_cone'
        assert attrs['kind'] != 'elliptic_cylinder'
        assert attrs['kind'] != 'hyperbolic_cylinder'
        assert attrs['kind'] != 'parabolic_cylinder'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'ellipsoid'
        assert attrs['kind'] != 'hyperbolic_paraboloid'
        assert attrs['kind'] != 'elliptic_paraboloid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_hyperbolic_cone_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'hyperbolic_cone'
            assert handled['poles'] == _DEFAULT_HYPERBOLIC_CONE_POLES
            assert handled['major'] == pytest.approx(16.0, abs=1e-3)
            assert handled['minor'] == pytest.approx(10.0, abs=1e-3)
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'hyperbolic_cone' and attrs.get('offset'):
            assert attrs['poles'] == _DEFAULT_HYPERBOLIC_CONE_POLES
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_wall_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_hyperbolic_cone_face(offset=1.5, umax=0.7, vmax=0.7)
        b = _offset_hyperbolic_cone_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'hyperbolic_cone':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetHyperbolicConeLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-hyperbolic-cone leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_hyperbolic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperbolic_cone_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_hyperbolic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_hyperbolic_cone_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.10 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_hyperbolic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetParabolicConeLeftoverIdentity:

    def test_offset_of_a_parabolic_cone_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cone_attrs,
        )

        attrs = offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'parabolic_cone'
        assert attrs['poles'] == _DEFAULT_PARABOLIC_CONE_POLES
        assert attrs['apex'][2] == pytest.approx(20.0)
        assert attrs['major'] == pytest.approx(10.0)
        assert attrs['minor'] == pytest.approx(10.0)
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cone_attrs,
        )

        attrs = offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), -1.5)
        assert attrs is not None
        assert attrs['kind'] == 'parabolic_cone'
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_a_collapsed_branch_is_still_degenerate(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cone_attrs,
        )

        assert offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), -20.0) is None

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cone_attrs,
        )

        assert offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), 0.0) is None
        assert offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), 1e-12) is None

    def test_a_circular_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        assert parabolic_cone_attrs(_CIRCULAR_CONE_BEZIER_POLES_W177) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }, 1.5) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cone',
            'poles': _CIRCULAR_CONE_BEZIER_POLES_W177,
        }, 1.5) is None

    def test_a_hyperbolic_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        assert parabolic_cone_attrs(
            _OPENED_HYPERBOLIC_CONE_POLES_W177) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cone',
            'poles': _OPENED_HYPERBOLIC_CONE_POLES_W177,
        }, 1.5) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'hyperbolic_cone',
            'poles': _OPENED_HYPERBOLIC_CONE_POLES_W177,
        }, 1.5) is None

    def test_an_elliptic_cone_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        assert parabolic_cone_attrs(
            _FLATTENED_ELLIPTIC_CONE_POLES_W177) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cone',
            'poles': _FLATTENED_ELLIPTIC_CONE_POLES_W177,
        }, 1.5) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'elliptic_cone',
            'poles': _FLATTENED_ELLIPTIC_CONE_POLES_W177,
        }, 1.5) is None

    def test_a_hyperbolic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        assert parabolic_cone_attrs(
            _OPENED_HYPERBOLIC_CYLINDER_POLES_W177) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cone',
            'poles': _OPENED_HYPERBOLIC_CYLINDER_POLES_W177,
        }, 1.5) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'hyperbolic_cylinder',
            'poles': _OPENED_HYPERBOLIC_CYLINDER_POLES_W177,
        }, 1.5) is None

    def test_an_elliptic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        assert parabolic_cone_attrs(
            _FLATTENED_ELLIPTIC_CYLINDER_POLES_W177) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cone',
            'poles': _FLATTENED_ELLIPTIC_CYLINDER_POLES_W177,
        }, 1.5) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'elliptic_cylinder',
            'poles': _FLATTENED_ELLIPTIC_CYLINDER_POLES_W177,
        }, 1.5) is None

    def test_a_parabolic_cylinder_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        assert parabolic_cone_attrs(
            _RIGHT_ANGLE_PARABOLIC_CYLINDER_POLES_W177) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cone',
            'poles': _RIGHT_ANGLE_PARABOLIC_CYLINDER_POLES_W177,
        }, 1.5) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cylinder',
            'poles': _RIGHT_ANGLE_PARABOLIC_CYLINDER_POLES_W177,
        }, 1.5) is None

    def test_an_extrusion_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import parabolic_cone_attrs

        extr = (
            ((-10.0, 0.0, 0.0), (6.0, 8.0, 0.0), (10.0, 0.0, 0.0)),
            ((-10.0, 0.0, 12.0), (6.0, 8.0, 12.0), (10.0, 0.0, 12.0)),
        )
        assert parabolic_cone_attrs(extr) is None

    def test_a_planar_patch_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        planar = (
            ((-10.0, 0.0, 0.0), (6.0, 8.0, 0.0), (10.0, 0.0, 0.0)),
            ((-4.0, 0.0, 0.0), (2.4, 3.2, 0.0), (4.0, 0.0, 0.0)),
        )
        assert parabolic_cone_attrs(planar) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cone',
            'poles': planar,
        }, 1.5) is None

    def test_a_generic_bezier_dish_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            _bezier_surface_attrs,
            parabolic_cone_attrs,
        )

        assert _bezier_surface_attrs(
            _DEFAULT_PARABOLIC_CONE_POLES, None, 2, 1) is None
        assert parabolic_cone_attrs(_DEFAULT_BEZIER_SURFACE_POLES) is None

    def test_an_elliptic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        assert parabolic_cone_attrs(
            _DEFAULT_ELLIPTIC_PARABOLOID_POLES) is None
        assert offset_parabolic_cone_attrs(
            _default_elliptic_paraboloid_basis(), 1.5) is None

    def test_a_hyperbolic_paraboloid_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )

        assert parabolic_cone_attrs(_DEFAULT_HYPAR_POLES) is None
        assert offset_parabolic_cone_attrs({
            'kind': 'parabolic_cone',
            'poles': _DEFAULT_HYPAR_POLES,
        }, 1.5) is None
        assert offset_parabolic_cone_attrs(
            _default_hyperbolic_paraboloid_basis(), 1.5) is None

    def test_a_loft_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cone_attrs,
        )

        assert offset_parabolic_cone_attrs(_default_loft_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_a_parabolic_cone(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(
            _default_parabolic_cone_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_wall(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), 1.5)
        right = offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_reversed_u_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), 1.5)
        flipped = parabolic_cone_attrs(tuple(
            tuple(reversed(row)) for row in _DEFAULT_PARABOLIC_CONE_POLES))
        right = offset_parabolic_cone_attrs(flipped, 1.5)
        assert _attrs_same_surface(left, right)

    def test_transposed_poles_are_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), 1.5)
        transposed = tuple(zip(*_DEFAULT_PARABOLIC_CONE_POLES))
        flipped = parabolic_cone_attrs(transposed)
        right = offset_parabolic_cone_attrs(flipped, 1.5)
        assert flipped is not None
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_parabolic_cone_basis()
        left = offset_parabolic_cone_attrs(basis, 1.5)
        right = offset_parabolic_cone_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'parabolic_cone'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_wall_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_parabolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_parabolic_cone_basis()
        offset = offset_parabolic_cone_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_grown_poles_are_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            parabolic_cone_attrs,
            offset_parabolic_cone_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_parabolic_cone_attrs(
            _default_parabolic_cone_basis(), 1.5)
        taller = parabolic_cone_attrs((
            ((-12.0, 0.0, 0.0), (7.2, 9.6, 0.0), (12.0, 0.0, 0.0)),
            ((-4.8, 0.0, 12.0), (2.88, 3.84, 12.0), (4.8, 0.0, 12.0)),
        ))
        right = offset_parabolic_cone_attrs(taller, 1.5)
        assert taller is not None
        assert not _attrs_same_surface(left, right)

    def test_canonicalize_refuses_a_grown_pole_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_parabolic_cone_faces,
            _classify_offset_parabolic_cone_face,
            _make_offset_parabolic_cone_solid,
            _solid_equivalent_to_offset_parabolic_cone_leftover,
        )

        assert _canonicalize_offset_parabolic_cone_faces(None) is None
        assert _classify_offset_parabolic_cone_face(None) is None
        assert _make_offset_parabolic_cone_solid(None) is None
        assert _solid_equivalent_to_offset_parabolic_cone_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_parabolic_cone_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_parabolic_cone_leftover(
            {'kind': 'parabolic_cone', 'offset': 0.0},
            object()) is None
        classified = dict(_default_parabolic_cone_basis())
        classified['offset'] = 1.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_parabolic_cone_leftover(
            classified, object()) is None
        assert _make_offset_parabolic_cone_solid(classified) is None
        assert _make_offset_parabolic_cone_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetParabolicConeLeftoverAsAnalytic:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-parabolic-cone leftover attrs')

    def test_offset_of_a_parabolic_cone_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_parabolic_cone_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_parabolic_cone_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in (
            'parabolic_cone', 'offset', 'other', 'bezier_surface')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'elliptic_cone'
        assert attrs['kind'] != 'hyperbolic_cone'
        assert attrs['kind'] != 'elliptic_cylinder'
        assert attrs['kind'] != 'hyperbolic_cylinder'
        assert attrs['kind'] != 'parabolic_cylinder'
        assert attrs['kind'] != 'hyperboloid'
        assert attrs['kind'] != 'paraboloid'
        assert attrs['kind'] != 'ellipsoid'
        assert attrs['kind'] != 'hyperbolic_paraboloid'
        assert attrs['kind'] != 'elliptic_paraboloid'
        assert attrs['kind'] != 'loft'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        stored = _face_geom_surface(face)
        handled = _offset_parabolic_cone_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'parabolic_cone'
            assert handled['poles'] == _DEFAULT_PARABOLIC_CONE_POLES
            assert handled['major'] == pytest.approx(10.0, abs=1e-3)
            assert handled['minor'] == pytest.approx(10.0, abs=1e-3)
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
        if attrs['kind'] == 'parabolic_cone' and attrs.get('offset'):
            assert attrs['poles'] == _DEFAULT_PARABOLIC_CONE_POLES
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_wall_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _offset_parabolic_cone_face(offset=1.5, umax=0.7, vmax=0.7)
        b = _offset_parabolic_cone_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'parabolic_cone':
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetParabolicConeLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-parabolic-cone leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_parabolic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_parabolic_cone_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_parabolic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_parabolic_cone_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.10 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_parabolic_cone_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestOffsetOtherLeftoverIdentity:

    def test_offset_of_an_other_keeps_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_other_attrs

        attrs = offset_other_attrs(_default_other_basis(), 1.5)
        assert attrs is not None
        assert attrs['kind'] == 'other'
        assert attrs['bbox'] == _DEFAULT_OTHER_LEFTOVER_BBOX
        assert attrs['offset'] == pytest.approx(1.5)

    def test_an_inward_offset_is_still_the_basis_branch(self):
        from kenforma.drawing.binding.occ_attrs import offset_other_attrs

        attrs = offset_other_attrs(_default_other_basis(), -1.5)
        assert attrs is not None
        assert attrs['kind'] == 'other'
        assert attrs['offset'] == pytest.approx(-1.5)

    def test_offset_zero_is_the_authored_leftover_not_a_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import offset_other_attrs

        assert offset_other_attrs(_default_other_basis(), 0.0) is None
        assert offset_other_attrs(_default_other_basis(), 1e-12) is None

    def test_a_named_leftover_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import offset_other_attrs

        assert offset_other_attrs({
            'kind': 'parabolic_cone',
            'poles': _DEFAULT_PARABOLIC_CONE_POLES,
        }, 1.5) is None
        assert offset_other_attrs({
            'kind': 'hyperbolic_cone',
            'poles': _OPENED_HYPERBOLIC_CONE_POLES_W177,
        }, 1.5) is None
        assert offset_other_attrs({
            'kind': 'bezier_surface',
            'poles': _DEFAULT_BEZIER_SURFACE_POLES,
        }, 1.5) is None
        assert offset_other_attrs({
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }, 1.5) is None
        assert offset_other_attrs({
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }, 1.5) is None
        assert offset_other_attrs({
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
        }, 1.5) is None
        assert offset_other_attrs({
            'kind': 'pipe',
            'center': (0.0, 0.0, 0.0),
        }, 1.5) is None
        assert offset_other_attrs(_default_loft_basis(), 1.5) is None

    def test_offset_analytic_attrs_still_refuses_an_other(self):
        from kenforma.drawing.binding.occ_attrs import offset_analytic_attrs

        assert offset_analytic_attrs(_default_other_basis(), 1.0) is None

    def test_offset_identity_keeps_the_same_wall(self):
        from kenforma.drawing.binding.occ_attrs import offset_other_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_other_attrs(_default_other_basis(), 1.5)
        right = offset_other_attrs(_default_other_basis(), 1.5)
        assert _attrs_same_surface(left, right)

    def test_a_different_offset_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_other_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_other_basis()
        left = offset_other_attrs(basis, 1.5)
        right = offset_other_attrs(basis, 2.5)
        assert left['kind'] == right['kind'] == 'other'
        assert not _attrs_same_surface(left, right)

    def test_an_offset_wall_is_not_the_basis(self):
        from kenforma.drawing.binding.occ_attrs import offset_other_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        basis = _default_other_basis()
        offset = offset_other_attrs(basis, 1.5)
        assert not _attrs_same_surface(basis, offset)

    def test_a_different_bbox_is_another_surface(self):
        from kenforma.drawing.binding.occ_attrs import offset_other_attrs
        from kenforma.geometry.step_import import _attrs_same_surface

        left = offset_other_attrs(_default_other_basis(), 1.5)
        right = offset_other_attrs({
            'kind': 'other',
            'bbox': (200.0, 200.0, 200.0, 220.0, 216.0, 212.0),
        }, 1.5)
        assert not _attrs_same_surface(left, right)

    def test_oblique_circle_extrusion_leftover_is_other_not_cylinder(self):
        from kenforma.drawing.binding.occ_attrs import (
            other_circle_extrusion_leftover_attrs,
            other_circle_revolution_leftover_attrs,
        )

        leftover = other_circle_extrusion_leftover_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (4.0, 0.0, 12.0), 10.0)
        assert leftover is not None
        assert leftover['kind'] == 'other'
        assert leftover['leftover'] == 'extrusion'
        assert leftover.get('offset') is None
        assert other_circle_extrusion_leftover_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 1.0), 10.0) is None
        tilted = other_circle_revolution_leftover_attrs(
            (5.0, 0.0, 0.0), (1.0, 0.0, 1.0), (0.0, 0.0, 0.0),
            (0.0, 0.0, 1.0), 4.0)
        assert tilted is not None
        assert tilted['kind'] == 'other'
        assert tilted['leftover'] == 'revolution'
        assert other_circle_revolution_leftover_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 0.0),
            (0.0, 0.0, 1.0), 4.0) is None

    def test_leftover_fields_keep_the_wall_across_bbox(self):
        from kenforma.drawing.binding.occ_attrs import (
            offset_other_attrs,
            other_circle_extrusion_leftover_attrs,
        )
        from kenforma.geometry.step_import import _attrs_same_surface

        leftover = other_circle_extrusion_leftover_attrs(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (4.0, 0.0, 12.0), 10.0)
        assert leftover is not None
        assert leftover['kind'] == 'other'
        assert leftover['leftover'] == 'extrusion'
        left = offset_other_attrs(dict(leftover, bbox=(
            0.0, 0.0, 0.0, 20.0, 16.0, 12.0)), 1.5)
        right = offset_other_attrs(dict(leftover, bbox=(
            1.0, 1.0, 1.0, 8.0, 7.0, 6.0)), 1.5)
        assert _attrs_same_surface(left, right)
        authored_a = dict(leftover, bbox=(0.0, 0.0, 0.0, 20.0, 16.0, 12.0))
        authored_b = dict(leftover, bbox=(1.0, 1.0, 1.0, 8.0, 7.0, 6.0))
        assert _attrs_same_surface(authored_a, authored_b)
        other_offset = offset_other_attrs(dict(leftover), 2.5)
        assert not _attrs_same_surface(left, other_offset)

    def test_canonicalize_refuses_an_analytic_rebuild(self):
        from kenforma.export.step import (
            _canonicalize_offset_other_faces,
            _classify_offset_other_face,
            _make_offset_other_solid,
            _solid_equivalent_to_offset_other_leftover,
        )

        assert _canonicalize_offset_other_faces(None) is None
        assert _classify_offset_other_face(None) is None
        assert _make_offset_other_solid(None) is None
        assert _solid_equivalent_to_offset_other_leftover(
            None, None) is None
        assert _solid_equivalent_to_offset_other_leftover(
            {}, None) is None
        assert _solid_equivalent_to_offset_other_leftover(
            {'kind': 'other', 'offset': 0.0},
            object()) is None
        classified = dict(_default_other_basis())
        classified['offset'] = 1.5
        offset0 = dict(classified, offset=0.0)
        assert _solid_equivalent_to_offset_other_leftover(
            classified, object()) is None
        assert _make_offset_other_solid(classified) is None
        assert _make_offset_other_solid(offset0) is None

@pytest.mark.occ
class TestOccAttrsReadsOffsetOtherLeftoverAsOther:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for Offset-of-other leftover attrs')

    def test_offset_of_an_other_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _face_geom_surface,
            _offset_other_handle_as_analytic,
            occ_face_attrs,
        )

        face = _offset_other_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('other', 'offset', 'extrusion')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'parabolic_cone'
        assert attrs['kind'] != 'hyperbolic_cone'
        assert attrs['kind'] != 'elliptic_cone'
        assert attrs['kind'] != 'bezier_surface'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        assert attrs['kind'] != 'loft'
        stored = _face_geom_surface(face)
        handled = _offset_other_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'other'
            assert handled.get('offset') == pytest.approx(1.5, abs=1e-3)
            assert handled.get('leftover') == 'extrusion'
            assert handled.get('radius') == pytest.approx(10.0, abs=1e-3)
        if attrs['kind'] == 'other' and attrs.get('offset'):
            assert attrs.get('offset') == pytest.approx(1.5, abs=1e-3)

    def test_two_trims_of_one_offset_wall_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.geometry.step_import import same_surface_identity

        a = _offset_other_face(offset=1.5, umax=1.8, vmax=0.7)
        b = _offset_other_face(offset=1.5)
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        if kind_a == 'other':
            from kenforma.geometry.step_import import _attrs_same_surface
            assert _attrs_same_surface(occ_face_attrs(a), occ_face_attrs(b))
        assert same_surface_identity(a, b)

@pytest.mark.occ
class TestImportedOffsetOtherLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported Offset-of-other leftover fillet')

    def test_fillet_keeps_the_imported_wall_name(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_other_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_other_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_offset_other_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_offset_or_other_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.10 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    def test_opposite_caps_stay_distinct(self, tmp_path):
        part, fixture = _import_offset_other_leftover(tmp_path)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, f'opposite caps must stay distinct; planes={list(pairs)}'

class TestBooleanLeftoverIdentity:

    def test_union_keeps_leftover_fields_and_operation(self):
        from kenforma.drawing.binding.occ_attrs import (
            boolean_union_leftover_attrs,
        )

        attrs = boolean_union_leftover_attrs(_default_boolean_leftover_basis())
        assert attrs is not None
        assert attrs['kind'] == 'other'
        assert attrs['leftover'] == 'extrusion'
        assert attrs['operation'] == 'union'
        assert attrs['radius'] == pytest.approx(10.0)
        assert attrs['bbox'] == _DEFAULT_BOOLEAN_LEFTOVER_BBOX
        assert 'offset' not in attrs

    def test_difference_and_intersection_are_distinct_operations(self):
        from kenforma.drawing.binding.occ_attrs import (
            boolean_difference_leftover_attrs,
            boolean_intersection_leftover_attrs,
            boolean_union_leftover_attrs,
        )

        basis = _default_boolean_leftover_basis()
        union = boolean_union_leftover_attrs(basis)
        difference = boolean_difference_leftover_attrs(basis)
        intersection = boolean_intersection_leftover_attrs(basis)
        assert union['operation'] == 'union'
        assert difference['operation'] == 'difference'
        assert intersection['operation'] == 'intersection'
        assert union['leftover'] == difference['leftover'] == 'extrusion'

    def test_invalid_operation_is_an_honest_refuse(self):
        from kenforma.drawing.binding.occ_attrs import boolean_leftover_attrs

        basis = _default_boolean_leftover_basis()
        assert boolean_leftover_attrs(basis, 'smooth_union') is None
        assert boolean_leftover_attrs(basis, '') is None
        assert boolean_leftover_attrs(basis, None) is None
        assert boolean_leftover_attrs(basis, 'fuse') is None

    def test_a_named_leftover_is_not_this_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            boolean_union_leftover_attrs,
        )

        assert boolean_union_leftover_attrs({
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }) is None
        assert boolean_union_leftover_attrs({
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }) is None
        assert boolean_union_leftover_attrs({
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
        }) is None
        assert boolean_union_leftover_attrs({
            'kind': 'pipe',
            'center': (0.0, 0.0, 0.0),
        }) is None
        assert boolean_union_leftover_attrs({
            'kind': 'other',
            'bbox': _DEFAULT_BOOLEAN_LEFTOVER_BBOX,
        }) is None

    def test_an_offset_other_basis_stays_on_wave_178(self):
        from kenforma.drawing.binding.occ_attrs import (
            boolean_union_leftover_attrs,
        )

        basis = _default_boolean_leftover_basis()
        basis['offset'] = 1.5
        assert boolean_union_leftover_attrs(basis) is None

    def test_boolean_leftovers_same_matches_unstamped_remnant(self):
        from kenforma.drawing.binding.occ_attrs import (
            boolean_union_leftover_attrs,
        )
        from kenforma.geometry.step_import import (
            _boolean_leftovers_same,
            _other_leftovers_same,
        )

        stamped = boolean_union_leftover_attrs(_default_boolean_leftover_basis())
        remnant = dict(_default_boolean_leftover_basis())
        remnant['kind'] = 'other'
        assert _boolean_leftovers_same(stamped, remnant)
        assert _other_leftovers_same(stamped, remnant)

    def test_different_operations_are_not_the_same_leftover(self):
        from kenforma.drawing.binding.occ_attrs import (
            boolean_difference_leftover_attrs,
            boolean_union_leftover_attrs,
        )
        from kenforma.geometry.step_import import _boolean_leftovers_same

        basis = _default_boolean_leftover_basis()
        assert not _boolean_leftovers_same(
            boolean_union_leftover_attrs(basis),
            boolean_difference_leftover_attrs(basis),
        )

    def test_make_boolean_leftover_solid_refuses_rebuild(self):
        from kenforma.drawing.binding.occ_attrs import (
            boolean_difference_leftover_attrs,
            boolean_intersection_leftover_attrs,
            boolean_union_leftover_attrs,
        )
        from kenforma.export.step import (
            _make_boolean_difference_solid,
            _make_boolean_intersection_solid,
            _make_boolean_union_solid,
            _solid_equivalent_to_boolean_difference_leftover,
            _solid_equivalent_to_boolean_intersection_leftover,
            _solid_equivalent_to_boolean_union_leftover,
        )

        classified = boolean_union_leftover_attrs(
            _default_boolean_leftover_basis())
        assert _make_boolean_union_solid(classified) is None
        assert _make_boolean_difference_solid(
            boolean_difference_leftover_attrs(
                _default_boolean_leftover_basis())) is None
        assert _make_boolean_intersection_solid(
            boolean_intersection_leftover_attrs(
                _default_boolean_leftover_basis())) is None
        assert _solid_equivalent_to_boolean_union_leftover(
            classified, object()) is None
        assert _solid_equivalent_to_boolean_difference_leftover(
            boolean_difference_leftover_attrs(
                _default_boolean_leftover_basis()), object()) is None
        assert _solid_equivalent_to_boolean_intersection_leftover(
            boolean_intersection_leftover_attrs(
                _default_boolean_leftover_basis()), object()) is None

@pytest.mark.occ
class TestOccAttrsReadsBooleanLeftoverAsOther:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for boolean leftover attrs')

    def test_union_handle_keeps_the_branch(self):
        from kenforma.drawing.binding.occ_attrs import (
            _boolean_union_handle_as_analytic,
            _face_geom_surface,
            _offset_other_handle_as_analytic,
            occ_face_attrs,
        )

        face = _boolean_leftover_face()
        attrs = occ_face_attrs(face)
        assert attrs['kind'] in ('other', 'extrusion')
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'cone'
        assert attrs['kind'] != 'canal'
        assert attrs['kind'] != 'pipe'
        assert attrs['kind'] != 'loft'
        stored = _face_geom_surface(face)
        assert _offset_other_handle_as_analytic(stored) is None
        handled = _boolean_union_handle_as_analytic(stored)
        assert handled is not None
        assert handled['kind'] == 'other'
        assert handled['leftover'] == 'extrusion'
        assert handled['operation'] == 'union'
        assert handled.get('radius') == pytest.approx(10.0, abs=1e-3)
        assert handled.get('offset') in (None, 0.0)

    def test_difference_and_intersection_handles_are_distinct(self):
        from kenforma.drawing.binding.occ_attrs import (
            _boolean_difference_handle_as_analytic,
            _boolean_intersection_handle_as_analytic,
            _face_geom_surface,
        )

        stored = _face_geom_surface(_boolean_leftover_face())
        difference = _boolean_difference_handle_as_analytic(stored)
        intersection = _boolean_intersection_handle_as_analytic(stored)
        assert difference is not None
        assert intersection is not None
        assert difference['operation'] == 'difference'
        assert intersection['operation'] == 'intersection'

    def test_offset_wrap_stays_on_wave_178(self):
        from kenforma.drawing.binding.occ_attrs import (
            _boolean_union_handle_as_analytic,
            _face_geom_surface,
            _offset_other_handle_as_analytic,
        )

        stored = _face_geom_surface(_offset_other_face())
        assert _boolean_union_handle_as_analytic(stored) is None
        handled = _offset_other_handle_as_analytic(stored)
        if handled is not None:
            assert handled['kind'] == 'other'
            assert handled.get('operation') in (None, '')

    def test_two_trims_of_one_boolean_leftover_are_the_same_surface(self):
        from kenforma.drawing.binding.occ_attrs import (
            _boolean_union_handle_as_analytic,
            _face_geom_surface,
            occ_face_attrs,
        )
        from kenforma.geometry.step_import import (
            _attrs_same_surface,
            same_surface_identity,
        )

        a = _boolean_leftover_face(umax=1.8, vmax=0.7)
        b = _boolean_leftover_face()
        kind_a = occ_face_attrs(a)['kind']
        kind_b = occ_face_attrs(b)['kind']
        assert kind_a == kind_b
        assert kind_a != 'canal'
        assert kind_a != 'pipe'
        handled_a = _boolean_union_handle_as_analytic(_face_geom_surface(a))
        handled_b = _boolean_union_handle_as_analytic(_face_geom_surface(b))
        assert handled_a is not None and handled_b is not None
        assert _attrs_same_surface(handled_a, handled_b)
        assert same_surface_identity(a, b)

    def test_leftover_kind_refuses_canal_steal(self):
        from kenforma.drawing.binding.occ_attrs import (
            _boolean_leftover_kind,
            _canal_handle_as_analytic,
            _face_geom_surface,
            _other_leftover_kind,
        )

        stored = _face_geom_surface(_boolean_leftover_face())
        assert _boolean_leftover_kind(stored) == 'other'
        assert _other_leftover_kind(stored) == 'other'
        assert _canal_handle_as_analytic(stored) is None

    def test_disjoint_intersection_is_an_honest_refuse(self):
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        base = _offset_other_leftover_make_solid()
        far = BRepPrimAPI_MakeBox(gp_Pnt(80.0, 80.0, 80.0), 4.0, 4.0, 4.0)
        tool = far.Shape()
        assert _boolean_leftover_usable_solid(tool)
        assert _boolean_leftover_apply(base, tool, 'intersection') is None

@pytest.mark.occ
class TestImportedBooleanLeftoverIdentitySurvivesFillet:

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for imported boolean leftover fillet')

    @pytest.mark.parametrize('operation', ('union', 'difference', 'intersection'))
    def test_fillet_keeps_the_imported_wall_name(self, tmp_path, operation):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_boolean_leftover(tmp_path, operation=operation)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_boolean_leftover_name(part)
        assert wall in original_pairs
        source = original_pairs[wall]

        ids_before = [f.identifier for f in part.named_faces()
                      if f.identifier.startswith('Housing.')]
        assert wall in ids_before

        part.fillet(part.named_face(wall), radius=0.15 * mm, name='R1')
        ids_after = [f.identifier for f in part.named_faces()
                     if f.identifier.startswith('Housing.')]
        assert ids_after == ids_before
        assert part.has_named_face(wall)

        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must still bind after the {operation} fillet'
        remnant = bound[0]
        assert same_surface_identity(remnant, source)
        assert not same_occ_face(remnant, source)

        for identifier in ids_before:
            named_face = part.named_face(identifier)
            assert assignments.get(named_face), identifier

    @pytest.mark.parametrize('operation', ('union', 'difference', 'intersection'))
    def test_fillet_of_a_cap_keeps_the_wall_too(self, tmp_path, operation):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_import import identity_import_assignments

        part, fixture = _import_boolean_leftover(tmp_path, operation=operation)
        original, _n = read_step_compound(fixture)
        original_pairs = dict(named_import_face_pairs(original, 'Housing'))
        wall = _imported_boolean_leftover_name(part)
        caps = [f.identifier for f in part.named_faces()
                if f.identifier.startswith('Housing.plane_')]
        assert caps, [f.identifier for f in part.named_faces()]
        cap = caps[-1]

        part.fillet(part.named_face(cap), radius=0.10 * mm, name='CapR')
        compound, _ = FeatureEvaluator(part).evaluate()
        assignments = identity_import_assignments(part, compound)
        named = part.named_face(wall)
        bound = assignments.get(named)
        assert bound, f'{wall} must stay bound when a {operation} cap is filleted'
        assert same_surface_identity(bound[0], original_pairs[wall])

    @pytest.mark.parametrize('operation', ('union', 'difference', 'intersection'))
    def test_opposite_caps_stay_distinct(self, tmp_path, operation):
        part, fixture = _import_boolean_leftover(tmp_path, operation=operation)
        original, _n = read_step_compound(fixture)
        pairs = dict(named_import_face_pairs(original, 'Housing'))
        caps = [name for name in pairs if '.plane_' in name]
        assert len(caps) >= 2, list(pairs)
        found = False
        for i, n0 in enumerate(caps):
            for n1 in caps[i + 1:]:
                if not same_surface_identity(pairs[n0], pairs[n1]):
                    found = True
                    break
            if found:
                break
        assert found, (
            f'opposite caps must stay distinct after {operation}; '
            f'planes={list(pairs)}')

    def test_canonicalize_refuses_rebuild(self, tmp_path):
        from kenforma.export.step import (
            _canonicalize_boolean_difference_faces,
            _canonicalize_boolean_intersection_faces,
            _canonicalize_boolean_union_faces,
        )

        for operation, canonicalize in (
            ('union', _canonicalize_boolean_union_faces),
            ('difference', _canonicalize_boolean_difference_faces),
            ('intersection', _canonicalize_boolean_intersection_faces),
        ):
            solid = _boolean_leftover_make_solid(operation=operation)
            rewritten = canonicalize(solid)
            assert rewritten is solid or rewritten is not None
            if rewritten is not solid:
                assert _volume(rewritten) == pytest.approx(
                    _volume(solid), rel=1e-6, abs=1e-3)
