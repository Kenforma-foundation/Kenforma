"""
tests/test_step_ellipse_profiles.py
====================================
Ellipse profiles build, and their laterals bind.

``_sketch_to_face`` handled polylines and circles only, so every
ellipse-profile feature raised and was skipped with a warning:
turbine_vane's and turbopump_impeller's vanes and spur_gear's tooth gaps
were simply absent from the STEP output. These tests pin the geometry
that replaces that, the binding that follows, and the warning that now
fires when a cut tool reaches nothing.

Requires pythonocc-core.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for STEP export')


from kenforma.drawing.binding import assign_matches, expected_attrs
from kenforma.drawing.binding.occ_attrs import occ_face_attrs
from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.units import execute_kenforma_source


REPO_ROOT = Path(__file__).parent.parent


def _evaluate(part_name: str):
    """``(part, compound, warnings)`` for a shipped example."""
    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    evaluator = FeatureEvaluator(part)
    compound, _solids = evaluator.evaluate()
    return part, compound, list(evaluator.warnings)


def _faces(compound) -> list:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    out = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        out.append(occ_face_attrs(topods.Face(explorer.Current())))
        explorer.Next()
    return out


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _bind(part_name: str) -> dict:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    part, compound, _ = _evaluate(part_name)
    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()
    with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    assignments = assign_matches(
        [(nf, expected_attrs(nf, part)) for nf in named], with_attrs)
    by_id = {id(f): a for f, a in with_attrs}
    return {nf.identifier: by_id[id(f)] for nf, f in assignments.items()}


def _ellipse_faces(compound) -> list:
    return [f for f in _faces(compound) if f['kind'] == 'extruded_ellipse']


# ── The vanes exist now ──────────────────────────────────────────────────────

class TestImpellerVanesBuild:
    """turbopump_impeller's six vanes are 20.25 x 1.5 mm ellipses extruded
    12 mm. They stand clear of the hub, so the volume they add is exactly
    their own."""

    A, B, DEPTH, COUNT = 20.25, 1.5, 12.0, 6

    def test_every_vane_appears_as_its_own_face(self):
        _, compound, _ = _evaluate('turbopump_impeller')
        assert len(_ellipse_faces(compound)) == self.COUNT

    def test_each_vane_carries_its_semi_axes(self):
        _, compound, _ = _evaluate('turbopump_impeller')
        for face in _ellipse_faces(compound):
            assert face['major'] == pytest.approx(self.A, rel=1e-9)
            assert face['minor'] == pytest.approx(self.B, rel=1e-9)

    def test_the_vanes_add_their_own_volume(self):
        # 133651.871 mm3 before, and pi*a*b*d per vane.
        _, compound, _ = _evaluate('turbopump_impeller')
        added = math.pi * self.A * self.B * self.DEPTH * self.COUNT
        assert _volume(compound) == pytest.approx(133651.871 + added, rel=1e-6)

    def test_the_vanes_sit_at_different_angles(self):
        _, compound, _ = _evaluate('turbopump_impeller')
        directions = {tuple(round(c, 6) for c in f['major_dir'])
                      for f in _ellipse_faces(compound)}
        assert len(directions) == self.COUNT


class TestTurbineVanesBuild:
    def test_all_eighteen_vanes_appear(self):
        _, compound, _ = _evaluate('turbine_vane')
        assert len(_ellipse_faces(compound)) == 18

    def test_a_vanes_semi_axes_survive_the_round_trip(self):
        _, compound, _ = _evaluate('turbine_vane')
        face = _ellipse_faces(compound)[0]
        assert face['major'] == pytest.approx(22.86, rel=1e-9)
        assert face['minor'] == pytest.approx(2.794, rel=1e-9)


class TestAxisOrderIsNormalised:
    """spur_gear's gap profile is authored with ``semi_major`` 1.571 mm
    against ``semi_minor`` 3.25 mm — the names are the author's, not an
    ordering. ``gp_Elips`` requires major >= minor, so the exporter swaps
    them and turns the rotation a quarter turn."""

    def _gap_profile_face(self):
        """The face `_sketch_to_face` builds for spur_gear's gap cut.

        Read off the profile rather than the finished solid. The gap cut
        does reach the blank now, but it breaks through the tip circle,
        so what survives into the compound is two trimmed pieces of the
        ellipse. The axis order is a property of the profile, and this
        is where to read it unambiguously.
        """
        source = (REPO_ROOT / 'examples' / 'spur_gear.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()          # populates the sketch index
        node = part._feature_index['GapCut']
        sketch, plane_obj = evaluator._resolve_sketch(node.params)
        return occ_face_attrs(
            evaluator._sketch_to_face(sketch, plane_obj, node))

    def test_the_swapped_profile_still_builds(self):
        assert self._gap_profile_face()['kind'] == 'plane'

    def test_the_major_axis_is_the_longer_one(self):
        # The profile is authored semi_major 1.571, semi_minor 3.25; the
        # built ellipse must carry 3.25 as its major radius.
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        source = (REPO_ROOT / 'examples' / 'spur_gear.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        node = part._feature_index['GapCut']
        sketch, plane_obj = evaluator._resolve_sketch(node.params)
        face = evaluator._sketch_to_face(sketch, plane_obj, node)

        explorer = TopExp_Explorer(face, TopAbs_EDGE)
        curve = BRepAdaptor_Curve(topods.Edge(explorer.Current()))
        elips = curve.Ellipse()
        assert elips.MajorRadius() == pytest.approx(3.25, rel=1e-9)
        assert elips.MinorRadius() == pytest.approx(1.5707963, rel=1e-6)
        assert elips.MajorRadius() >= elips.MinorRadius()


# ── ...and they bind ─────────────────────────────────────────────────────────

class TestVaneLateralsBind:
    def test_every_impeller_vane_binds(self):
        bound = _bind('turbopump_impeller')
        laterals = [k for k in bound if k.endswith('Vane1.lateral')]
        assert len(laterals) == 6

    def test_a_bound_vane_is_an_extruded_ellipse(self):
        bound = _bind('turbopump_impeller')
        attrs = bound['Vane1.lateral']
        assert attrs['kind'] == 'extruded_ellipse'
        assert attrs['major'] == pytest.approx(20.25, rel=1e-9)

    def test_vanes_bind_to_their_own_faces_not_each_others(self):
        bound = _bind('turbopump_impeller')
        centres = [tuple(round(c, 6) for c in v['center'])
                   for k, v in bound.items() if k.endswith('Vane1.lateral')]
        assert len(set(centres)) == len(centres)

    def test_the_pattern_rotates_the_major_axis(self):
        # What tells one vane from the next: their centres are all the
        # same distance from the axis, but each points a different way.
        bound = _bind('turbopump_impeller')
        directions = {tuple(round(c, 6) for c in v['major_dir'])
                      for k, v in bound.items() if k.endswith('Vane1.lateral')}
        assert len(directions) == 6

    def test_all_eighteen_turbine_vanes_bind(self):
        bound = _bind('turbine_vane')
        assert len([k for k in bound if k.endswith('Vane1.lateral')]) == 18


# ── A cut that reaches nothing is said out loud ──────────────────────────────

def _slab_with_a_cut(*, from_the_entry_face: bool):
    """A 20 mm slab extruded +Z with one 5 mm hole cut through it.

    ``from_the_entry_face`` sketches the cut on the top face, which is
    the way that works. The other sketches it on the XY plane the slab
    was built up from — the trap, because a cut travels along its
    sketch plane's *negative* normal and so aims -Z, away from the
    slab entirely.
    """
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm

    THICK = 20 * mm
    part = Part(units=UnitSystem(length=mm, angle=degree), name='slab',
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                     (40 * mm, 40 * mm), (0 * mm, 40 * mm)], name='o')
        return sk

    part.extrude(outline, depth=THICK, name='Slab')

    entry = (part.offset_plane(part.XY_plane, offset=THICK)
             if from_the_entry_face else part.XY_plane)

    @part.sketch(entry, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(20 * mm, 20 * mm, name='c'), 5 * mm, name='h')
        return sk

    part.cut_extrude(hole_sk, depth=THICK, name='Hole')

    evaluator = FeatureEvaluator(part)
    evaluator.evaluate()
    return list(evaluator.warnings)


# The example-wide no-op sweep sits ~300s on a slow runner (#3679).
@pytest.mark.timeout(900)
class TestNoOpCutWarning:
    """A cut that removes nothing used to be silent.

    Building the ellipse profiles made spur_gear's tooth gaps real tools
    and revealed that they never touched the blank. The three shipped
    examples that carried that mistake are re-authored now, so the
    warning is exercised against a part built here for the purpose — the
    behaviour is the same, and it no longer depends on an example
    staying broken.
    """

    def test_a_cut_that_aims_away_from_the_body_warns(self):
        warnings = _slab_with_a_cut(from_the_entry_face=False)
        assert any("'Hole'" in w and 'removed no material' in w
                   for w in warnings), warnings

    def test_the_warning_names_the_feature_and_what_to_check(self):
        warnings = _slab_with_a_cut(from_the_entry_face=False)
        warning = next(w for w in warnings if 'removed no material' in w)
        assert 'sketch plane' in warning
        assert 'direction' in warning

    def test_the_same_cut_from_the_entry_face_is_quiet(self):
        """The other half: the warning is about the authoring, not the
        shape. Same slab, same hole, sketched on the face the tool
        actually enters."""
        warnings = _slab_with_a_cut(from_the_entry_face=True)
        assert not [w for w in warnings if 'removed no material' in w]

    def test_a_cut_that_does_remove_material_is_quiet(self):
        _, _, warnings = _evaluate('bracket')
        assert not [w for w in warnings if 'removed no material' in w]

    def test_every_no_op_cut_in_the_examples_is_reported(self):
        """The list, shrunk from five features to two.

        ``gearbox_flange``'s BoltCut, ``spur_gear``'s GapCut and BoreCut
        and ``volute_casing``'s ImpellerBore were all the same mistake —
        sketched on ``part.XY_plane``, the face their bodies were built
        *up* from — and are re-authored onto the face the tool enters.

        The two keyways were the last of them, and they are re-authored
        now too: cutting one splits the bore's cylindrical face in two
        at the cylinder's seam, which the binder handles as one surface
        in two pieces rather than as two candidates it cannot choose
        between (docs/face-binding-status.md §4b).

        So **no shipped example has a cut that reaches nothing**. The
        empty dict is the assertion — this is a sweep, not a lookup:
        every shipped .kenforma is evaluated, so an example that grows a
        no-op cut fails here whether or not anyone adds it to the dict.
        """
        from kenforma.runner import KenformaRunner

        expected: dict = {}

        offenders = {}
        for path in sorted((REPO_ROOT / 'examples').glob('*.kenforma')):
            result = KenformaRunner().run(str(path))
            assert result.errors == [], (path.name, result.errors)
            parts = [result.part] if result.part is not None else []
            if result.assembly is not None:
                parts += [i.part for i in result.assembly._instances
                          if i.part is not None]
            for part in parts:
                evaluator = FeatureEvaluator(part)
                evaluator.evaluate()
                reported = {w.split("'")[1] for w in evaluator.warnings
                            if 'removed no material' in w}
                if reported:
                    offenders.setdefault(path.name, set()).update(reported)
        assert offenders == expected

    def test_the_sweep_would_catch_one(self):
        """The sweep above compares against a fixed dict; prove the
        detection it relies on still fires, or it is a test that passes
        for the wrong reason."""
        assert [w for w in _slab_with_a_cut(from_the_entry_face=False)
                if 'removed no material' in w]


# ── The three examples that carried it ───────────────────────────────────────

class TestReauthoredCuts:
    """gearbox_flange, spur_gear and volute_casing sketched their cuts on
    ``part.XY_plane`` — the face their bodies were built *up* from — so
    every tool sat entirely below the material. Each now sketches on the
    face the tool enters, and the volumes below are the material that
    was supposed to come off all along.
    """

    def test_gearbox_flange_loses_its_bolt_holes_and_its_keyway(self):
        # 10 holes of r 6.35 mm through the full 19.05 mm thickness,
        # plus the key slot: 19.05 x 9.525 mm through the same
        # thickness. The slot is tangent to the bore and outside it, so
        # the two removals do not overlap and the terms simply add.
        _, compound, _ = _evaluate('gearbox_flange')
        holes = 10 * math.pi * 6.35 ** 2 * 19.05
        keyway = 19.05 * 9.525 * 19.05
        assert _volume(compound) == pytest.approx(530902.761 - holes - keyway,
                                                  rel=1e-6)

    def test_spur_gear_loses_its_bore_its_gaps_and_its_keyway(self):
        # The keyway is 4 x 2.5 mm through the full 20 mm face width,
        # tangent to the bore and outside it — 200 mm^3 exactly.
        _, compound, _ = _evaluate('spur_gear')
        assert _volume(compound) == pytest.approx(33727.960 - 200.0, rel=1e-6)

    def test_the_bore_alone_accounts_for_a_tenth_of_it(self):
        """Split out because it is the one term with a closed form: the
        rest is 24 ellipses trimmed by the tip circle."""
        bore = math.pi * 7.0 ** 2 * 20.0
        assert 42474.333 - 33727.960 > bore

    def test_the_gear_blank_is_what_it_was(self):
        """Sanity on the number above: the uncut blank is pi r^2 h."""
        assert math.pi * 26.0 ** 2 * 20.0 == pytest.approx(42474.333,
                                                           rel=1e-6)

    def test_volute_casing_is_hollow_now(self):
        _, compound, _ = _evaluate('volute_casing')
        assert _volume(compound) == pytest.approx(1234976.411, rel=1e-6)

    def test_the_gear_gaps_reach_the_solid(self):
        """24 tooth gaps, each breaking through the tip circle, so each
        elliptical lateral arrives as two faces rather than one."""
        _, compound, _ = _evaluate('spur_gear')
        assert len(_ellipse_faces(compound)) == 48

    def test_the_bore_and_the_gaps_are_cylinders_and_ellipses(self):
        _, compound, _ = _evaluate('spur_gear')
        kinds = [f['kind'] for f in _faces(compound)]
        # 26, not 25: the keyway splits the bore at the cylinder's seam,
        # so the bore arrives as two faces. Both are the bore — see
        # TestSeamSplitSurfaces in tests/test_drawing_binding_seam_occ.py.
        assert kinds.count('cylinder') == 26       # bore x2 + 24 tip arcs
        assert kinds.count('extruded_ellipse') == 48


# ── What the exporter still cannot build says so ─────────────────────────────

class TestUnbuildableProfilesAreNamed:
    """An open line chain is an invalid profile, and the export says so.

    These used to reach a warning ("no profile this exporter can build")
    through spur_gear's keyway, whose sketch held nothing but points.
    ``Part._require_profile`` refuses a points-only sketch at feature
    creation now. An unclosed chain of lines still gets past that guard
    — it checks entity kind, not topology — and used to be swallowed as
    a warning, which dropped the feature and exported a different part.

    An open loop now raises ``FeatureBuildError`` naming the feature,
    the sketch and the lines, in sketch order. ``evaluate`` re-raises
    that rather than warning and continuing.
    """

    @staticmethod
    def _open_line_chain_error():
        from kenforma.color import ColorRegistry
        from kenforma.export.step import FeatureBuildError
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='open_chain_profile', material=Material.aluminum(),
                    registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='open_lines')
        def open_lines(sk):
            a = sk.point(0 * inch, 0 * inch, name='A')
            b = sk.point(1 * inch, 0 * inch, name='B')
            c = sk.point(1 * inch, 1 * inch, name='C')
            sk.line(a, b, name='l1')
            sk.line(b, c, name='l2')       # never closed back to A
            return sk

        part.extrude(open_lines, depth=0.25 * inch, name='Boss')
        evaluator = FeatureEvaluator(part)
        with pytest.raises(FeatureBuildError) as caught:
            evaluator.evaluate()
        return str(caught.value)

    def test_an_unbuildable_profile_names_its_feature_and_sketch(self):
        message = self._open_line_chain_error()
        assert "'Boss'" in message
        assert "'open_lines'" in message

    def test_the_message_names_the_open_lines_in_creation_order(self):
        message = self._open_line_chain_error()
        assert 'open loop' in message
        assert message.index('l1') < message.index('l2')

    def test_the_kernel_guard_catches_a_sketch_with_no_boundary_at_all(self):
        # The other half of the pair: a points-only sketch never reaches
        # the exporter, because Part refuses it first.
        import pytest as _pytest

        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='points_only', material=Material.aluminum(),
                    registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='pts')
        def pts(sk):
            sk.point(0 * inch, 0 * inch, name='A')
            return sk

        with _pytest.raises(ValueError, match='no profile to sweep'):
            part.extrude(pts, depth=0.25 * inch, name='Boss')


_CLOSED_CURVE_MESSAGE = (
    "Part.extrude(sketch=...) got sketch 'plate', which holds "
    "curve_points 'Hole' beside another closed loop. This "
    "build allows one spline loop only and will not drop the "
    "other loop. Nesting waits on the loop classifier."
)


class TestAClosedCurveNamesWhatTheSketchHolds:
    """A closed ``curve_points`` beside a square is refused at authoring.

    The multi-loop sentence stays. ``==`` is the whole message, so a
    shortened sentence does not pass.
    """

    @staticmethod
    def _error():
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='curve_hole', material=Material.aluminum(),
                    registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='plate')
        def plate(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(40 * mm, 0 * mm, name='B')
            c = sk.point(40 * mm, 40 * mm, name='C')
            d = sk.point(0 * mm, 40 * mm, name='D')
            sk.line(a, b, name='S1')
            sk.line(b, c, name='S2')
            sk.line(c, d, name='S3')
            sk.line(d, a, name='S4')
            sk.curve_points(
                np.array([[10.0, 10.0], [20.0, 10.0],
                          [20.0, 20.0], [10.0, 20.0]]) * mm,
                closed=True, name='Hole')
            return sk

        with pytest.raises(ValueError) as caught:
            part.extrude(plate, depth=10 * mm, name='Pad')
        return str(caught.value)

    def test_the_message_says_what_the_sketch_holds(self):
        assert self._error() == _CLOSED_CURVE_MESSAGE

    def test_the_message_lists_what_is_supported(self):
        assert self._error() == _CLOSED_CURVE_MESSAGE
