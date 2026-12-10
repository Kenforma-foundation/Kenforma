"""
tests/test_fillet_loft_hub_occ.py
=================================
#4217: a fillet after a twisted loft vane is fused through a hub.

A two-section ruled loft between sections at different stagger comes
back from OCC with hyperbolic-paraboloid sides. Those have a surface
identity key in ``seam_split_groups`` but no ``axis``. A hub cut
through the vane leaves two pieces of each side with the same key, and
the generatrix test then raised ``KeyError: 'axis'`` for every later
fillet on the part, whatever face it named.

These tests run the issue's repro: revolve a hub (cylinder or cone),
loft a staggered vane through it, then fillet.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core',
                    reason='pythonocc-core required for the OCC fillet')


from kenforma.export._step.errors import FeatureBuildError         # noqa: E402
from kenforma.export.step import FeatureEvaluator                  # noqa: E402
from kenforma.part import Part                                     # noqa: E402
from kenforma.units import UnitSystem, degree, mm                  # noqa: E402


def _rect(cy, cz, width, height, stagger_deg):
    c = math.cos(math.radians(stagger_deg))
    s = math.sin(math.radians(stagger_deg))
    out = []
    for dy, dz in ((-width / 2, -height / 2), (width / 2, -height / 2),
                   (width / 2, height / 2), (-width / 2, height / 2)):
        out.append(((cy + dy * c - dz * s) * mm, (cz + dy * s + dz * c) * mm))
    return out


def _section(part, offset_mm, pts, name):
    plane = part.offset_plane(
        part.YZ_plane, offset=offset_mm * mm, name=name + '_pl')

    def _draw(sk, pts=pts, name=name):
        sk.polyline(pts, name=name)
        return sk

    return part.sketch(plane, name=name)(_draw)


def _hub_with_vane(hub, *, count=1):
    """Revolved hub with a staggered ruled loft vane through it.

    The vane runs from x = -30 mm to x = +30 mm, so the hub (r ≤ 16 mm)
    cuts each twisted side into two pieces on one surface.
    """
    part = Part(name='loft_hub', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XZ_plane, name='hub_profile')
    def hub_profile(sk):
        if hub == 'cylinder':
            pts = [(0 * mm, 0 * mm), (12 * mm, 0 * mm),
                   (12 * mm, -30 * mm), (0 * mm, -30 * mm)]
        else:
            pts = [(0 * mm, 0 * mm), (8 * mm, 0 * mm),
                   (16 * mm, -30 * mm), (0 * mm, -30 * mm)]
        sk.polyline(pts, name='meridian')
        return sk

    part.revolve(hub_profile, axis=part.axis.Z, angle=360 * degree,
                 name='Hub')
    start = _section(part, -30.0, _rect(0.0, -15.0, 3.0, 20.0, -20.0), 'sa')
    end = _section(part, 30.0, _rect(0.0, -15.0, 3.0, 20.0, 20.0), 'sb')
    blade = part.loft(start, end, name='Blade')
    if count > 1:
        part.pattern_circular(blade, axis=part.axis.Z, count=count,
                              angle=360 * degree, name='Blades')
    return part


def _faces(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    out = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        out.append(topods.Face(explorer.Current()))
        explorer.Next()
    return out


def _torus_count(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Torus

    return sum(1 for f in _faces(shape)
               if BRepAdaptor_Surface(f).GetType() == GeomAbs_Torus)


def _evaluate_valid(part):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    compound, _ = FeatureEvaluator(part).evaluate()
    assert compound is not None
    assert BRepCheck_Analyzer(compound).IsValid()
    return compound


class TestLoftHubFillet:
    """#4217 repro: revolve a hub, loft a vane through it, fillet."""

    @pytest.mark.parametrize('hub', ['cylinder', 'cone'])
    def test_cut_vane_leaves_axisless_pieces_with_one_key(self, hub):
        # Precondition, so the fillet tests below are not vacuous: the
        # loft sides are axis-less hyperbolic paraboloids and the hub
        # leaves at least two pieces with the same identity key.
        from kenforma.drawing.binding.occ_attrs import (
            _surface_identity_key, occ_face_attrs, seam_split_groups,
        )

        part = _hub_with_vane(hub)
        compound, _ = FeatureEvaluator(part).evaluate()
        faces = _faces(compound)
        attrs = [occ_face_attrs(f) for f in faces]
        keys = {}
        for i, a in enumerate(attrs):
            if a.get('kind') == 'hyperbolic_paraboloid':
                assert 'axis' not in a
                keys.setdefault(_surface_identity_key(a), []).append(i)
        shared = [v for v in keys.values() if len(v) > 1]
        assert shared, keys
        groups = seam_split_groups(faces)
        in_groups = {i for g in groups for i in g}
        assert not in_groups & {i for v in shared for i in v}, groups

    @pytest.mark.parametrize('hub', ['cylinder', 'cone'])
    def test_fillet_after_vane_through_hub_succeeds(self, hub):
        part = _hub_with_vane(hub)
        _evaluate_valid(part)
        before = _torus_count(FeatureEvaluator(part).evaluate()[0])
        part.fillet('Hub.lateral_0', radius=1.0 * mm, name='CapRound')
        compound = _evaluate_valid(part)
        assert _torus_count(compound) == before + 1

    def test_fillet_after_patterned_vanes_succeeds(self):
        part = _hub_with_vane('cylinder', count=3)
        before = _torus_count(_evaluate_valid(part))
        part.fillet('Hub.lateral_0', radius=1.0 * mm, name='CapRound')
        compound = _evaluate_valid(part)
        # One cap edge, one rounding: exactly one new torus face.
        assert _torus_count(compound) == before + 1

    @pytest.mark.parametrize('hub,radius', [
        ('cylinder', 1.0), ('cylinder', 0.5), ('cone', 1.0),
    ])
    def test_root_fillet_failure_is_typed_not_key_error(self, hub, radius):
        # The hub wall carries the vane-root edges. Whether OCC can
        # blend them is out of scope here; if it cannot, the error is
        # the typed OpenCASCADE refusal, not KeyError: 'axis'. A solid
        # that comes back without an error must be BRepCheck-valid.
        from OCC.Core.BRepCheck import BRepCheck_Analyzer

        part = _hub_with_vane(hub)
        part.fillet('Hub.lateral_1', radius=radius * mm, name='Root')
        try:
            compound, _ = FeatureEvaluator(part).evaluate(use_cache=False)
        except FeatureBuildError as exc:
            assert 'KeyError' not in str(exc), str(exc)
            assert "'axis'" not in str(exc), str(exc)
            assert 'OpenCASCADE' in str(exc), str(exc)
        else:
            assert compound is not None
            assert BRepCheck_Analyzer(compound).IsValid(), (
                f'{hub} root fillet at {radius} mm returned an invalid '
                f'solid without raising')


