"""
tests/test_example_tutorials_lifting_eye.py
==========================================
Examples-seat tutorial part #1: ``lifting_eye``.

The examples sweep already asserts the file builds. This sibling pins
the bolted pad eye (one rounded-rect plate, one lug extruded the
full thickness with a true sk.arc crown, a 5 mm closed 4-edge
RootFillet on the Flange.top footprint, four open M8 clearance
holes, a hoist bore) and the named faces the linear-static FEM
study binds to.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).parent.parent / 'examples'

# Plate top, metres. The flange is the only pad.
_PLATE_TOP_M = 0.006


def _run(name: str):
    result = KenformaRunner().run(str(EXAMPLES / name))
    assert result.errors == [], result.errors
    assert result.part is not None
    return result.part


def _polyline_pts(part, sketch_name):
    sketch = part.get_feature(sketch_name)
    polylines = sketch.params['sketch']._polylines
    assert len(polylines) == 1, list(polylines)
    return next(iter(polylines.values())).points_si


def _bolt_centres(part):
    centres = []
    for i in (1, 2, 3, 4):
        bore = part.get_feature(f'Bolt{i}')
        assert bore is not None and bore.kind == 'cut_extrude'
        assert bore.params.get('hole_kind') == 'simple'
        assert bore.params.get('hole_size') == 'M8'
        assert bore.params.get('hole_through') is True
        assert abs(bore.params.get('hole_diameter_si') - 0.009) < 1e-12
        assert part.get_feature(f'Bolt{i}_countersink') is None
        sk = part.get_feature(f'Bolt{i}_sk')
        pts = list(sk.params['sketch']._points.values())
        named = [p for p in pts if p.name.endswith('_ctr')]
        assert named, [p.name for p in pts]
        centres.append((named[0].x, named[0].y))
    return centres


class TestLiftingEyeIsABoltedPadEye:

    def test_the_tree_is_one_plate_symmetric_lug_open_holes(self):
        part = _run('lifting_eye.kenforma')
        assert part.part_number == 'KF-LEY-0001'
        assert part.get_feature('Platform') is None
        assert part.get_feature('PadEyeFillet') is None
        assert part.get_feature('Flange').kind == 'extrude'
        lug = part.get_feature('Lug')
        assert lug is not None and lug.kind == 'extrude'
        assert lug.params.get('direction') == '+Y'
        assert lug.params.get('symmetric') in (None, False)
        assert abs(lug.params['depth_si'] - 0.022) < 1e-12
        for gone in (
            'RootPos', 'RootNeg', 'Stem', 'Crown',
            'CrownPos', 'CrownNeg', 'CrownMid',
            'StemNeg', 'StemPos',
            'EdgeCrownPos', 'EdgeCrownNeg',
            'EdgeStemNeg', 'EdgeStemPos',
        ):
            assert part.get_feature(gone) is None, gone
        bore = part.get_feature('HoistBore')
        assert bore.kind == 'cut_extrude'
        assert bore.params.get('direction') == '+Y'
        assert bore.params.get('symmetric') in (None, False)
        # Sharp stem + true crown arc. Roots are RootFillet.
        sketch = part.get_feature('lug_profile').params['sketch']
        assert list(sketch._polylines) == []
        assert len(sketch._lines) == 3
        assert len(sketch._arcs) == 1
        arc = next(iter(sketch._arcs.values()))
        assert abs(arc.radius - 0.040) < 1e-12
        fillet = part.get_feature('RootFillet')
        assert fillet is not None and fillet.kind == 'fillet'
        assert part._features[-1] is fillet

    def test_the_lug_sketch_sits_on_one_cheek(self):
        """The cap on y=0 was the seam. This prism starts on the
        −Y cheek and runs the full thickness, so the caps are
        y = ±11 mm."""
        part = _run('lifting_eye.kenforma')
        plane = part.get_feature('lug_profile').params.get('plane_obj')
        assert abs(float(getattr(plane, 'offset', 0.0)) + 0.011) < 1e-12

    def test_the_four_bolts_are_open_m8_clearance_holes(self):
        part = _run('lifting_eye.kenforma')
        centres = _bolt_centres(part)
        xs = sorted({round(c[0], 9) for c in centres})
        ys = sorted({round(c[1], 9) for c in centres})
        assert xs == [-0.042, 0.042]
        assert ys == [-0.026, 0.026]
        # Bolts are cut from the plate top, after the plate exists.
        names = [n.name for n in part._features]
        assert names.index('Flange') < names.index('Bolt1')

    def test_the_flange_is_one_rounded_rect(self):
        part = _run('lifting_eye.kenforma')
        flange = _polyline_pts(part, 'flange_profile')
        assert len(flange) > 8
        assert part.get_feature('platform_profile') is None

    def test_the_root_rounds_are_the_last_fillet(self):
        """Fails on cf5d6e32: roots lived in the lug polyline."""
        part = _run('lifting_eye.kenforma')
        assert part.get_feature('root_pos_profile') is None
        fillet = part.get_feature('RootFillet')
        assert fillet is not None and fillet.kind == 'fillet'
        assert abs(fillet.params['radius_si'] - 0.005) < 1e-12
        assert fillet.params['selector_kind'] == 'edges'
        assert len(fillet.params['selectors']) == 4
        assert part._features[-1] is fillet
        sketch = part.get_feature('lug_profile').params['sketch']
        xs = [pt.x for pt in sketch._points.values()]
        for x in xs:
            assert any(abs(x + other) < 1e-9 for other in xs)

    @pytest.mark.occ
    def test_root_fillet_selects_the_flange_top_footprint(self):
        """Fails on cf5d6e32: roots were chords, not four R5 cylinders."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        part = _run('lifting_eye.kenforma')
        fillet = part.get_feature('RootFillet')
        assert len(fillet.params['selectors']) == 4
        _compound, shapes = FeatureEvaluator(part).evaluate()
        assert _classify_root_fillet_cylinders(shapes[0]) == (
            ['cheek', 'cheek', 'root', 'root']
        )

    def test_the_hoist_bore_is_concentric_with_the_crown(self):
        """Bore axis and crown centre agree within 0.01 mm.

        The crown centre is the authored sk.arc centre, not a
        copy of BORE_LIFT. The bore circle is the hoist sketch.
        """
        part = _run('lifting_eye.kenforma')
        sketch = part.get_feature('lug_profile').params['sketch']
        arc = next(iter(sketch._arcs.values()))
        assert abs(arc.radius - 0.040) < 1e-9
        crown = (arc.center.x, arc.center.y)

        sketch = part.get_feature('hoist_profile').params['sketch']
        centre = sketch._points['hoist_centre']
        bore = next(iter(sketch._circles.values()))
        assert abs(bore.radius - 0.010) < 1e-12
        gap = math.hypot(centre.x - crown[0], centre.y - crown[1])
        assert gap < 1e-5, f'bore axis is {gap * 1000:.4f} mm off the crown'