def _two_faces_on_one_z_line():
    """Two box faces that share one straight edge along Z."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.GeomAbs import GeomAbs_Line
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    faces = _faces(BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape())

    def z_edges(face):
        out = []
        explorer = TopExp_Explorer(face, TopAbs_EDGE)
        while explorer.More():
            edge = topods.Edge(explorer.Current())
            curve = BRepAdaptor_Curve(edge)
            if (curve.GetType() == GeomAbs_Line
                    and abs(curve.Line().Direction().Z()) > 0.999):
                out.append(edge)
            explorer.Next()
        return out

    for i, fa in enumerate(faces):
        for fb in faces[i + 1:]:
            if any(ea.IsSame(eb) for ea in z_edges(fa) for eb in z_edges(fb)):
                return [fa, fb]
    raise AssertionError('box has no two faces on one Z edge')


_SADDLE = {
    'kind': 'hyperbolic_paraboloid',
    'poles': (((0.0, 0.0, 0.0), (10.0, 0.0, 0.0)),
              ((0.0, 10.0, 0.0), (10.0, 10.0, 5.0))),
    'major_dir': (1.0, 0.0, 0.0),
}
_DISH = {
    'kind': 'elliptic_paraboloid',
    'poles': (((0.0, 0.0, 0.0), (5.0, 0.0, 1.0), (10.0, 0.0, 0.0)),
              ((0.0, 5.0, 1.0), (5.0, 5.0, 2.0), (10.0, 5.0, 1.0)),
              ((0.0, 10.0, 0.0), (5.0, 10.0, 1.0), (10.0, 10.0, 0.0))),
    'major_dir': (1.0, 0.0, 0.0),
}
_CYLINDER = {
    'kind': 'cylinder', 'radius': 5.0,
    'axis': (0.0, 0.0, 1.0), 'point': (0.0, 0.0, 0.0),
}


def _groups_for(monkeypatch, attrs):
    """seam_split_groups on two faces that share a Z line, as ``attrs``."""
    from kenforma.drawing.binding import occ_attrs

    faces = _two_faces_on_one_z_line()

    def _attrs(face):
        for f in faces:
            if f.IsSame(face):
                return dict(attrs)
        raise AssertionError('unexpected face')

    monkeypatch.setattr(occ_attrs, 'occ_face_attrs', _attrs)
    return occ_attrs.seam_split_groups(faces)


class TestSeamGroupsSkipAxislessFaces:
    """Kernel review F5: the bucketing guard, one input shape per branch.

    Two real faces share a straight Z edge (so the generatrix test runs);
    the attributes are synthetic, so each guard branch is hit exactly.
    """

    @pytest.mark.parametrize('axis', ['missing', None, ()])
    def test_axisless_saddle_pieces_are_skipped(self, monkeypatch, axis):
        attrs = dict(_SADDLE)
        if axis != 'missing':
            attrs['axis'] = axis
        assert _groups_for(monkeypatch, attrs) == []

    def test_axisless_elliptic_paraboloid_pair_is_skipped(self, monkeypatch):
        assert _groups_for(monkeypatch, _DISH) == []

    def test_saddle_pair_with_an_axis_is_still_grouped(self, monkeypatch):
        attrs = dict(_SADDLE, axis=(0.0, 0.0, 1.0))
        assert _groups_for(monkeypatch, attrs) == [(0, 1)]

    def test_cylinder_pair_on_a_generatrix_is_still_grouped(
            self, monkeypatch):
        assert _groups_for(monkeypatch, _CYLINDER) == [(0, 1)]