def _classify_root_fillet_cylinders(solid):
    """The 4 R5 footprint cylinders: two roots and two cheeks."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    found = []
    seen = set()
    exp = TopExp_Explorer(solid, TopAbs_FACE)
    while exp.More():
        surf = BRepAdaptor_Surface(exp.Current(), True)
        exp.Next()
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surf.Cylinder()
        if abs(cyl.Radius() - 5.0) > 0.05:
            continue
        loc = cyl.Axis().Location()
        direction = cyl.Axis().Direction()
        if abs(abs(loc.X()) - 45.0) <= 0.5 and abs(loc.Z() - 11.0) <= 0.5:
            if abs(abs(direction.Y()) - 1.0) <= 0.05:
                key = ('root', 1 if loc.X() > 0 else -1)
                if key in seen:
                    found.append('extra')
                else:
                    seen.add(key)
                    found.append('root')
                continue
        if abs(abs(loc.Y()) - 16.0) <= 0.5 and abs(loc.Z() - 11.0) <= 0.5:
            if abs(abs(direction.X()) - 1.0) <= 0.05:
                key = ('cheek', 1 if loc.Y() > 0 else -1)
                if key in seen:
                    found.append('extra')
                else:
                    seen.add(key)
                    found.append('cheek')
    return sorted(found)


class TestLiftingEyeNamesTheFemBindFaces:

    #: Aliases the linear-static study binds to. Generated
    #: identifiers stay valid; the aliases are the contract.
    FEM_ALIASES = {
        'mount_face': 'Flange.bottom',
        'bolt_1':     'Bolt1.wall',
        'bolt_2':     'Bolt2.wall',
        'bolt_3':     'Bolt3.wall',
        'bolt_4':     'Bolt4.wall',
        'hoist_bore': 'HoistBore.wall',
    }

    def test_the_taught_faces_exist_under_both_spellings(self):
        part = _run('lifting_eye.kenforma')
        for alias, identifier in self.FEM_ALIASES.items():
            assert part.named_face(identifier), identifier
            assert part.named_face(alias), alias
            assert part.named_face(alias).identifier == identifier
        rims = [f.identifier for f in part._face_registry.all_faces()
                if '.rim.' in f.identifier]
        assert rims == []

    def test_mount_and_load_faces_are_the_fem_pair(self):
        part = _run('lifting_eye.kenforma')
        mount = part.named_face('mount_face')
        load = part.named_face('hoist_bore')
        assert mount.identifier == 'Flange.bottom'
        assert load.identifier == 'HoistBore.wall'
        assert mount.identifier != load.identifier


class TestLiftingEyeGeometry:
    """The three complaints, measured on the solid.

    (a) each bolt axis is clear above the plate,
    (b) the lug is symmetric about y=0,
    (c) no fillet on the lug is larger than 6 mm.
    """

    def test_no_fillet_on_the_lug_is_larger_than_6_mm(self):
        """RootFillet is the 5 mm closed 4-edge boss fillet."""
        part = _run('lifting_eye.kenforma')
        fillet = part.get_feature('RootFillet')
        assert fillet is not None and fillet.kind == 'fillet'
        assert abs(fillet.params['radius_si'] - 0.005) < 1e-12
        for node in part._features:
            assert node.kind != 'chamfer', node.name
            if node.kind == 'fillet':
                assert node.params.get('radius_si', 0.0) <= 0.006 + 1e-12, (
                    node.name
                )

    @pytest.mark.occ
    def test_the_bore_cylinder_axis_is_the_crown_centre(self):
        """The R10 hoist cylinder sits on x = 0, z = 22 mm."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        from kenforma.export.step import FeatureEvaluator

        part = _run('lifting_eye.kenforma')
        _compound, shapes = FeatureEvaluator(part).evaluate()
        solid = shapes[0]
        found = []
        exp = TopExp_Explorer(solid, TopAbs_FACE)
        while exp.More():
            surf = BRepAdaptor_Surface(exp.Current(), True)
            if surf.GetType() == GeomAbs_Cylinder:
                cyl = surf.Cylinder()
                if abs(cyl.Radius() - 10.0) < 0.05:
                    loc = cyl.Axis().Location()
                    found.append((loc.X(), loc.Y(), loc.Z(), cyl.Radius()))
            exp.Next()
        assert found, 'no R10 cylinder on the solid'
        for x, _y, z, radius in found:
            assert abs(x - 0.0) < 0.01
            assert abs(z - 22.0) < 0.01
            assert abs(radius - 10.0) < 0.01

    @pytest.mark.occ
    def test_bolt_holes_are_clear_above_the_plate(self):
        """No solid in an r=8 mm cylinder above each hole centre."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
        from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON
        from OCC.Core.gp import gp_Pnt

        from kenforma.export.step import FeatureEvaluator

        part = _run('lifting_eye.kenforma')
        _compound, shapes = FeatureEvaluator(part).evaluate()
        solid = shapes[0]
        centres = _bolt_centres(part)
        assert len(centres) == 4

        def inside(x_mm, y_mm, z_mm):
            probe = BRepClass3d_SolidClassifier(
                solid, gp_Pnt(x_mm, y_mm, z_mm), 1e-6,
            )
            return probe.State() in (TopAbs_IN, TopAbs_ON)

        heights_mm = (6.2, 7.0, 8.0, 10.0, 14.0, 20.0, 40.0, 70.0)
        for cx, cy in centres:
            for z in heights_mm:
                for step in range(24):
                    ang = math.radians(step * 15.0)
                    for radius_mm in (0.0, 4.0, 7.99):
                        x = cx * 1000.0 + radius_mm * math.cos(ang)
                        y = cy * 1000.0 + radius_mm * math.sin(ang)
                        assert not inside(x, y, z), (
                            f'solid above hole ({cx}, {cy}) at '
                            f'({x:.2f}, {y:.2f}, {z})'
                        )

    @pytest.mark.occ
    def test_the_lug_is_symmetric_about_y0(self):
        """Bbox of the solid above the plate, and volume either side of y=0.

        The flange is wider than the lug, so the whole-part bbox cannot
        see a one-sided cheek. The clip is z above the plate top.
        """
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.gp import gp_Pnt

        from kenforma.export.step import FeatureEvaluator

        part = _run('lifting_eye.kenforma')
        _compound, shapes = FeatureEvaluator(part).evaluate()
        solid = shapes[0]
        plate_top = _PLATE_TOP_M * 1000.0

        clip = BRepPrimAPI_MakeBox(
            gp_Pnt(-200.0, -200.0, plate_top + 0.05),
            gp_Pnt(200.0, 200.0, 200.0),
        ).Shape()
        lug = BRepAlgoAPI_Common(solid, clip)
        lug.Build()
        box = Bnd_Box()
        brepbndlib.Add(lug.Shape(), box)
        _xmin, ymin, _zmin, _xmax, ymax, _zmax = box.Get()
        assert abs(ymin + ymax) <= 0.05, (ymin, ymax)

        def volume(ymin_box, ymax_box):
            slab = BRepPrimAPI_MakeBox(
                gp_Pnt(-200.0, ymin_box, -50.0),
                gp_Pnt(200.0, ymax_box, 200.0),
            ).Shape()
            common = BRepAlgoAPI_Common(solid, slab)
            common.Build()
            props = GProp_GProps()
            brepgprop.VolumeProperties(common.Shape(), props)
            return props.Mass()

        positive = volume(0.0, 200.0)
        negative = volume(-200.0, 0.0)
        assert positive > 0.0 and negative > 0.0
        assert abs(positive - negative) / max(positive, negative) <= 0.01

    @pytest.mark.occ
    def test_no_face_lies_in_the_midplane(self):
        """No lug face lies in y=0. The prism caps are the cheeks."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.GeomAbs import GeomAbs_Plane
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_IN, TopAbs_OUT
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.gp import gp_Pnt

        from kenforma.export.step import FeatureEvaluator

        part = _run('lifting_eye.kenforma')
        _compound, shapes = FeatureEvaluator(part).evaluate()
        solid = shapes[0]
        plate_top = _PLATE_TOP_M * 1000.0

        exp = TopExp_Explorer(solid, TopAbs_FACE)
        while exp.More():
            face = exp.Current()
            box = Bnd_Box()
            brepbndlib.Add(face, box)
            xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
            surf = BRepAdaptor_Surface(face)
            if (abs(ymin) < 0.4 and abs(ymax) < 0.4
                    and zmax > plate_top + 1.0):
                raise AssertionError(
                    f'face lies in y=0 above the plate: '
                    f'y {ymin:.3f}..{ymax:.3f} z {zmin:.2f}..{zmax:.2f}'
                )
            if surf.GetType() == GeomAbs_Plane:
                plane = surf.Plane()
                normal = plane.Axis().Direction()
                if abs(normal.Y()) > 0.95 and zmax > plate_top + 1.0:
                    assert abs(plane.Location().Y()) > 0.5, (
                        plane.Location().Y(), ymin, ymax, zmin, zmax,
                    )
            exp.Next()

        def inside(y_mm, z_mm):
            probe = BRepClass3d_SolidClassifier(
                solid, gp_Pnt(0.0, y_mm, z_mm), 1e-4,
            )
            return probe.State()

        # Crest stays at z=62 across the thickness. RootFillet
        # is at the plate; it does not pull the crest in.
        for y_mm in (0.0, 3.0, 6.0, -3.0, -6.0, 10.0):
            assert inside(y_mm, 61.9) == TopAbs_IN, y_mm
            assert inside(y_mm, 62.15) == TopAbs_OUT, y_mm

        def at(x_mm, y_mm, z_mm):
            probe = BRepClass3d_SolidClassifier(
                solid, gp_Pnt(x_mm, y_mm, z_mm), 1e-4,
            )
            return probe.State()

        # Above the root the stem side is the plane x=±40.
        # The root round is meat outside that plane, near the
        # plate, and it does not reach |y|=16.5.
        assert at(-40.15, 0.0, 12.0) == TopAbs_OUT
        assert at(-39.9, 0.0, 15.0) == TopAbs_IN
        assert at(-41.2, 0.0, 6.6) == TopAbs_IN
        assert at(-43.0, 0.0, 9.0) == TopAbs_OUT
        assert at(-39.8, 16.5, 8.0) == TopAbs_OUT

    @pytest.mark.occ
    def test_the_toe_slab_has_no_sliver(self):
        """No chip in the toe slab, and no two coplanar faces share an edge on the lug.

        A chip is a face whose two smaller bounding dimensions are
        both under 0.3 mm. The stem side and the plate are thin in
        only one direction. The crown is a true cylinder, so there
        are no adjacent planar crown chords.
        """
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.GeomAbs import GeomAbs_Plane
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer, topexp
        from OCC.Core.TopTools import (
            TopTools_IndexedDataMapOfShapeListOfShape,
            TopTools_ListIteratorOfListOfShape,
        )
        from OCC.Core.TopoDS import topods

        from kenforma.export.step import FeatureEvaluator

        part = _run('lifting_eye.kenforma')
        _compound, shapes = FeatureEvaluator(part).evaluate()
        solid = shapes[0]
        chips = []

        exp = TopExp_Explorer(solid, TopAbs_FACE)
        while exp.More():
            face = topods.Face(exp.Current())
            box = Bnd_Box()
            brepbndlib.Add(face, box)
            xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
            in_slab = (
                (xmin < 40.5 and xmax > 39.5)
                or (xmin < -39.5 and xmax > -40.5)
            )
            if in_slab and zmax > 6.2:
                dims = sorted((xmax - xmin, ymax - ymin, zmax - zmin))
                if dims[0] < 0.3 and dims[1] < 0.3:
                    chips.append((
                        round(dims[0], 3), round(dims[1], 3),
                        round(ymin, 2), round(ymax, 2),
                        round(zmin, 2), round(zmax, 2),
                    ))
            exp.Next()
        assert chips == []

        owned = TopTools_IndexedDataMapOfShapeListOfShape()
        topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, owned)
        pairs = []
        for index in range(1, owned.Size() + 1):
            found = []
            # Keep the list alive. A temporary here is freed
            # before the iterator reads it, and that segfaults.
            neighbours = owned.FindFromIndex(index)
            iterator = TopTools_ListIteratorOfListOfShape(neighbours)
            while iterator.More():
                found.append(topods.Face(iterator.Value()))
                iterator.Next()
            if len(found) < 2:
                continue
            planes = []
            for face in found[:2]:
                box = Bnd_Box()
                brepbndlib.Add(face, box)
                _xmin, _ymin, _zmin, _xmax, _ymax, zmax = box.Get()
                if zmax <= 6.2:
                    planes = None
                    break
                surf = BRepAdaptor_Surface(face)
                if surf.GetType() != GeomAbs_Plane:
                    planes = None
                    break
                plane = surf.Plane()
                normal = plane.Axis().Direction()
                loc = plane.Location()
                planes.append((
                    (normal.X(), normal.Y(), normal.Z()),
                    (loc.X(), loc.Y(), loc.Z()),
                ))
            if not planes or len(planes) < 2:
                continue
            (n1, p1), (n2, p2) = planes
            dot = abs(n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2])
            dist = abs(
                n1[0] * (p2[0] - p1[0])
                + n1[1] * (p2[1] - p1[1])
                + n1[2] * (p2[2] - p1[2])
            )
            if dot > 0.9999 and dist < 0.01:
                pairs.append((round(dot, 6), round(dist, 4)))
        assert pairs == []
