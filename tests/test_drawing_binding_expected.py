"""
tests/test_drawing_binding_expected.py
=======================================
Tests for ``kenforma.drawing.binding.expected``. Pure-Python; runs in
the sandbox without OCC.

Tests derive expected attributes for synthetic NamedFaces against
mock parts that mimic the feature-tree shape ``expected_attrs``
expects: a ``_feature_index`` dict mapping feature names to objects
with ``.kind`` and ``.params``.
"""

from __future__ import annotations

import inspect
import math
from dataclasses import dataclass
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.binding.expected import (
    expected_attrs,
    _decompose_identifier,
    _profile_center_mm,
    _rounding_attrs,
    _rounding_feature_for,
    _SHELL_DIRTY_KINDS,
    _translate_attrs,
    _rotate_attrs_around_axis,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


# ── Fixtures: mock part + named face ──────────────────────────────────────────

@dataclass
class _MockNode:
    kind: str
    params: dict
    name: str = 'feat'


@dataclass
class _MockPlane:
    """Stand-in for ``ReferencePlane``, which is what a sketch feature
    node actually carries: the plane it sits on and the offset along
    that plane's normal, in SI metres."""
    plane: str = 'XY'
    offset: float = 0.0


@dataclass
class _MockNamedFace:
    identifier: str
    created_by: str = 'feat'


class _MockPart:
    """Minimal stand-in for Part exposing _feature_index and _features.

    _features is the ordered list (cut_extrude.bottom derivation
    walks it to find prior extrudes for through-cut detection).
    """
    def __init__(self):
        self._feature_index: dict = {}
        self._features: list = []

    def add(self, name: str, kind: str, params: dict | None = None,
             *, sketch_node: dict | None = None) -> _MockNode:
        n = _MockNode(name=name, kind=kind, params=params or {})
        self._feature_index[name] = n
        self._features.append(n)
        if sketch_node is not None:
            sk_name = params.get('sketch') if params else None
            if sk_name:
                sk_n = _MockNode(name=sk_name, kind='sketch', params=sketch_node)
                self._feature_index[sk_name] = sk_n
                # sketch is a sibling, not in _features
        return n


# ── Identifier decomposition ──────────────────────────────────────────────────

class TestDecomposeIdentifier:
    """Returns ``(pattern_chain, src_feature, suffix)``.

    ``pattern_chain`` used to be a ``(feature, index)`` *pair* in the
    tuple, because only one level of patterning could be spelled. A
    pattern of a pattern composes one prefix per level, so it is a list
    now, outermost first, and empty for an unpatterned face — see
    ``test_a_pattern_of_a_pattern`` below for the case that forced it.
    """

    def test_simple(self):
        assert _decompose_identifier('Boss1.top') == ([], 'Boss1', 'top')

    def test_with_dot_in_suffix(self):
        # Pattern instances have multi-segment suffixes
        assert _decompose_identifier('A.b.c') == ([], 'A', 'b.c')

    def test_pattern_instance(self):
        r = _decompose_identifier('HolePattern.instance_2.Cut1.wall')
        assert r == ([('HolePattern', 2)], 'Cut1', 'wall')

    def test_pattern_instance_deeper(self):
        r = _decompose_identifier('Pat.instance_0.Cut1.side.foo')
        assert r == ([('Pat', 0)], 'Cut1', 'side.foo')

    def test_a_pattern_of_a_pattern(self):
        """The whole reason this returns a list.

        Peeling one level left ``RowPattern`` as the source feature — a
        ``pattern_linear``, which no per-kind derivation handles — so
        the face came back ``unknown`` and no drawing could dimension
        it. Outermost first, which is the order the identifier reads.
        """
        r = _decompose_identifier(
            'BoltPattern.instance_1.RowPattern.instance_1.Cut1.wall')
        assert r == ([('BoltPattern', 1), ('RowPattern', 1)], 'Cut1', 'wall')

    def test_three_levels_decompose_too(self):
        """Nothing stops a third, so nothing here assumes two."""
        r = _decompose_identifier(
            'A.instance_1.B.instance_2.C.instance_3.Cut1.wall')
        assert r == ([('A', 1), ('B', 2), ('C', 3)], 'Cut1', 'wall')

    def test_side_n(self):
        assert _decompose_identifier('Boss1.side_3') == ([], 'Boss1', 'side_3')

    def test_empty(self):
        assert _decompose_identifier('') == ([], None, None)

    def test_single_segment(self):
        assert _decompose_identifier('foo') == ([], None, None)

    def test_invalid_instance_index(self):
        r = _decompose_identifier('Pat.instance_notanumber.Cut1.wall')
        assert r == ([], None, None)


# ── Translation / rotation helpers ───────────────────────────────────────────

class TestTranslateAttrs:
    def test_translates_point(self):
        attrs = {'kind': 'plane', 'point': (1.0, 2.0, 3.0), 'normal': (0, 0, 1)}
        out = _translate_attrs(attrs, (10.0, 0.0, 0.0))
        assert out['point'] == (11.0, 2.0, 3.0)
        assert out['normal'] == (0, 0, 1)   # unchanged

    def test_translates_axis_point(self):
        attrs = {'kind': 'revolution_surface', 'axis_point': (0.0, 0.0, 0.0), 'axis': (0, 0, 1)}
        out = _translate_attrs(attrs, (5.0, 0.0, 0.0))
        assert out['axis_point'] == (5.0, 0.0, 0.0)
        assert out['axis'] == (0, 0, 1)

    def test_translates_cylinder_anchor(self):
        attrs = {'kind': 'cylinder', 'point': (10.0, 20.0, 0.0),
                 'axis': (0, 0, -1), 'radius': 5.0}
        out = _translate_attrs(attrs, (1.0, 2.0, 3.0))
        assert out['point'] == (11.0, 22.0, 3.0)
        assert out['radius'] == 5.0


class TestRotateAttrs:
    def test_quarter_turn_around_z(self):
        # Point (1, 0, 0) rotated 90° around +Z → (0, 1, 0)
        attrs = {'kind': 'cylinder', 'point': (1.0, 0.0, 0.0),
                 'axis': (0, 0, 1), 'radius': 0.5}
        out = _rotate_attrs_around_axis(attrs, (0, 0, 1), math.pi / 2)
        x, y, z = out['point']
        assert abs(x - 0.0) < 1e-9
        assert abs(y - 1.0) < 1e-9
        assert abs(z - 0.0) < 1e-9
        # Axis is parallel to the pattern axis; Rodrigues leaves it alone.
        ax, ay, az = out['axis']
        assert abs(ax - 0.0) < 1e-9
        assert abs(ay - 0.0) < 1e-9
        assert abs(az - 1.0) < 1e-9

    def test_full_turn_returns_original(self):
        attrs = {'kind': 'plane', 'point': (3.0, 4.0, 5.0), 'normal': (0, 0, 1)}
        out = _rotate_attrs_around_axis(attrs, (0, 0, 1), 2 * math.pi)
        x, y, z = out['point']
        assert abs(x - 3.0) < 1e-9
        assert abs(y - 4.0) < 1e-9
        assert abs(z - 5.0) < 1e-9
        nx, ny, nz = out['normal']
        assert abs(nx - 0.0) < 1e-9
        assert abs(ny - 0.0) < 1e-9
        assert abs(nz - 1.0) < 1e-9

    def test_radial_axis_rotates_with_the_pattern(self):
        """#1497: a cylinder whose axis points *out* of the pattern axis.

        Axial holes hid the miss — their axis is parallel to the
        pattern axis, so leaving ``axis`` unrotated still matched.
        A radial port (liner wall, manifold stub) keeps the seed
        direction if ``axis`` is skipped, and every patterned instance
        then mates as if it were still the seed.
        """
        attrs = {'kind': 'cylinder', 'point': (10.0, 0.0, 0.0),
                 'axis': (1.0, 0.0, 0.0), 'radius': 2.5}
        out = _rotate_attrs_around_axis(attrs, (0, 0, 1), math.pi / 2)
        x, y, z = out['point']
        assert abs(x - 0.0) < 1e-9
        assert abs(y - 10.0) < 1e-9
        assert abs(z - 0.0) < 1e-9
        ax, ay, az = out['axis']
        assert abs(ax - 0.0) < 1e-9
        assert abs(ay - 1.0) < 1e-9
        assert abs(az - 0.0) < 1e-9

    def test_radial_normal_and_direction_rotate_with_the_pattern(self):
        """The same Rodrigues step carries plane normals and ``direction``."""
        attrs = {
            'kind': 'plane',
            'point': (10.0, 0.0, 0.0),
            'normal': (1.0, 0.0, 0.0),
            'direction': (1.0, 0.0, 0.0),
        }
        out = _rotate_attrs_around_axis(attrs, (0, 0, 1), math.pi / 2)
        nx, ny, nz = out['normal']
        assert abs(nx - 0.0) < 1e-9
        assert abs(ny - 1.0) < 1e-9
        assert abs(nz - 0.0) < 1e-9
        dx, dy, dz = out['direction']
        assert abs(dx - 0.0) < 1e-9
        assert abs(dy - 1.0) < 1e-9
        assert abs(dz - 0.0) < 1e-9


# ── expected_attrs for extrude faces ─────────────────────────────────────────

class TestExpectedExtrude:
    def test_extrude_top(self):
        # extrude(depth=10mm, direction=+Z) on XY plane → top at z=10
        part = _MockPart()
        part.add('Boss1', 'extrude', {
            'depth_si': 0.010,   # meters → 10 mm
            'direction': '+Z',
            'sketch': 'sketch_0',
        })
        sk_node = _MockNode(name='sketch_0', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        part._feature_index['sketch_0'] = sk_node

        attrs = expected_attrs(_MockNamedFace('Boss1.top'), part)
        assert attrs['kind'] == 'plane'
        assert attrs['normal'] == (0.0, 0.0, 1.0)
        assert attrs['point'][2] == pytest.approx(10.0)

    def test_extrude_bottom(self):
        part = _MockPart()
        part.add('Boss1', 'extrude', {
            'depth_si': 0.010,
            'direction': '+Z',
            'sketch': 'sketch_0',
        })
        part._feature_index['sketch_0'] = _MockNode(
            name='sketch_0', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})

        attrs = expected_attrs(_MockNamedFace('Boss1.bottom'), part)
        assert attrs['kind'] == 'plane'
        # Bottom faces point opposite to extrude direction
        assert attrs['normal'] == (0.0, 0.0, -1.0)
        assert attrs['point'][2] == pytest.approx(0.0)

    def test_extrude_side_is_unknown(self):
        # Y-min defers side faces
        part = _MockPart()
        part.add('Boss1', 'extrude', {
            'depth_si': 0.010, 'direction': '+Z', 'sketch': 'sketch_0',
        })
        part._feature_index['sketch_0'] = _MockNode(
            name='sketch_0', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        attrs = expected_attrs(_MockNamedFace('Boss1.side_3'), part)
        assert attrs['kind'] == 'unknown'

    def test_extrude_lateral_is_unknown(self):
        part = _MockPart()
        part.add('Boss1', 'extrude', {
            'depth_si': 0.010, 'direction': '+Z', 'sketch': 'sketch_0',
        })
        part._feature_index['sketch_0'] = _MockNode(
            name='sketch_0', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        attrs = expected_attrs(_MockNamedFace('Boss1.lateral'), part)
        assert attrs['kind'] == 'unknown'

    def test_extrude_no_depth_unknown(self):
        part = _MockPart()
        part.add('Boss1', 'extrude', {'direction': '+Z', 'sketch': 'sketch_0'})
        part._feature_index['sketch_0'] = _MockNode(
            name='sketch_0', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        attrs = expected_attrs(_MockNamedFace('Boss1.top'), part)
        assert attrs['kind'] == 'unknown'


# ── expected_attrs for import_step (identity) ─────────────────────────────────

class TestExpectedImportStepIdentity:
    def test_without_occ_identity_is_marked_and_unknown(self, monkeypatch):
        """No OCC: still an identity, not a scored unknown kind.

        Hardware has OCC, so without this pin the predictor tries to
        read the mock path and reports ``STEP file not found`` instead
        of the no-OCC reason the quick job is supposed to lock.
        """
        monkeypatch.setattr(
            'kenforma.geometry.step_import.occ_available', lambda: False)
        part = _MockPart()
        part.add('Housing', 'import_step', {
            'path': 'vendor/housing.step',
            'content_hash': 'sha256:abc',
        })
        attrs = expected_attrs(
            _MockNamedFace('Housing.plane_0', created_by='Housing'), part)
        assert attrs.get('identity') is True
        assert attrs['kind'] == 'unknown'
        assert 'OpenCASCADE' in attrs['reason']

    def test_import_kind_is_not_a_generic_unknown(self):
        part = _MockPart()
        part.add('Housing', 'import_step', {'path': 'x.step'})
        attrs = expected_attrs(
            _MockNamedFace('Housing.plane_0', created_by='Housing'), part)
        assert 'no derivation for feature kind' not in attrs.get('reason', '')


# ── expected_attrs for cut_extrude ────────────────────────────────────────────

class TestExpectedCutExtrude:
    def _setup_circular_sketch(self, part, sketch_name='hole_sketch',
                                cx=0.019, cy=0.019, r=0.00475, offset_si=0.0):
        """Add a sketch with a single circle. Mimics the kenforma sketch
        API shape: ``sk._circles`` dict of circle objects with
        ``.center.x``, ``.center.y``, ``.radius``."""
        class _Q:
            """Pint-quantity stand-in: has .magnitude and .units."""
            def __init__(self, v, u='meter'):
                self.magnitude = v
                self.units = u
            def __float__(self): return self.magnitude
        class _Pt:
            def __init__(self, x, y):
                self.x = _Q(x)
                self.y = _Q(y)
        class _Circle:
            def __init__(self, cx, cy, r):
                self.center = _Pt(cx, cy)
                self.radius = _Q(r)
        class _Sketch:
            def __init__(self):
                self._circles = {'h': _Circle(cx, cy, r)}

        sk_node = _MockNode(
            name=sketch_name, kind='sketch',
            params={'plane_obj': _MockPlane('XY', offset_si),
                    'sketch': _Sketch()},
        )
        part._feature_index[sketch_name] = sk_node

    def test_through_cut_bottom_nonexistent(self):
        # bracket-style: a prior extrude with same depth → through-cut →
        # cut's .bottom face doesn't exist
        part = _MockPart()
        part.add('Boss1', 'extrude', {
            'depth_si': 0.00635,    # bracket THICK
            'direction': '+Z',
            'sketch': 'sk_boss',
        })
        part._feature_index['sk_boss'] = _MockNode(
            name='sk_boss', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        self._setup_circular_sketch(part, 'sk_hole', offset_si=0.00635)
        part.add('Cut1', 'cut_extrude', {
            'depth_si': 0.00635,    # matches Boss1's depth → through
            'direction': '-Z',
            'sketch': 'sk_hole',
        })
        attrs = expected_attrs(_MockNamedFace('Cut1.bottom'), part)
        assert attrs['kind'] == 'nonexistent'

    def test_blind_cut_bottom_planar(self):
        # cut depth ≠ host thickness → cut.bottom IS a real planar face
        part = _MockPart()
        part.add('Boss1', 'extrude', {
            'depth_si': 0.020,
            'direction': '+Z',
            'sketch': 'sk_boss',
        })
        part._feature_index['sk_boss'] = _MockNode(
            name='sk_boss', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        self._setup_circular_sketch(part, 'sk_hole', offset_si=0.020)
        part.add('BlindCut', 'cut_extrude', {
            'depth_si': 0.005,   # only 5mm into a 20mm host
            'direction': '-Z',
            'sketch': 'sk_hole',
        })
        attrs = expected_attrs(_MockNamedFace('BlindCut.bottom'), part)
        assert attrs['kind'] == 'plane'

    def _setup_elliptical_sketch(self, part, sketch_name='gap_sketch',
                                 cx=0.0, cy=0.02, major=0.00325,
                                 minor=0.001571, angle=0.0, offset_si=0.0):
        """A sketch holding one ellipse and nothing else — the shape a
        gear's tooth-gap cut has."""
        class _Q:
            def __init__(self, v):
                self.magnitude = v
            def __float__(self):
                return self.magnitude

        class _Pt:
            def __init__(self, x, y):
                self.x = _Q(x)
                self.y = _Q(y)

        class _Ellipse:
            def __init__(self):
                self.center = _Pt(cx, cy)
                self.semi_major = _Q(major)
                self.semi_minor = _Q(minor)
                self.angle_rad = angle

        class _Sketch:
            def __init__(self):
                self._ellipses = {'e': _Ellipse()}

        part._feature_index[sketch_name] = _MockNode(
            name=sketch_name, kind='sketch',
            params={'plane_obj': _MockPlane('XY', offset_si),
                    'sketch': _Sketch()},
        )

    def _blind_elliptical_cut(self, depth_si=0.005):
        part = _MockPart()
        part.add('Blank', 'extrude', {
            'depth_si': 0.020, 'direction': '+Z', 'sketch': 'sk_blank'})
        part._feature_index['sk_blank'] = _MockNode(
            name='sk_blank', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.0)})
        self._setup_elliptical_sketch(part, 'sk_gap', offset_si=0.020)
        part.add('GapCut', 'cut_extrude', {
            'depth_si': depth_si, 'direction': '-Z', 'sketch': 'sk_gap'})
        return part

    def test_an_elliptical_cut_floor_is_a_plane(self):
        # The floor derivation used to demand a circle or a polyline, so
        # an ellipse profile — a gear's tooth gap — reported that its
        # floor could not be predicted.
        attrs = expected_attrs(_MockNamedFace('GapCut.bottom'),
                               self._blind_elliptical_cut())
        assert attrs['kind'] == 'plane'

    def test_the_elliptical_floor_is_anchored_on_the_ellipse_centre(self):
        attrs = expected_attrs(_MockNamedFace('GapCut.bottom'),
                               self._blind_elliptical_cut())
        # Sketch on XY at z = 20 mm, cutting -Z for 5 mm, ellipse centred
        # at (0, 20) mm in sketch coordinates.
        assert attrs['point'][0] == pytest.approx(0.0)
        assert attrs['point'][1] == pytest.approx(20.0)
        assert attrs['point'][2] == pytest.approx(15.0)

    def test_a_through_elliptical_cut_has_no_floor(self):
        attrs = expected_attrs(_MockNamedFace('GapCut.bottom'),
                               self._blind_elliptical_cut(depth_si=0.020))
        assert attrs['kind'] == 'nonexistent'

    def test_a_through_cut_says_so_even_with_an_unreadable_profile(self):
        """The through-cut answer never depended on the profile.

        Asking for a readable profile *first* made an unreadable one
        hide the real answer behind an 'unknown' — which is how
        spur_gear's 24 gap cuts reported that their floors could not be
        predicted when the truth was that they do not exist.
        """
        part = _MockPart()
        part.add('Blank', 'extrude', {
            'depth_si': 0.020, 'direction': '+Z', 'sketch': 'sk_blank'})
        part._feature_index['sk_blank'] = _MockNode(
            name='sk_blank', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.0)})

        class _Empty:
            pass

        part._feature_index['sk_odd'] = _MockNode(
            name='sk_odd', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.020), 'sketch': _Empty()})
        part.add('OddCut', 'cut_extrude', {
            'depth_si': 0.020, 'direction': '-Z', 'sketch': 'sk_odd'})

        attrs = expected_attrs(_MockNamedFace('OddCut.bottom'), part)
        assert attrs['kind'] == 'nonexistent'

    def test_a_blind_cut_with_an_unreadable_profile_still_says_unknown(self):
        """The other half of the pair: reordering must not silence the
        case the message was written for."""
        part = _MockPart()
        part.add('Blank', 'extrude', {
            'depth_si': 0.020, 'direction': '+Z', 'sketch': 'sk_blank'})
        part._feature_index['sk_blank'] = _MockNode(
            name='sk_blank', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.0)})

        class _Empty:
            pass

        part._feature_index['sk_odd'] = _MockNode(
            name='sk_odd', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.020), 'sketch': _Empty()})
        part.add('OddCut', 'cut_extrude', {
            'depth_si': 0.005, 'direction': '-Z', 'sketch': 'sk_odd'})

        attrs = expected_attrs(_MockNamedFace('OddCut.bottom'), part)
        assert attrs['kind'] == 'unknown'
        assert 'profile this module can read' in attrs['reason']

    def test_cut_extrude_wall_is_cylinder(self):
        part = _MockPart()
        part.add('Boss1', 'extrude', {
            'depth_si': 0.00635, 'direction': '+Z', 'sketch': 'sk_boss',
        })
        part._feature_index['sk_boss'] = _MockNode(
            name='sk_boss', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        self._setup_circular_sketch(part, 'sk_hole',
                                     cx=0.019, cy=0.019, r=0.00475,
                                     offset_si=0.00635)
        part.add('Cut1', 'cut_extrude', {
            'depth_si': 0.00635, 'direction': '-Z', 'sketch': 'sk_hole',
        })
        attrs = expected_attrs(_MockNamedFace('Cut1.wall'), part)
        assert attrs['kind'] == 'cylinder'
        assert attrs['axis'] == (0.0, 0.0, -1.0)
        assert attrs['radius'] == pytest.approx(4.75, rel=1e-3)
        # Anchor point at the cut origin
        assert attrs['point'][0] == pytest.approx(19.0, rel=1e-2)
        assert attrs['point'][1] == pytest.approx(19.0, rel=1e-2)
        assert attrs['point'][2] == pytest.approx(6.35, rel=1e-2)


# ── Pattern transforms applied to base attrs ──────────────────────────────────

class TestPatternLinear:
    def _bracket_setup(self):
        """Build a bracket-like part with Boss1 + Cut1 + HolePattern."""
        part = _MockPart()
        part.add('Boss1', 'extrude', {
            'depth_si': 0.00635, 'direction': '+Z', 'sketch': 'sk_boss',
        })
        part._feature_index['sk_boss'] = _MockNode(
            name='sk_boss', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        # Add the circle sketch for the cut
        class _Q:
            def __init__(self, v): self.magnitude = v; self.units = 'meter'
            def __float__(self): return self.magnitude
        class _Pt:
            def __init__(self, x, y): self.x = _Q(x); self.y = _Q(y)
        class _Circle:
            def __init__(self, cx, cy, r):
                self.center = _Pt(cx, cy); self.radius = _Q(r)
        class _Sketch:
            def __init__(self):
                self._circles = {'h': _Circle(0.019, 0.019, 0.00475)}
        part._feature_index['sk_hole'] = _MockNode(
            name='sk_hole', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.00635), 'sketch': _Sketch()})
        part.add('Cut1', 'cut_extrude', {
            'depth_si': 0.00635, 'direction': '-Z', 'sketch': 'sk_hole',
        })
        part.add('HolePattern', 'pattern_linear', {
            'feature': 'Cut1',
            'direction': '+X',
            'spacing_si': 0.0381,   # bracket spacing in metres
            'count': 4,
        })
        return part

    def test_pattern_instance_translates_cylinder(self):
        part = self._bracket_setup()
        # Cut1.wall is at x=19.05 mm. instance_2 should be at
        # x = 19.05 + 2 * 38.1 = 95.25 mm
        seed = expected_attrs(_MockNamedFace('Cut1.wall'), part)
        inst = expected_attrs(
            _MockNamedFace('HolePattern.instance_2.Cut1.wall',
                            created_by='Cut1'), part,
        )
        assert seed['kind'] == 'cylinder'
        assert inst['kind'] == 'cylinder'
        assert inst['point'][0] == pytest.approx(95.25, rel=1e-3)
        assert inst['point'][1] == pytest.approx(seed['point'][1], rel=1e-3)
        # Radius and axis unchanged across instances
        assert inst['radius'] == seed['radius']
        assert inst['axis'] == seed['axis']

    def test_pattern_instance_0_matches_seed(self):
        part = self._bracket_setup()
        seed = expected_attrs(_MockNamedFace('Cut1.wall'), part)
        inst0 = expected_attrs(
            _MockNamedFace('HolePattern.instance_0.Cut1.wall',
                            created_by='Cut1'), part,
        )
        # Instance 0 should match the seed exactly (zero offset)
        assert inst0['point'][0] == pytest.approx(seed['point'][0])


class TestPatternCircular:
    def test_rotates_around_z(self):
        # 4-instance circular pattern around Z, 360° → each instance
        # is 90° apart. instance_1 should rotate the seed by 90°.
        part = _MockPart()
        part._feature_index['sk_hole'] = _MockNode(
            name='sk_hole', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.0)})

        class _Q:
            def __init__(self, v): self.magnitude = v; self.units = 'meter'
            def __float__(self): return self.magnitude
        class _Pt:
            def __init__(self, x, y): self.x = _Q(x); self.y = _Q(y)
        class _Circle:
            def __init__(self, cx, cy, r):
                self.center = _Pt(cx, cy); self.radius = _Q(r)
        class _Sketch:
            def __init__(self):
                # Hole at x=10, y=0 (on the +X axis)
                self._circles = {'h': _Circle(0.010, 0.000, 0.001)}
        part._feature_index['sk_hole'].params['sketch'] = _Sketch()

        part.add('BasePlate', 'extrude', {
            'depth_si': 0.01, 'direction': '+Z', 'sketch': 'sk_plate',
        })
        part._feature_index['sk_plate'] = _MockNode(
            name='sk_plate', kind='sketch', params={'plane_obj': _MockPlane('XY', 0.0)})
        part.add('Cut1', 'cut_extrude', {
            'depth_si': 0.01, 'direction': '-Z', 'sketch': 'sk_hole',
        })
        part.add('BoltPattern', 'pattern_circular', {
            'feature': 'Cut1',
            'axis': '+Z',
            'count': 4,
            'angle_rad': 2 * math.pi,
        })

        seed = expected_attrs(_MockNamedFace('Cut1.wall'), part)
        # Seed should be at (10, 0)
        assert seed['point'][0] == pytest.approx(10.0)
        assert seed['point'][1] == pytest.approx(0.0)

        inst1 = expected_attrs(
            _MockNamedFace('BoltPattern.instance_1.Cut1.wall',
                            created_by='Cut1'), part,
        )
        # 90° rotation: (10, 0) → (0, 10)
        assert inst1['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert inst1['point'][1] == pytest.approx(10.0, abs=1e-6)
        # Axial hole: axis is parallel to the pattern axis, so it
        # stays (0, 0, ±1) either before or after the #1497 fix.
        assert abs(inst1['axis'][2]) == pytest.approx(1.0, abs=1e-9)

    def test_radial_instance_rotates_the_seed_axis(self):
        """#1497 through ``expected_attrs``, not just the helper.

        A hole punched through a YZ wall has its cylinder axis along
        world +X. Patterning that hole around +Z is the combustor
        case: instance_1 must point +Y, not still +X.
        """
        part = _MockPart()

        class _Q:
            def __init__(self, v): self.magnitude = v; self.units = 'meter'
            def __float__(self): return self.magnitude
        class _Pt:
            def __init__(self, x, y): self.x = _Q(x); self.y = _Q(y)
        class _Circle:
            def __init__(self, cx, cy, r):
                self.center = _Pt(cx, cy); self.radius = _Q(r)
        class _Sketch:
            def __init__(self):
                # Sketch on YZ: (sx, sy) = (world Y, world Z).
                # Centre at world (0, 10 mm, 0).
                self._circles = {'h': _Circle(0.010, 0.000, 0.001)}

        part._feature_index['sk_hole'] = _MockNode(
            name='sk_hole', kind='sketch',
            params={'plane_obj': _MockPlane('YZ', 0.0), 'sketch': _Sketch()})
        part.add('Cut1', 'cut_extrude', {
            # '+Z' on a YZ sketch is the plane normal: world +X.
            'depth_si': 0.01, 'direction': '+Z', 'sketch': 'sk_hole',
        })
        part.add('PortPattern', 'pattern_circular', {
            'feature': 'Cut1',
            'axis': '+Z',
            'count': 4,
            'angle_rad': 2 * math.pi,
        })

        seed = expected_attrs(_MockNamedFace('Cut1.wall'), part)
        assert seed['kind'] == 'cylinder'
        assert seed['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert seed['point'][1] == pytest.approx(10.0, abs=1e-6)
        assert seed['axis'][0] == pytest.approx(1.0, abs=1e-6)
        assert seed['axis'][1] == pytest.approx(0.0, abs=1e-6)

        inst1 = expected_attrs(
            _MockNamedFace('PortPattern.instance_1.Cut1.wall',
                            created_by='Cut1'), part,
        )
        assert inst1['kind'] == 'cylinder'
        # Position: (0, 10, 0) → (-10, 0, 0) around +Z.
        assert inst1['point'][0] == pytest.approx(-10.0, abs=1e-6)
        assert inst1['point'][1] == pytest.approx(0.0, abs=1e-6)
        # Axis: +X → +Y. Without #1497 this stayed the seed's +X.
        assert inst1['axis'][0] == pytest.approx(0.0, abs=1e-6)
        assert inst1['axis'][1] == pytest.approx(1.0, abs=1e-6)
        assert inst1['axis'][2] == pytest.approx(0.0, abs=1e-6)


# ── Unknown / missing features ────────────────────────────────────────────────

class TestUnknownAndMissing:
    def test_missing_feature_returns_unknown(self):
        part = _MockPart()
        attrs = expected_attrs(
            _MockNamedFace('Phantom.top', created_by='Phantom'), part)
        assert attrs['kind'] == 'unknown'

    def test_unhandled_feature_kind(self):
        part = _MockPart()
        part.add('Fillet1', 'fillet', {})
        attrs = expected_attrs(
            _MockNamedFace('Fillet1.something', created_by='Fillet1'), part)
        assert attrs['kind'] == 'unknown'

    def test_revolve_with_non_numeric_axis(self):
        part = _MockPart()
        part.add('Body', 'revolve', {
            'axis_point': 'Z',     # string, not coords
            'axis_dir': [0, 0, 1],
        })
        attrs = expected_attrs(_MockNamedFace('Body.lateral'), part)
        assert attrs['kind'] == 'unknown'


class TestProfileCentreReadsEveryEntityKindAProfileCanBe:
    """The anchor for an extrude's ``.top`` and ``.bottom``.

    Any point on a plane identifies the plane, but the scorer also asks
    whether that point is on this particular *face*, so an anchor that
    falls back to the sketch origin puts the prediction wherever the
    origin happens to be. That fallback is silent by design — a sketch
    this module cannot read still has to produce an answer — which is
    what let an ellipse go unread for eight rounds.

    ``turbine_vane`` paid 18 faces for it and ``turbopump_impeller``
    12. The tests below are one per entity kind, so the next kind added
    to ``Sketch`` fails loudly here rather than costing another part.
    """

    def _sketch(self, part, sketch, name='sk'):
        part._feature_index[name] = _MockNode(
            name=name, kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.0), 'sketch': sketch})
        return name

    def test_an_ellipse_contributes_its_centre(self):
        """The one that was missing. 40 mm off the origin along y, which
        is where a vane sits relative to its disk's axis."""
        class _Q:
            def __init__(self, v): self.magnitude = v
            def __float__(self): return self.magnitude

        class _Pt:
            def __init__(self, x, y):
                self.x, self.y = _Q(x), _Q(y)

        class _Ellipse:
            center = _Pt(0.0, 0.040)

        class _Sketch:
            _ellipses = {'e': _Ellipse()}

        part = _MockPart()
        name = self._sketch(part, _Sketch())
        assert _profile_center_mm(name, part) == pytest.approx((0.0, 40.0))

    def test_a_circle_contributes_its_centre(self):
        class _Q:
            def __init__(self, v): self.magnitude = v
            def __float__(self): return self.magnitude

        class _Pt:
            def __init__(self, x, y):
                self.x, self.y = _Q(x), _Q(y)

        class _Circle:
            center = _Pt(0.019, 0.019)

        class _Sketch:
            _circles = {'c': _Circle()}

        part = _MockPart()
        name = self._sketch(part, _Sketch())
        assert _profile_center_mm(name, part) == pytest.approx((19.0, 19.0))

    def test_a_polyline_contributes_its_vertices(self):
        class _Polyline:
            points_si = [(0.0, 0.0), (0.010, 0.0), (0.010, 0.010),
                         (0.0, 0.010)]

        class _Sketch:
            _polylines = {'p': _Polyline()}

        part = _MockPart()
        name = self._sketch(part, _Sketch())
        assert _profile_center_mm(name, part) == pytest.approx((5.0, 5.0))

    def test_an_unreadable_sketch_falls_back_to_the_origin(self):
        """Not a bug — ``expected_attrs`` answers for every named face of
        every part and must not raise. It is the *quietness* of this
        path that the tests above exist to offset."""
        class _Sketch:
            pass

        part = _MockPart()
        name = self._sketch(part, _Sketch())
        assert _profile_center_mm(name, part) == (0.0, 0.0)


class TestEllipticalPrismCapsAreAnchoredOverThePrism:
    def _vane_part(self, cy=0.040):
        """One elliptical extrude, offset from the sketch origin."""
        class _Q:
            def __init__(self, v): self.magnitude = v
            def __float__(self): return self.magnitude

        class _Pt:
            def __init__(self, x, y):
                self.x, self.y = _Q(x), _Q(y)

        class _Ellipse:
            def __init__(self):
                self.center = _Pt(0.0, cy)
                self.semi_major = _Q(0.012)
                self.semi_minor = _Q(0.004)
                self.angle_rad = 0.0

        class _Sketch:
            def __init__(self):
                self._ellipses = {'e': _Ellipse()}

        part = _MockPart()
        part._feature_index['sk_vane'] = _MockNode(
            name='sk_vane', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.00762),
                    'sketch': _Sketch()})
        part.add('Vane1', 'extrude', {
            'depth_si': 0.01778, 'direction': '+Z', 'sketch': 'sk_vane'})
        return part

    def test_the_top_sits_over_the_ellipse_and_not_over_the_origin(self):
        attrs = expected_attrs(_MockNamedFace('Vane1.top'), self._vane_part())
        assert attrs['kind'] == 'plane'
        assert attrs['point'] == pytest.approx((0.0, 40.0, 7.62 + 17.78))

    def test_the_bottom_does_too(self):
        attrs = expected_attrs(_MockNamedFace('Vane1.bottom'),
                               self._vane_part())
        assert attrs['point'] == pytest.approx((0.0, 40.0, 7.62))

    def test_an_ellipse_on_the_origin_is_unchanged(self):
        """The fix must not move a profile that was already right — most
        shipped profiles are centred, which is why this went unnoticed.
        """
        attrs = expected_attrs(_MockNamedFace('Vane1.top'),
                               self._vane_part(cy=0.0))
        assert attrs['point'] == pytest.approx((0.0, 0.0, 7.62 + 17.78))


# ── Revolve-hosted through-cuts ───────────────────────────────────────────────


def _revolved_disc(*, hole_station_mm, hole_r_mm, hole_depth_mm,
                   disc_or_mm=50.0, disc_thk_mm=10.0, hub_or_mm=0.0,
                   hub_back_mm=0.0, name='Hole'):
    """A revolved disc (optional hub) with one circular cut from the top.

    Profile is XZ about +Z, the same arrangement every shipped revolve
    uses. The hole is sketched on the disc face at ``hole_station_mm``
    from the axis and cut ``-Z`` by ``hole_depth_mm``.
    """
    part = Part(name='revolve_host', material=Material.steel(),
                units=UnitSystem(length=mm, angle=degree),
                registry=ColorRegistry())
    if hub_or_mm > 0.0:
        profile = [
            (0.0 * mm,        hub_back_mm * mm),
            (hub_or_mm * mm,  hub_back_mm * mm),
            (hub_or_mm * mm,  0.0 * mm),
            (disc_or_mm * mm, 0.0 * mm),
            (disc_or_mm * mm, disc_thk_mm * mm),
            (0.0 * mm,        disc_thk_mm * mm),
        ]
    else:
        profile = [
            (0.0 * mm,        0.0 * mm),
            (disc_or_mm * mm, 0.0 * mm),
            (disc_or_mm * mm, disc_thk_mm * mm),
            (0.0 * mm,        disc_thk_mm * mm),
        ]

    @part.sketch(part.XZ_plane, name='body_sk')
    def body_sk(sk):
        sk.polyline(profile, name='body')
        return sk

    part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree, name='Disc')
    top = part.offset_plane(part.XY_plane, offset=disc_thk_mm * mm)

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(hole_station_mm * mm, 0.0 * mm),
                  hole_r_mm * mm, name='h')
        return sk

    part.cut_extrude(hole_sk, depth=hole_depth_mm * mm, direction='-Z',
                     name=name)
    return part


def _bottom(part, identifier):
    return expected_attrs(_MockNamedFace(identifier), part)


class TestRevolveHostedThroughCut:
    """The 18 remaining phantoms: a cut through a revolved host.

    Measured on the B16.5 flanges before this was written: a bolt hole
    at r = 95.25 mm sees disc material ``z = 0…22.288`` only — the hub
    that makes the part 39.7 mm deep sits at r = 78.6 mm and is not
    under the hole. Evaluating the profile at the cut's radius is what
    sees that; a part-level or same-plane span does not.
    """

    def test_a_through_hole_in_a_revolved_disc_has_no_floor(self):
        part = _revolved_disc(hole_station_mm=20.0, hole_r_mm=3.0,
                              hole_depth_mm=10.0)
        assert _bottom(part, 'Hole.bottom')['kind'] == 'nonexistent'

    def test_an_over_piercing_hole_has_no_floor_either(self):
        """The flange bolt-hole case: depth > disc thickness."""
        part = _revolved_disc(hole_station_mm=20.0, hole_r_mm=3.0,
                              hole_depth_mm=12.54)
        assert _bottom(part, 'Hole.bottom')['kind'] == 'nonexistent'

    def test_a_blind_hole_keeps_its_floor(self):
        part = _revolved_disc(hole_station_mm=20.0, hole_r_mm=3.0,
                              hole_depth_mm=4.0)
        attrs = _bottom(part, 'Hole.bottom')
        assert attrs['kind'] == 'plane'
        assert attrs.get('cut_floor') is True

    def test_a_bore_on_the_axis_is_evaluated_at_its_own_radius(self):
        """A centred bore's station is 0, which is degenerate. The
        radius that matters is the hole's."""
        part = _revolved_disc(hole_station_mm=0.0, hole_r_mm=8.0,
                              hole_depth_mm=10.0)
        assert _bottom(part, 'Hole.bottom')['kind'] == 'nonexistent'

    def test_a_disc_hole_does_not_see_the_hub_thickness(self):
        """The measurement that disqualified a part-level reach test:
        the hole is through the disc and the hub is thicker, elsewhere."""
        part = _revolved_disc(
            hole_station_mm=35.0, hole_r_mm=3.0, hole_depth_mm=12.0,
            disc_or_mm=50.0, disc_thk_mm=10.0,
            hub_or_mm=20.0, hub_back_mm=-15.0)
        assert _bottom(part, 'Hole.bottom')['kind'] == 'nonexistent'

    def test_a_cut_that_only_covers_the_disc_leaves_a_hub_floor(self):
        """Same stepped profile, hole at the hub radius: 10 mm does not
        cover the hub's 25 mm, so the floor is real."""
        part = _revolved_disc(
            hole_station_mm=10.0, hole_r_mm=3.0, hole_depth_mm=10.0,
            disc_or_mm=50.0, disc_thk_mm=10.0,
            hub_or_mm=20.0, hub_back_mm=-15.0)
        attrs = _bottom(part, 'Hole.bottom')
        assert attrs['kind'] == 'plane'
        assert attrs.get('cut_floor') is True

    def test_a_prior_extrude_is_not_decided_from_the_revolve(self):
        """Mixed hosts are the HingeBore failure mode. Depth equality
        already handles an extrude of matching depth; anything else
        stays a predicted floor rather than being guessed from the
        revolve alone."""
        part = _revolved_disc(hole_station_mm=20.0, hole_r_mm=3.0,
                              hole_depth_mm=10.0)
        # Splice an extrude in *before* the cut, the way a fused boss
        # would land in the feature list.
        extrude = FeatureNode(
            name='Boss', kind='extrude',
            params={'depth_si': 0.004, 'direction': '+Z', 'sketch': 'x'})
        cut = part._feature_index['Hole']
        idx = part._features.index(cut)
        part._features.insert(idx, extrude)
        part._feature_index['Boss'] = extrude
        attrs = _bottom(part, 'Hole.bottom')
        assert attrs['kind'] == 'plane'

    def test_the_shipped_flange_bolt_and_bore_are_through(self):
        """The 9 + 9 the baseline pins. Pattern instances inherit the
        seed's ``nonexistent``; the radial station is the same."""
        part = Part(name='b165', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())
        part.flange(nps=4, pressure_class=150, face_type='RF', name='Flange')
        for identifier in (
            'Flange_bore.bottom',
            'Flange_bolt_seed.bottom',
            'Flange_bolt_pattern.instance_1.Flange_bolt_seed.bottom',
        ):
            assert _bottom(part, identifier)['kind'] == 'nonexistent', identifier

    def test_a_bolt_hole_that_nicks_the_raised_face_is_still_through(self):
        """Class 150 RTJ: the bolt footprint's inner edge is 0.6 mm
        inside the raised portion. That material sits *above* the
        disc the cut starts from and is not on the cut's path.
        Unioning it into the host span without clipping to the cut
        direction keeps a phantom floor."""
        part = Part(name='rtj150', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())
        part.flange(nps=4, pressure_class=150, face_type='RTJ',
                    name='RTJFlange')
        assert _bottom(part, 'RTJFlange_bolt_seed.bottom')['kind'] == 'nonexistent'
        assert _bottom(part, 'RTJFlange_bore.bottom')['kind'] == 'nonexistent'

    def test_a_hollow_cut_revolve_is_not_a_host(self):
        """``cut_revolve`` is kind ``revolve`` with ``hollow=True``.
        The shipped RTJ flange is Class 300 — the groove does not
        meet the bolt holes, so this pins the skip, not a miss."""
        part = Part(name='rtj', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())
        part.flange(nps=4, pressure_class=300, face_type='RTJ',
                    name='RTJFlange')
        groove = part._feature_index['RTJFlange_groove']
        assert groove.kind == 'revolve'
        assert groove.params.get('hollow') is True
        assert _bottom(part, 'RTJFlange_bolt_seed.bottom')['kind'] == 'nonexistent'
        assert _bottom(part, 'RTJFlange_bore.bottom')['kind'] == 'nonexistent'


# ── Symmetric through-cuts ────────────────────────────────────────────────────


def _slotted_slab(*, thick_mm=10.0, cut_depth_mm=12.0, reach_mm=20.0,
                  hole_r_mm=3.0, hole_x_mm=None, name='Hole'):
    """A YZ-plane slab extruded +X, punched by a symmetric XZ-plane hole.

    The slab's thickness along the cut is ``thick_mm`` (the profile's
    Y-width), not the extrude depth. A symmetric cut of ``cut_depth_mm``
    is through when that is at least ``thick_mm``.
    """
    part = Part(name='sym_slab', material=Material.steel(),
                units=UnitSystem(length=mm, angle=degree),
                registry=ColorRegistry())
    half = 0.5 * thick_mm
    if hole_x_mm is None:
        hole_x_mm = 0.5 * reach_mm

    @part.sketch(part.YZ_plane, name='slab_sk')
    def slab_sk(sk):
        sk.polyline([
            ((-half) * mm, 0.0 * mm),
            (half * mm,    0.0 * mm),
            (half * mm,    30.0 * mm),
            ((-half) * mm, 30.0 * mm),
        ], name='slab')
        return sk

    part.extrude(slab_sk, depth=reach_mm * mm, name='Slab')

    @part.sketch(part.XZ_plane, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(hole_x_mm * mm, 15.0 * mm),
                  hole_r_mm * mm, name='h')
        return sk

    part.cut_extrude(hole_sk, depth=cut_depth_mm * mm, symmetric=True,
                     name=name)
    return part


class TestSymmetricThroughCut:
    """The remaining through-cut phantom class after #468: a symmetric
    cut through an extrude host.

    Measured on the shipped examples: of the 40 plane-phantoms left
    after the revolve-at-radius test, exactly one is a cut floor —
    ``coffee_mug``'s ``FingerHole``. The other 39 are fusion-consumed
    extrude bottoms, a different defect. HingeBore is not symmetric
    and must stay a predicted floor.
    """

    def test_a_symmetric_through_hole_has_no_floor(self):
        part = _slotted_slab(thick_mm=10.0, cut_depth_mm=12.0)
        assert _bottom(part, 'Hole.bottom')['kind'] == 'nonexistent'

    def test_a_symmetric_blind_hole_keeps_its_floor(self):
        """8 mm centred on a 10 mm slab does not break out."""
        part = _slotted_slab(thick_mm=10.0, cut_depth_mm=8.0)
        attrs = _bottom(part, 'Hole.bottom')
        assert attrs['kind'] == 'plane'
        assert attrs.get('cut_floor') is True
        # Far cap is half the depth along the cut, not the whole
        # depth. The XZ sketch's default '-Z' is perpendicular to
        # the plane normal, so the prism falls back to +Y and the
        # floor sits at y = +4 mm.
        assert attrs['point'][1] == pytest.approx(4.0)

    def test_a_revolve_that_misses_the_footprint_is_not_a_host(self):
        """FingerHole's shape: the mug body sits inward of the hole.
        A revolve whose box does not meet the cut is not mixed."""
        part = _slotted_slab(thick_mm=10.0, cut_depth_mm=12.0,
                             hole_x_mm=15.0, reach_mm=20.0)

        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([
                (0.0 * mm,  0.0 * mm),
                (4.0 * mm,  0.0 * mm),
                (4.0 * mm,  30.0 * mm),
                (0.0 * mm,  30.0 * mm),
            ], name='body')
            return sk

        revolve = part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree,
                               name='Hub')
        # The revolve was just appended; move it before the cut so the
        # through-test sees it as a prior host.
        cut = part._feature_index['Hole']
        part._features.remove(revolve)
        part._features.insert(part._features.index(cut), revolve)
        assert _bottom(part, 'Hole.bottom')['kind'] == 'nonexistent'

    def test_an_overlapping_revolve_is_refused(self):
        """Mixed host: the revolve's box meets the cut. Do not guess."""
        part = _slotted_slab(thick_mm=10.0, cut_depth_mm=12.0,
                             hole_x_mm=10.0, reach_mm=20.0)

        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([
                (0.0 * mm,  0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 30.0 * mm),
                (0.0 * mm,  30.0 * mm),
            ], name='body')
            return sk

        revolve = part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree,
                               name='Hub')
        cut = part._feature_index['Hole']
        part._features.remove(revolve)
        part._features.insert(part._features.index(cut), revolve)
        attrs = _bottom(part, 'Hole.bottom')
        assert attrs['kind'] == 'plane'
        assert attrs.get('cut_floor') is True

    def test_the_shipped_finger_hole_is_through(self):
        source = (Path(__file__).parent.parent / 'examples'
                  / 'coffee_mug.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        assert _bottom(part, 'FingerHole.bottom')['kind'] == 'nonexistent'

    def test_hingebore_still_has_its_floor(self):
        """The five floors same-plane span union destroyed. Not
        symmetric, so this branch never runs; the assertion is that
        nothing else here reclassified them."""
        source = (Path(__file__).parent.parent / 'examples'
                  / 'starfighter_wing.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        attrs = _bottom(part, 'HingeBore.bottom')
        assert attrs['kind'] == 'plane'
        assert attrs.get('cut_floor') is True


class TestSymmetricSpanIsNotDepthEquality:
    """Equal depth is a one-sided shortcut. A symmetric cut of the
    same depth is through only when the sketch plane is the host's
    midplane, so the span checks have to run.
    """

    def test_equal_depth_keeps_the_floor_at_half(self):
        """Host extruded +Z from XY, depth 10. A symmetric cut on
        the same plane, depth 10, direction +Z, removes z ∈ [−5, 5].
        The far cap stays at z = 5. Depth equality used to call
        ``.bottom`` nonexistent."""
        part = Part(name='sym_equal', material=Material.steel(),
                    units=UnitSystem(length=mm, angle=degree),
                    registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='host_sk')
        def host_sk(sk):
            sk.polyline([
                (-15.0 * mm, -15.0 * mm),
                (15.0 * mm, -15.0 * mm),
                (15.0 * mm, 15.0 * mm),
                (-15.0 * mm, 15.0 * mm),
            ], name='host')
            return sk

        part.extrude(host_sk, depth=10.0 * mm, direction='+Z', name='Host')

        @part.sketch(part.XY_plane, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm), 3.0 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=10.0 * mm, direction='+Z',
                         symmetric=True, name='Hole')
        attrs = _bottom(part, 'Hole.bottom')
        assert attrs['kind'] == 'plane'
        assert attrs.get('cut_floor') is True
        assert attrs['point'][2] == pytest.approx(5.0)

    def test_a_symmetric_axial_cut_through_a_revolve_has_no_floor(self):
        """The disc occupies z ∈ [−8, 0]. A one-sided +Z prism of
        depth 20 never enters it. The symmetric span ±10 does, and
        covers it, so ``.bottom`` does not exist."""
        part = Part(name='sym_revolve', material=Material.steel(),
                    units=UnitSystem(length=mm, angle=degree),
                    registry=ColorRegistry())

        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([
                (0.0 * mm, -8.0 * mm),
                (20.0 * mm, -8.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (0.0 * mm, 0.0 * mm),
            ], name='body')
            return sk

        part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree,
                     name='Disc')

        @part.sketch(part.XY_plane, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm), 4.0 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=20.0 * mm, direction='+Z',
                         symmetric=True, name='Hole')
        assert _bottom(part, 'Hole.bottom')['kind'] == 'nonexistent'

    def test_the_same_revolve_keeps_a_floor_when_the_cut_is_one_sided(self):
        """Control for the span change. ``[0, depth]`` along +Z is
        air; the disc below the plane is not on that path."""
        part = Part(name='onesided_revolve', material=Material.steel(),
                    units=UnitSystem(length=mm, angle=degree),
                    registry=ColorRegistry())

        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([
                (0.0 * mm, -8.0 * mm),
                (20.0 * mm, -8.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (0.0 * mm, 0.0 * mm),
            ], name='body')
            return sk

        part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree,
                     name='Disc')

        @part.sketch(part.XY_plane, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0.0 * mm, 0.0 * mm), 4.0 * mm, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=20.0 * mm, direction='+Z',
                         name='Hole')
        attrs = _bottom(part, 'Hole.bottom')
        assert attrs['kind'] == 'plane'
        assert attrs.get('cut_floor') is True


class TestHollowSweepOvershoot:
    """``cut_sweep`` is kind ``sweep`` with ``hollow=True``.

    A tool authored to overshoot both ends of a coaxial sweep stack
    leaves its caps in air. Predicting a plane there was the
    ``FullBore.bottom`` outbid phantom.
    """

    def test_the_shipped_fullbore_start_cap_is_in_air(self):
        source = (Path(__file__).parent.parent / 'examples'
                  / 'pipe_reducer.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        attrs = _bottom(part, 'FullBore.bottom')
        assert attrs['kind'] == 'nonexistent'
        assert 'through-bore' in attrs['reason']
        top = expected_attrs(_MockNamedFace('FullBore.top'), part)
        assert top['kind'] == 'nonexistent'

    def test_the_solid_stub_caps_are_still_planes(self):
        source = (Path(__file__).parent.parent / 'examples'
                  / 'pipe_reducer.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        assert _bottom(part, 'LargeStub.bottom')['kind'] == 'plane'
        assert expected_attrs(
            _MockNamedFace('SmallStub.top'), part)['kind'] == 'plane'

    def test_a_flush_hollow_sweep_keeps_its_predicted_plane(self):
        """Starting on the first stub is a same-plane outbid, not
        an overshoot. The tree cannot call that cap gone."""
        part = Part(name='flush', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())
        from kenforma.units import inch

        @part.sketch(part.XY_plane, name='od')
        def od(sk):
            sk.circle(sk.point(0 * inch, 0 * inch), 1 * inch, name='c')
            return sk

        @part.sketch(part.XY_plane, name='od2')
        def od2(sk):
            sk.circle(sk.point(0 * inch, 0 * inch), 1 * inch, name='c')
            return sk

        part.sweep(od, od2, length=2 * inch, name='Tube')

        @part.sketch(part.XY_plane, name='id')
        def inner(sk):
            sk.circle(sk.point(0 * inch, 0 * inch), 0.8 * inch, name='c')
            return sk

        @part.sketch(part.XY_plane, name='id2')
        def inner2(sk):
            sk.circle(sk.point(0 * inch, 0 * inch), 0.8 * inch, name='c')
            return sk

        part.cut_sweep(inner, inner2, length=2 * inch, name='Bore')
        assert _bottom(part, 'Bore.bottom')['kind'] == 'plane'

    def test_a_mixed_host_is_refused(self):
        """A prior extrude is the HingeBore lesson. Do not guess."""
        part = Part(name='mixed', units=UnitSystem(length=mm, angle=degree),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='block')
        def block(sk):
            sk.polyline([(-10 * mm, -10 * mm), (10 * mm, -10 * mm),
                         (10 * mm, 10 * mm), (-10 * mm, 10 * mm)], name='o')
            return sk

        part.extrude(block, depth=20 * mm, name='Block')

        @part.sketch(part.XY_plane, name='od')
        def od(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 5 * mm, name='c')
            return sk

        @part.sketch(part.XY_plane, name='od2')
        def od2(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 5 * mm, name='c')
            return sk

        part.sweep(od, od2, length=10 * mm, name='Stub')

        @part.sketch(part.XY_plane, name='id')
        def inner(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 3 * mm, name='c')
            return sk

        @part.sketch(part.XY_plane, name='id2')
        def inner2(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 3 * mm, name='c')
            return sk

        from kenforma.units import mm as mm_u
        part.cut_sweep(inner, inner2, length=12 * mm_u,
                       z_offset=-1 * mm_u, name='Bore')
        assert _bottom(part, 'Bore.bottom')['kind'] == 'plane'


class TestSameSideMergePartner:
    """Volute ScrollBody / FrontRing at z = 0."""

    def test_scroll_and_front_ring_name_each_other(self):
        source = (Path(__file__).parent.parent / 'examples'
                  / 'volute_casing.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        scroll = expected_attrs(_MockNamedFace('ScrollBody.bottom'), part)
        ring = expected_attrs(_MockNamedFace('FrontRing.bottom'), part)
        assert scroll.get('same_side_partner') == 'FrontRing.bottom'
        assert ring.get('same_side_partner') == 'ScrollBody.bottom'
        assert scroll.get('alongside') is True
        assert ring.get('alongside') is True

    def test_inlet_eye_is_not_a_partner(self):
        """r = 28 mm sits in the ring's hole. No overlap."""
        source = (Path(__file__).parent.parent / 'examples'
                  / 'volute_casing.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        # InletEye.bottom is REMOVED; expected_attrs still answers.
        eye = expected_attrs(_MockNamedFace('InletEye.bottom'), part)
        assert eye.get('same_side_partner') is None


# ── expected_attrs for loft ───────────────────────────────────────────────────


def _loft_face(part, identifier):
    return expected_attrs(_MockNamedFace(identifier), part)


def _line_arc_hub_for_expected():
    """Closed line+arc hub used by TestLineArcRevolvePrediction."""
    part = Part(name='h', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())
    rc = 58.25
    cz = -32.0 + rc

    @part.sketch(part.XZ_plane, name='hub_profile')
    def hub_profile(sk):
        cx = 70.0
        a0 = math.degrees(math.atan2(0.0 - cz, 18.0 - cx)) % 360.0
        p0 = sk.point(10 * mm, 0 * mm, name='P0')
        p1 = sk.point(18 * mm, 0 * mm, name='P1')
        p2 = sk.point(70 * mm, -32 * mm, name='P2')
        p3 = sk.point(70 * mm, -40 * mm, name='P3')
        p4 = sk.point(10 * mm, -40 * mm, name='P4')
        c = sk.point(cx * mm, cz * mm, name='C')
        sk.line(p0, p1, name='L0')
        sk.arc(c, rc * mm, a0 * degree, (270.0 - a0) * degree, name='A')
        sk.line(p2, p3, name='L2')
        sk.line(p3, p4, name='L3')
        sk.line(p4, p0, name='L4')
        return sk
    part.revolve(hub_profile, axis=part.axis.Z, angle=360 * degree,
                 name='Hub')
    return part, next(n for n in part._features if n.name == 'Hub')


def _curve_section_loft() -> Part:
    """Two closed ``curve_points`` sections on offset YZ planes."""
    part = Part(name='vane', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    def _oval(a, b, y0, z0, n=32):
        pts = []
        for k in range(n):
            th = 2.0 * math.pi * k / n
            pts.append(((y0 + a * math.cos(th)) * mm,
                        (z0 + b * math.sin(th)) * mm))
        return pts

    hp = part.offset_plane(part.YZ_plane, offset=17 * mm, name='sh')
    tp = part.offset_plane(part.YZ_plane, offset=66 * mm, name='st')
    h = part.sketch(hp, name='vh')(
        lambda sk: (sk.curve_points(_oval(10.0, 3.0, 0.0, -3.0),
                                    closed=True, name='a'), sk)[1])
    t = part.sketch(tp, name='vt')(
        lambda sk: (sk.curve_points(_oval(13.0, 2.4, 18.0, -24.0),
                                    closed=True, name='b'), sk)[1])
    part.loft(h, t, name='Blade')
    return part


def _concentric_circle_loft() -> Part:
    """1 in → 0.5 in over 2 in, both centres on the origin."""
    from kenforma.units import inch

    part = Part(name='concentric_loft', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='large')
    def large(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=1 * inch, name='outer')
        return sk

    top = part.offset_plane(part.XY_plane, offset=2 * inch)

    @part.sketch(top, name='small')
    def small(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.5 * inch, name='outer')
        return sk

    part.loft(large, small, name='Reducer')
    return part


def _eccentric_circle_loft() -> Part:
    """Flush-wall eccentric: small centre offset by R − r."""
    from kenforma.units import inch

    part = Part(name='eccentric_loft', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='large')
    def large(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=1 * inch, name='outer')
        return sk

    top = part.offset_plane(part.XY_plane, offset=2 * inch)

    @part.sketch(top, name='small')
    def small(sk):
        o = sk.point(0.5 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.5 * inch, name='outer')
        return sk

    part.loft(large, small, name='Reducer')
    return part


def _polygon_loft() -> Part:
    """Square tapering to a smaller square — four planar sides."""
    from kenforma.units import inch

    part = Part(name='polygon_loft', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='inlet')
    def inlet(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    top = part.offset_plane(part.XY_plane, offset=1 * inch)

    @part.sketch(top, name='outlet')
    def outlet(sk):
        sk.polyline([(0.25 * inch, 0.25 * inch), (1.75 * inch, 0.25 * inch),
                     (1.75 * inch, 1.75 * inch), (0.25 * inch, 1.75 * inch)])
        return sk

    part.loft(inlet, outlet, name='Duct')
    return part


class TestExpectedLoft:
    """Loft names used to return ``no derivation for feature kind 'loft'``.

    ``.start`` / ``.end`` are the section planes. A coaxial two-circle
    loft's ``.lateral`` is the frustum; an eccentric circle loft stays
    ``unknown`` there so we do not invent a cone. Matching-count
    polygon edges that stay coplanar become ``.side_N`` planes.
    Plane-phantom 0 is untouched: this path does not invent planes for
    names that already predict a plane, and match.py's plane gate is
    unchanged.
    """

    def test_concentric_start_is_the_first_section_plane(self):
        attrs = _loft_face(_concentric_circle_loft(), 'Reducer.start')
        assert attrs['kind'] == 'plane'
        assert attrs['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert attrs['normal'][2] == pytest.approx(-1.0, abs=1e-6)
        assert attrs['outer_radius'] == pytest.approx(25.4, abs=1e-6)

    def test_concentric_end_is_the_last_section_plane(self):
        attrs = _loft_face(_concentric_circle_loft(), 'Reducer.end')
        assert attrs['kind'] == 'plane'
        assert attrs['point'][2] == pytest.approx(50.8, abs=1e-6)
        assert attrs['normal'][2] == pytest.approx(1.0, abs=1e-6)
        assert attrs['outer_radius'] == pytest.approx(12.7, abs=1e-6)

    def test_concentric_lateral_is_the_frustum_cone(self):
        attrs = _loft_face(_concentric_circle_loft(), 'Reducer.lateral')
        assert attrs['kind'] == 'cone'
        assert attrs['apex'][0] == pytest.approx(0.0, abs=1e-6)
        assert attrs['apex'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['apex'][2] == pytest.approx(101.6, abs=1e-6)
        assert abs(attrs['half_angle']) == pytest.approx(
            math.atan(12.7 / 50.8), abs=1e-6)

    def test_equal_radius_coaxial_loft_is_a_cylinder(self):
        from kenforma.units import inch

        part = Part(name='tube_loft', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        top = part.offset_plane(part.XY_plane, offset=2 * inch)

        @part.sketch(top, name='b')
        def b(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        part.loft(a, b, name='Tube')
        attrs = _loft_face(part, 'Tube.lateral')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(25.4, abs=1e-6)

    def test_eccentric_caps_still_bind_as_planes(self):
        part = _eccentric_circle_loft()
        start = _loft_face(part, 'Reducer.start')
        end = _loft_face(part, 'Reducer.end')
        assert start['kind'] == 'plane'
        assert end['kind'] == 'plane'
        assert start['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert end['point'][0] == pytest.approx(12.7, abs=1e-6)
        assert start['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert end['point'][2] == pytest.approx(50.8, abs=1e-6)

    def test_eccentric_lateral_does_not_invent_a_cone(self):
        attrs = _loft_face(_eccentric_circle_loft(), 'Reducer.lateral')
        assert attrs['kind'] == 'unknown'
        assert 'eccentric' in attrs['reason']

    def test_shipped_eccentric_reducer_matches_the_probe(self):
        source = (Path(__file__).parent.parent / 'examples'
                  / 'eccentric_reducer.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        assert _loft_face(part, 'Reducer.start')['kind'] == 'plane'
        assert _loft_face(part, 'Reducer.end')['kind'] == 'plane'
        assert _loft_face(part, 'Reducer.lateral')['kind'] == 'unknown'

    def test_polygon_sides_are_planes(self):
        part = _polygon_loft()
        for i in range(4):
            attrs = _loft_face(part, f'Duct.side_{i}')
            assert attrs['kind'] == 'plane', (i, attrs)

    def test_polygon_caps_are_the_section_planes(self):
        part = _polygon_loft()
        start = _loft_face(part, 'Duct.start')
        end = _loft_face(part, 'Duct.end')
        assert start['kind'] == 'plane'
        assert end['kind'] == 'plane'
        assert start['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert end['point'][2] == pytest.approx(25.4, abs=1e-6)
        assert 'outer_radius' not in start
        assert 'outer_radius' not in end

    def test_a_three_section_loft_keeps_laterals_unknown(self):
        from kenforma.units import inch

        part = Part(name='tri_loft', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        mid = part.offset_plane(part.XY_plane, offset=1 * inch)

        @part.sketch(mid, name='b')
        def b(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.75 * inch, name='outer')
            return sk

        top = part.offset_plane(part.XY_plane, offset=2 * inch)

        @part.sketch(top, name='c')
        def c(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.5 * inch, name='outer')
            return sk

        part.loft(a, b, c, name='Stack')
        assert _loft_face(part, 'Stack.start')['kind'] == 'plane'
        assert _loft_face(part, 'Stack.end')['kind'] == 'plane'
        assert _loft_face(part, 'Stack.lateral')['kind'] == 'unknown'

    def test_unknown_suffix_is_unknown(self):
        attrs = _loft_face(_concentric_circle_loft(), 'Reducer.wall')
        assert attrs['kind'] == 'unknown'
        assert 'suffix' in attrs['reason']

    def test_loft_kind_is_not_a_generic_unknown(self):
        attrs = _loft_face(_concentric_circle_loft(), 'Reducer.start')
        assert 'no derivation for feature kind' not in attrs.get('reason', '')

    def test_a_loft_cone_is_not_a_plane(self):
        from kenforma.geometry.step_import import _attrs_same_surface

        cone = _loft_face(_concentric_circle_loft(), 'Reducer.lateral')
        plane = _loft_face(_concentric_circle_loft(), 'Reducer.start')
        assert cone['kind'] == 'cone'
        assert plane['kind'] == 'plane'
        assert not _attrs_same_surface(cone, plane)

    def test_a_loft_plane_cap_never_scores_against_a_non_plane_face(self):
        # Behavioural pin (#4224 Drawings FU3): the loft branch predicts a
        # plane cap and a cone lateral, and the matcher's plane gate
        # refuses every non-plane OCC face for the cap.
        from kenforma.drawing.binding.match import score_match

        part = _concentric_circle_loft()
        plane = _loft_face(part, 'Reducer.start')
        cone = _loft_face(part, 'Reducer.lateral')
        assert (plane['kind'], cone['kind']) == ('plane', 'cone')
        assert math.isfinite(score_match(plane, dict(plane)))
        for kind in ('cone', 'cylinder', 'sphere', 'torus', 'other',
                     'bspline_surface'):
            assert score_match(plane, {**cone, 'kind': kind}) == float('inf')

    def test_two_closed_curve_sections_predict_a_loft(self):
        part = _curve_section_loft()
        attrs = _loft_face(part, 'Blade.lateral')
        assert attrs['kind'] == 'loft'
        assert len(attrs['sections']) == 2
        assert attrs['sections'][0]['axis'] == pytest.approx(
            (1.0, 0.0, 0.0), abs=1e-9)
        assert attrs['start'] == pytest.approx(
            attrs['sections'][0]['center'], abs=1e-9)
        assert attrs['end'] == pytest.approx(
            attrs['sections'][1]['center'], abs=1e-9)

    def test_patterned_curve_loft_discs_move_with_the_instance(self):
        part = _curve_section_loft()
        blade = next(n for n in part._features if n.name == 'Blade')
        part.pattern_circular(blade, axis=part.axis.Z, count=2,
                              angle=360 * degree, name='Blades')
        seed = _loft_face(part, 'Blade.lateral')
        inst = _loft_face(part, 'Blades.instance_1.Blade.lateral')
        assert seed['kind'] == inst['kind'] == 'loft'
        seed_c = seed['sections'][0]['center']
        inst_c = inst['sections'][0]['center']
        assert inst_c == pytest.approx((-seed_c[0], -seed_c[1], seed_c[2]),
                                       abs=1e-6)
        assert inst_c != pytest.approx(seed_c, abs=1e-6)


class TestLineArcRevolvePrediction:
    """Closed line+arc revolve: torus / sphere / outermost alias."""

    def test_arc_flank_is_a_torus(self):
        part, _node = _line_arc_hub_for_expected()
        attrs = expected_attrs(part.named_face('Hub.lateral_1'), part)
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(70.0, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(58.25, abs=1e-6)

    def test_on_axis_arc_is_a_sphere(self):
        from kenforma.geometry import revolve_segments

        part = Part(name='d', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XZ_plane, name='dome')
        def dome(sk):
            c = sk.point(0 * mm, 0 * mm, name='C')
            a = sk.point(0 * mm, 0 * mm, name='A0')
            b = sk.point(20 * mm, 0 * mm, name='B')
            top = sk.point(0 * mm, 20 * mm, name='T')
            sk.line(a, b, name='L0')
            sk.arc(c, 20 * mm, 0 * degree, 90 * degree, name='A')
            sk.line(top, a, name='L1')
            return sk
        part.revolve(dome, axis=part.axis.Z, angle=360 * degree, name='D')
        node = next(n for n in part._features if n.name == 'D')
        kinds = [expected_attrs(part.named_face(f'D.lateral_{i}'), part)
                 for i, _r in revolve_segments(node, part)]
        assert any(a['kind'] == 'sphere'
                   and a['radius'] == pytest.approx(20.0, abs=1e-6)
                   for a in kinds)


# ── expected_attrs for spine sweep ────────────────────────────────────────────


def _sweep_face(part, identifier):
    return expected_attrs(_MockNamedFace(identifier), part)


def _elbow_sweep() -> Part:
    """90° pipe: 0.25 in tube along a 1 in XY arc. Same seed as #667."""
    from kenforma.units import inch

    part = Part(name='elbow_bind', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(o, radius=1 * inch, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        o = sk.point(1 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Elbow')
    return part


def _line_spine_tube() -> Part:
    """Constant-section pipe along a 2 in +Z line on XZ."""
    from kenforma.units import inch

    part = Part(name='line_spine', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XZ_plane, name='path')
    def path(sk):
        a = sk.point(0 * inch, 0 * inch, name='a')
        b = sk.point(0 * inch, 2 * inch, name='b')
        sk.line(a, b, name='spine')
        return sk

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Tube')
    return part


def _line_chain_bend() -> Part:
    """Two-segment XY elbow: (0,0)→(1,0)→(1,1) in, 0.25 in tube."""
    from kenforma.units import inch

    part = Part(name='chain_spine', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * inch, 0 * inch, name='a')
        b = sk.point(1 * inch, 0 * inch, name='b')
        c = sk.point(1 * inch, 1 * inch, name='c')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
        return sk

    @part.sketch(part.YZ_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Bend')
    return part


def _tapered_line_chain() -> Part:
    """Two-segment XY elbow: (0,0)→(1,0)→(1,1) in, 0.25→0.125 in taper."""
    from kenforma.units import inch

    part = Part(name='tapered_chain', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * inch, 0 * inch, name='a')
        b = sk.point(1 * inch, 0 * inch, name='b')
        c = sk.point(1 * inch, 1 * inch, name='c')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
        return sk

    @part.sketch(part.YZ_plane, name='start')
    def start(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    @part.sketch(part.YZ_plane, name='end')
    def end(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.125 * inch, name='pipe')
        return sk

    part.sweep(start, end, spine=path, name='TaperBend')
    return part


def _polyline_chain_bend() -> Part:
    """Same elbow as ``_line_chain_bend``, one ``sk.polyline``."""
    from kenforma.units import inch

    part = Part(name='polyline_spine', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        sk.polyline([(0 * inch, 0 * inch),
                     (1 * inch, 0 * inch),
                     (1 * inch, 1 * inch)], name='spine')
        return sk

    @part.sketch(part.YZ_plane, name='profile')
    def profile(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Bend')
    return part


def _tapered_polyline_chain() -> Part:
    """Same taper as ``_tapered_line_chain``, one ``sk.polyline``."""
    from kenforma.units import inch

    part = Part(name='tapered_polyline', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        sk.polyline([(0 * inch, 0 * inch),
                     (1 * inch, 0 * inch),
                     (1 * inch, 1 * inch)], name='spine')
        return sk

    @part.sketch(part.YZ_plane, name='start')
    def start(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    @part.sketch(part.YZ_plane, name='end')
    def end(sk):
        o = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.125 * inch, name='pipe')
        return sk

    part.sweep(start, end, spine=path, name='TaperBend')
    return part


def _tapered_arc_sweep() -> Part:
    """Arc spine with unequal end radii — not a torus."""
    from kenforma.units import inch

    part = Part(name='tapered_elbow', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(o, radius=1 * inch, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='start')
    def start(sk):
        o = sk.point(1 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    @part.sketch(part.YZ_plane, name='end')
    def end(sk):
        o = sk.point(1 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.125 * inch, name='pipe')
        return sk

    part.sweep(start, end, spine=path, name='Taper')
    return part


class TestExpectedSpineSweep:
    """Spine sweeps used to return unknown (missing ``length_si``).

    Caps sit at the path ends. A constant-radius arc is a torus; a
    single line is a cylinder or cone. A taper along an arc is a
    ``canal`` on ``.lateral`` — not a torus. An open line-chain
    still predicts those path-end caps; a constant-section
    ``.lateral`` is the several cylinders (one name). A taper along
    the chain is the several cones (radius interpolated by path
    length), not one frustum. An open polyline of three or more
    stations is that same chain under one ``sk.polyline``.
    Plane-phantom 0 is untouched: this path does not emit a plane
    for ``.lateral``, and match.py's plane gate is unchanged.
    """

    def test_elbow_bottom_is_the_start_cap(self):
        attrs = _sweep_face(_elbow_sweep(), 'Elbow.bottom')
        assert attrs['kind'] == 'plane'
        assert attrs['point'][0] == pytest.approx(25.4, abs=1e-6)
        assert attrs['point'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert attrs['normal'][1] == pytest.approx(-1.0, abs=1e-6)
        assert attrs['outer_radius'] == pytest.approx(6.35, abs=1e-6)

    def test_elbow_top_is_the_end_cap(self):
        attrs = _sweep_face(_elbow_sweep(), 'Elbow.top')
        assert attrs['kind'] == 'plane'
        assert attrs['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert attrs['point'][1] == pytest.approx(25.4, abs=1e-6)
        assert attrs['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert attrs['normal'][0] == pytest.approx(-1.0, abs=1e-6)
        assert attrs['outer_radius'] == pytest.approx(6.35, abs=1e-6)

    def test_elbow_lateral_is_the_torus(self):
        attrs = _sweep_face(_elbow_sweep(), 'Elbow.lateral')
        assert attrs['kind'] == 'torus'
        assert attrs['center'][0] == pytest.approx(0.0, abs=1e-6)
        assert attrs['center'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['center'][2] == pytest.approx(0.0, abs=1e-6)
        assert abs(attrs['axis'][2]) == pytest.approx(1.0, abs=1e-6)
        assert attrs['major_radius'] == pytest.approx(25.4, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(6.35, abs=1e-6)

    def test_line_spine_caps_are_the_path_ends(self):
        part = _line_spine_tube()
        bottom = _sweep_face(part, 'Tube.bottom')
        top = _sweep_face(part, 'Tube.top')
        assert bottom['kind'] == 'plane'
        assert top['kind'] == 'plane'
        assert bottom['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert top['point'][2] == pytest.approx(50.8, abs=1e-6)
        assert bottom['normal'][2] == pytest.approx(-1.0, abs=1e-6)
        assert top['normal'][2] == pytest.approx(1.0, abs=1e-6)

    def test_line_spine_lateral_is_a_cylinder(self):
        attrs = _sweep_face(_line_spine_tube(), 'Tube.lateral')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(6.35, abs=1e-6)
        assert abs(attrs['axis'][2]) == pytest.approx(1.0, abs=1e-6)

    def test_tapered_arc_caps_still_bind_as_planes(self):
        part = _tapered_arc_sweep()
        assert _sweep_face(part, 'Taper.bottom')['kind'] == 'plane'
        assert _sweep_face(part, 'Taper.top')['kind'] == 'plane'
        assert _sweep_face(part, 'Taper.bottom')['outer_radius'] == (
            pytest.approx(6.35, abs=1e-6))
        assert _sweep_face(part, 'Taper.top')['outer_radius'] == (
            pytest.approx(3.175, abs=1e-6))

    def test_tapered_arc_lateral_is_a_canal_not_a_torus(self):
        attrs = _sweep_face(_tapered_arc_sweep(), 'Taper.lateral')
        assert attrs['kind'] == 'canal'
        assert attrs['major_radius'] == pytest.approx(25.4, abs=1e-6)
        assert attrs['minor_start'] == pytest.approx(6.35, abs=1e-6)
        assert attrs['minor_end'] == pytest.approx(3.175, abs=1e-6)
        assert abs(attrs['axis'][2]) == pytest.approx(1.0, abs=1e-6)
        assert attrs['center'][0] == pytest.approx(0.0, abs=1e-6)
        assert attrs['center'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['center'][2] == pytest.approx(0.0, abs=1e-6)
        assert attrs['sweep_angle'] == pytest.approx(math.pi / 2, abs=1e-9)
        assert attrs['start'][0] == pytest.approx(25.4, abs=1e-6)
        assert attrs['end'][1] == pytest.approx(25.4, abs=1e-6)

    def test_tapered_arc_lateral_is_not_a_plane_or_torus(self):
        from kenforma.geometry.step_import import _attrs_same_surface

        part = _tapered_arc_sweep()
        canal = _sweep_face(part, 'Taper.lateral')
        plane = _sweep_face(part, 'Taper.bottom')
        torus = _sweep_face(_elbow_sweep(), 'Elbow.lateral')
        assert canal['kind'] == 'canal'
        assert plane['kind'] == 'plane'
        assert torus['kind'] == 'torus'
        assert not _attrs_same_surface(canal, plane)
        assert not _attrs_same_surface(canal, torus)

    def test_a_line_chain_caps_are_the_path_ends(self):
        part = _line_chain_bend()
        bottom = _sweep_face(part, 'Bend.bottom')
        top = _sweep_face(part, 'Bend.top')
        assert bottom['kind'] == 'plane'
        assert top['kind'] == 'plane'
        assert bottom['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert bottom['point'][1] == pytest.approx(0.0, abs=1e-6)
        assert bottom['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert bottom['normal'][0] == pytest.approx(-1.0, abs=1e-6)
        assert top['point'][0] == pytest.approx(25.4, abs=1e-6)
        assert top['point'][1] == pytest.approx(25.4, abs=1e-6)
        assert top['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert top['normal'][1] == pytest.approx(1.0, abs=1e-6)
        assert bottom['outer_radius'] == pytest.approx(6.35, abs=1e-6)
        assert top['outer_radius'] == pytest.approx(6.35, abs=1e-6)

    def test_a_line_chain_lateral_is_the_two_cylinders(self):
        attrs = _sweep_face(_line_chain_bend(), 'Bend.lateral')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(6.35, abs=1e-6)
        assert abs(attrs['axis'][0]) == pytest.approx(1.0, abs=1e-6)
        segs = attrs['chain_segments']
        assert len(segs) == 2
        assert all(s['kind'] == 'cylinder' for s in segs)
        assert segs[0]['radius'] == pytest.approx(6.35, abs=1e-6)
        assert segs[1]['radius'] == pytest.approx(6.35, abs=1e-6)
        assert abs(segs[0]['axis'][0]) == pytest.approx(1.0, abs=1e-6)
        assert abs(segs[1]['axis'][1]) == pytest.approx(1.0, abs=1e-6)
        assert segs[0]['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert segs[1]['point'][0] == pytest.approx(25.4, abs=1e-6)
        assert segs[1]['point'][1] == pytest.approx(0.0, abs=1e-6)

    def test_a_line_chain_lateral_is_not_a_plane(self):
        from kenforma.geometry.step_import import _attrs_same_surface

        part = _line_chain_bend()
        lateral = _sweep_face(part, 'Bend.lateral')
        bottom = _sweep_face(part, 'Bend.bottom')
        assert lateral['kind'] == 'cylinder'
        assert 'chain_segments' in lateral
        assert bottom['kind'] == 'plane'
        assert not _attrs_same_surface(lateral, bottom)
        for seg in lateral['chain_segments']:
            assert seg['kind'] != 'plane'
            assert not _attrs_same_surface(seg, bottom)

    def test_a_tapered_line_chain_lateral_is_the_two_cones(self):
        attrs = _sweep_face(_tapered_line_chain(), 'TaperBend.lateral')
        assert attrs['kind'] == 'cone'
        segs = attrs['chain_segments']
        assert len(segs) == 2
        assert all(s['kind'] == 'cone' for s in segs)
        # Equal 1 in legs: mid radius is the average (4.7625 mm).
        # Same taper rate on both segments → same |half-angle|.
        assert abs(segs[0]['half_angle']) == pytest.approx(
            math.atan(0.0625), abs=1e-9)
        assert abs(segs[1]['half_angle']) == pytest.approx(
            math.atan(0.0625), abs=1e-9)
        assert segs[0]['half_angle'] < 0.0
        assert segs[1]['half_angle'] < 0.0
        assert abs(segs[0]['axis'][0]) == pytest.approx(1.0, abs=1e-6)
        assert abs(segs[1]['axis'][1]) == pytest.approx(1.0, abs=1e-6)
        # Apex of the first frustum: r=6.35 at t=0 meets the axis
        # at t = 6.35 / 0.0625 = 101.6 mm along +X.
        assert segs[0]['apex'][0] == pytest.approx(101.6, abs=1e-6)
        assert segs[0]['apex'][1] == pytest.approx(0.0, abs=1e-6)
        # Second frustum starts at r=4.7625; apex 76.2 mm along +Y
        # from the corner (25.4, 0, 0).
        assert segs[1]['apex'][0] == pytest.approx(25.4, abs=1e-6)
        assert segs[1]['apex'][1] == pytest.approx(76.2, abs=1e-6)

    def test_a_tapered_line_chain_is_not_one_frustum(self):
        attrs = _sweep_face(_tapered_line_chain(), 'TaperBend.lateral')
        segs = attrs['chain_segments']
        assert segs[0]['apex'] != segs[1]['apex']
        assert abs(sum(a * b for a, b in zip(
            segs[0]['axis'], segs[1]['axis']))) < 1e-9

    def test_a_tapered_line_chain_lateral_is_not_a_plane(self):
        from kenforma.geometry.step_import import _attrs_same_surface

        part = _tapered_line_chain()
        lateral = _sweep_face(part, 'TaperBend.lateral')
        bottom = _sweep_face(part, 'TaperBend.bottom')
        assert lateral['kind'] == 'cone'
        assert 'chain_segments' in lateral
        assert bottom['kind'] == 'plane'
        assert not _attrs_same_surface(lateral, bottom)
        for seg in lateral['chain_segments']:
            assert seg['kind'] != 'plane'
            assert not _attrs_same_surface(seg, bottom)

    def test_a_polyline_chain_caps_are_the_path_ends(self):
        part = _polyline_chain_bend()
        bottom = _sweep_face(part, 'Bend.bottom')
        top = _sweep_face(part, 'Bend.top')
        assert bottom['kind'] == 'plane'
        assert top['kind'] == 'plane'
        assert bottom['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert bottom['point'][1] == pytest.approx(0.0, abs=1e-6)
        assert bottom['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert bottom['normal'][0] == pytest.approx(-1.0, abs=1e-6)
        assert top['point'][0] == pytest.approx(25.4, abs=1e-6)
        assert top['point'][1] == pytest.approx(25.4, abs=1e-6)
        assert top['point'][2] == pytest.approx(0.0, abs=1e-6)
        assert top['normal'][1] == pytest.approx(1.0, abs=1e-6)
        assert bottom['outer_radius'] == pytest.approx(6.35, abs=1e-6)
        assert top['outer_radius'] == pytest.approx(6.35, abs=1e-6)

    def test_a_polyline_chain_lateral_is_the_two_cylinders(self):
        attrs = _sweep_face(_polyline_chain_bend(), 'Bend.lateral')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(6.35, abs=1e-6)
        assert abs(attrs['axis'][0]) == pytest.approx(1.0, abs=1e-6)
        segs = attrs['chain_segments']
        assert len(segs) == 2
        assert all(s['kind'] == 'cylinder' for s in segs)
        assert segs[0]['radius'] == pytest.approx(6.35, abs=1e-6)
        assert segs[1]['radius'] == pytest.approx(6.35, abs=1e-6)
        assert abs(segs[0]['axis'][0]) == pytest.approx(1.0, abs=1e-6)
        assert abs(segs[1]['axis'][1]) == pytest.approx(1.0, abs=1e-6)
        assert segs[0]['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert segs[1]['point'][0] == pytest.approx(25.4, abs=1e-6)
        assert segs[1]['point'][1] == pytest.approx(0.0, abs=1e-6)

    def test_a_polyline_chain_matches_the_line_chain(self):
        poly = _sweep_face(_polyline_chain_bend(), 'Bend.lateral')
        lines = _sweep_face(_line_chain_bend(), 'Bend.lateral')
        assert poly['kind'] == lines['kind'] == 'cylinder'
        assert len(poly['chain_segments']) == len(lines['chain_segments'])
        for a, b in zip(poly['chain_segments'], lines['chain_segments']):
            assert a['kind'] == b['kind']
            assert a['radius'] == pytest.approx(b['radius'], abs=1e-9)
            assert a['axis'] == pytest.approx(b['axis'], abs=1e-9)
            assert a['point'] == pytest.approx(b['point'], abs=1e-9)

    def test_a_polyline_chain_lateral_is_not_a_plane(self):
        from kenforma.geometry.step_import import _attrs_same_surface

        part = _polyline_chain_bend()
        lateral = _sweep_face(part, 'Bend.lateral')
        bottom = _sweep_face(part, 'Bend.bottom')
        assert lateral['kind'] == 'cylinder'
        assert 'chain_segments' in lateral
        assert bottom['kind'] == 'plane'
        assert not _attrs_same_surface(lateral, bottom)
        for seg in lateral['chain_segments']:
            assert seg['kind'] != 'plane'
            assert not _attrs_same_surface(seg, bottom)

    def test_a_tapered_polyline_lateral_is_the_two_cones(self):
        attrs = _sweep_face(_tapered_polyline_chain(), 'TaperBend.lateral')
        assert attrs['kind'] == 'cone'
        segs = attrs['chain_segments']
        assert len(segs) == 2
        assert all(s['kind'] == 'cone' for s in segs)
        assert abs(segs[0]['half_angle']) == pytest.approx(
            math.atan(0.0625), abs=1e-9)
        assert abs(segs[1]['half_angle']) == pytest.approx(
            math.atan(0.0625), abs=1e-9)
        assert segs[0]['half_angle'] < 0.0
        assert segs[1]['half_angle'] < 0.0
        assert abs(segs[0]['axis'][0]) == pytest.approx(1.0, abs=1e-6)
        assert abs(segs[1]['axis'][1]) == pytest.approx(1.0, abs=1e-6)
        assert segs[0]['apex'][0] == pytest.approx(101.6, abs=1e-6)
        assert segs[1]['apex'][0] == pytest.approx(25.4, abs=1e-6)
        assert segs[1]['apex'][1] == pytest.approx(76.2, abs=1e-6)

    def test_a_tapered_polyline_matches_the_line_chain(self):
        poly = _sweep_face(_tapered_polyline_chain(), 'TaperBend.lateral')
        lines = _sweep_face(_tapered_line_chain(), 'TaperBend.lateral')
        for a, b in zip(poly['chain_segments'], lines['chain_segments']):
            assert a['kind'] == b['kind'] == 'cone'
            assert a['half_angle'] == pytest.approx(b['half_angle'], abs=1e-12)
            assert a['apex'] == pytest.approx(b['apex'], abs=1e-9)

    def test_a_tapered_polyline_lateral_is_not_a_plane(self):
        from kenforma.geometry.step_import import _attrs_same_surface

        part = _tapered_polyline_chain()
        lateral = _sweep_face(part, 'TaperBend.lateral')
        bottom = _sweep_face(part, 'TaperBend.bottom')
        assert lateral['kind'] == 'cone'
        assert 'chain_segments' in lateral
        assert bottom['kind'] == 'plane'
        assert not _attrs_same_surface(lateral, bottom)
        for seg in lateral['chain_segments']:
            assert seg['kind'] != 'plane'
            assert not _attrs_same_surface(seg, bottom)

    def test_a_two_point_polyline_path_is_a_line(self):
        from kenforma.drawing.binding._frame import sketch_frame
        from kenforma.drawing.binding.expected import _spine_polyline_path

        # Sketch.polyline refuses n<3; the helper still names the
        # two-station spelling ``_open_wire`` would build as a line.
        part = _polyline_chain_bend()
        frame = sketch_frame('path', part)
        path = _spine_polyline_path([(0.0, 0.0), (0.0, 0.0508)], frame)
        assert path is not None
        assert path['kind'] == 'line'
        assert path['start'][1] == pytest.approx(0.0, abs=1e-9)
        assert path['end'][1] == pytest.approx(50.8, abs=1e-9)

    def test_a_closed_polyline_spine_stays_unknown(self):
        from kenforma.units import inch

        part = Part(name='closed_poly', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            sk.polyline([(0 * inch, 0 * inch),
                         (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch),
                         (0 * inch, 0 * inch)], name='spine')
            return sk

        @part.sketch(part.YZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Loop')
        for suffix in ('bottom', 'top', 'lateral'):
            attrs = _sweep_face(part, f'Loop.{suffix}')
            assert attrs['kind'] == 'unknown', suffix

    def test_a_closed_loop_spine_stays_unknown(self):
        from kenforma.units import inch

        part = Part(name='loop_spine', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            a = sk.point(0 * inch, 0 * inch, name='a')
            b = sk.point(1 * inch, 0 * inch, name='b')
            c = sk.point(0 * inch, 1 * inch, name='c')
            sk.line(a, b, name='s0')
            sk.line(b, c, name='s1')
            sk.line(c, a, name='s2')
            return sk

        @part.sketch(part.YZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Loop')
        for suffix in ('bottom', 'top', 'lateral'):
            attrs = _sweep_face(part, f'Loop.{suffix}')
            assert attrs['kind'] == 'unknown', suffix

    def test_straight_frustum_without_spine_is_unchanged(self):
        from kenforma.units import inch

        part = Part(name='frustum', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='large')
        def large(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        @part.sketch(part.XY_plane, name='small')
        def small(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.5 * inch, name='outer')
            return sk

        part.sweep(large, small, length=2 * inch, name='Reducer')
        lateral = _sweep_face(part, 'Reducer.lateral')
        assert lateral['kind'] == 'cone'
        bottom = _sweep_face(part, 'Reducer.bottom')
        assert bottom['kind'] == 'plane'
        assert bottom['point'][2] == pytest.approx(0.0, abs=1e-6)

    def test_unknown_suffix_is_unknown(self):
        attrs = _sweep_face(_elbow_sweep(), 'Elbow.wall')
        assert attrs['kind'] == 'unknown'
        assert 'suffix' in attrs['reason']

    def test_spine_kind_is_not_a_generic_unknown(self):
        attrs = _sweep_face(_elbow_sweep(), 'Elbow.lateral')
        assert 'no derivation for feature kind' not in attrs.get('reason', '')
        assert 'length_si' not in attrs.get('reason', '')

    def test_a_spine_torus_is_not_a_plane(self):
        from kenforma.geometry.step_import import _attrs_same_surface

        torus = _sweep_face(_elbow_sweep(), 'Elbow.lateral')
        plane = _sweep_face(_elbow_sweep(), 'Elbow.bottom')
        assert torus['kind'] == 'torus'
        assert plane['kind'] == 'plane'
        assert not _attrs_same_surface(torus, plane)

    def test_source_pins_the_spine_branch_and_the_plane_gate(self):
        source = (Path(__file__).resolve().parents[1]
                  / 'kenforma' / 'drawing' / 'binding' / 'expected.py')
        text = source.read_text(encoding='utf-8')
        assert 'def _spine_sweep_attrs(' in text
        assert 'def _spine_path(' in text
        assert 'def _spine_polyline_path(' in text
        assert 'def _spine_open_line_points_mm(' in text
        assert 'def _spine_chain_path(' in text
        assert 'def _chain_laterals(' in text
        assert "'kind':         'canal'" in text
        assert "(node.params or {}).get('spine')" in text
        match = (Path(__file__).resolve().parents[1]
                 / 'kenforma' / 'drawing' / 'binding' / 'match.py')
        match_text = match.read_text(encoding='utf-8')
        assert "e_kind == 'plane' and a_kind != 'plane'" in match_text
        assert 'def _with_chain_laterals(' in match_text
        assert 'def _with_canal_laterals(' in match_text


# ── expected_attrs for partial-revolve meridian caps ──────────────────────────


def _revolve_face(part, identifier):
    return expected_attrs(_MockNamedFace(identifier), part)


def _partial_revolve_wedge() -> Part:
    """90° sector of a ring, XZ profile about +Z.

    MakeRevol already builds the two meridian faces. The propagator
    used to skip them because it read ``angle_rad_si`` while
    ``Part.revolve`` writes ``angle_rad``.
    """
    from kenforma.units import inch

    part = Part(name='wedge_bind', units=UnitSystem('inch', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XZ_plane, name='meridian')
    def meridian(sk):
        sk.polyline([
            (0.5 * inch, 0 * inch),
            (1.0 * inch, 0 * inch),
            (1.0 * inch, 1 * inch),
            (0.5 * inch, 1 * inch),
        ], name='ring')
        return sk

    part.revolve(meridian, axis=part.axis.Z, angle=90 * degree, name='Wedge')
    return part


class TestPartialRevolveCaps:
    """Partial-revolve caps used to be axis-only planes (or unnamed)."""

    def test_part_revolve_names_the_caps(self):
        part = _partial_revolve_wedge()
        ids = {f.identifier for f in part._face_registry.active_faces()}
        assert 'Wedge.start_cap' in ids
        assert 'Wedge.end_cap' in ids

    def test_start_cap_is_the_sketch_plane(self):
        attrs = _revolve_face(_partial_revolve_wedge(), 'Wedge.start_cap')
        assert attrs['kind'] == 'plane'
        assert attrs['normal'][1] == pytest.approx(1.0, abs=1e-9)
        assert attrs['normal'][0] == pytest.approx(0.0, abs=1e-9)
        assert attrs['normal'][2] == pytest.approx(0.0, abs=1e-9)
        # Profile centroid of the 0.5–1.0 × 0–1 in ring, lifted on XZ.
        assert attrs['point'][0] == pytest.approx(19.05, abs=1e-6)
        assert attrs['point'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['point'][2] == pytest.approx(12.7, abs=1e-6)

    def test_end_cap_is_the_rotated_meridian(self):
        attrs = _revolve_face(_partial_revolve_wedge(), 'Wedge.end_cap')
        assert attrs['kind'] == 'plane'
        # +Y about +Z by +90° → −X.
        assert attrs['normal'][0] == pytest.approx(-1.0, abs=1e-9)
        assert attrs['normal'][1] == pytest.approx(0.0, abs=1e-9)
        assert attrs['normal'][2] == pytest.approx(0.0, abs=1e-9)
        assert attrs['point'][0] == pytest.approx(0.0, abs=1e-6)
        assert attrs['point'][1] == pytest.approx(19.05, abs=1e-6)
        assert attrs['point'][2] == pytest.approx(12.7, abs=1e-6)

    def test_caps_are_not_a_plane_invented_for_a_lateral(self):
        from kenforma.geometry.step_import import _attrs_same_surface

        part = _partial_revolve_wedge()
        start = _revolve_face(part, 'Wedge.start_cap')
        end = _revolve_face(part, 'Wedge.end_cap')
        lateral = _revolve_face(part, 'Wedge.lateral')
        assert start['kind'] == 'plane'
        assert end['kind'] == 'plane'
        assert lateral['kind'] != 'plane'
        assert not _attrs_same_surface(start, lateral)
        assert not _attrs_same_surface(end, lateral)
        assert not _attrs_same_surface(start, end)

    def test_a_full_revolve_cap_is_nonexistent(self):
        from kenforma.units import inch

        part = Part(name='full_rev', units=UnitSystem('inch', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XZ_plane, name='meridian')
        def meridian(sk):
            sk.polyline([
                (0.5 * inch, 0 * inch),
                (1.0 * inch, 0 * inch),
                (1.0 * inch, 1 * inch),
                (0.5 * inch, 1 * inch),
            ], name='ring')
            return sk

        part.revolve(meridian, axis=part.axis.Z, angle=360 * degree,
                     name='Disc')
        ids = {f.identifier for f in part._face_registry.active_faces()}
        assert 'Disc.start_cap' not in ids
        assert 'Disc.end_cap' not in ids
        attrs = _revolve_face(part, 'Disc.start_cap')
        assert attrs['kind'] == 'nonexistent'

    def test_source_pins_the_cap_branch_and_the_plane_gate(self):
        source = (Path(__file__).resolve().parents[1]
                  / 'kenforma' / 'drawing' / 'binding' / 'expected.py')
        text = source.read_text(encoding='utf-8')
        assert 'def _revolve_cap_attrs(' in text
        assert 'def _rotate_point_about_axis(' in text
        assert "{'kind': 'plane', 'axis': axis}" not in text
        match = (Path(__file__).resolve().parents[1]
                 / 'kenforma' / 'drawing' / 'binding' / 'match.py')
        match_text = match.read_text(encoding='utf-8')
        assert "e_kind == 'plane' and a_kind != 'plane'" in match_text


# ── expected_attrs for Part.hole countersink .wall ────────────────────────────


def _cut_face(part, identifier):
    return expected_attrs(_MockNamedFace(identifier), part)


def _countersink_plate() -> Part:
    """10 mm disc with an M8 through countersink on the top face.

    ``Part.hole`` writes ``hole_role='countersink'`` and the #656
    cone stamps on the sibling cut. STEP already builds MakeCone
    from those keys. The predictor used to emit a cylinder from
    the large-end circle.
    """
    part = Part(name='csk_plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)
    part.hole(plane=top, center=(0 * mm, 0 * mm),
              kind='countersink', size='M8', through=True)
    return part


def _countersink_cut(part):
    return next(f for f in part._features
                if f.params.get('hole_role') == 'countersink')


def _bore_cut(part):
    return next(f for f in part._features
                if f.params.get('hole_role') == 'bore')


class TestExpectedCountersinkWall:
    """Countersink ``.wall`` used to be a cylinder of the large-end
    circle. ``Part.hole`` already writes the cone stamps STEP reads.
    """

    def test_part_hole_writes_the_cone_keys(self):
        part = _countersink_plate()
        csk = _countersink_cut(part)
        assert csk.kind == 'cut_extrude'
        assert csk.params['hole_role'] == 'countersink'
        assert csk.params['hole_countersink_dia_si'] == pytest.approx(
            0.016, abs=1e-6)
        assert csk.params['hole_diameter_si'] == pytest.approx(
            0.009, abs=1e-6)
        assert csk.params['hole_countersink_angle_deg'] == 90.0
        assert csk.params['hole_countersink_depth_si'] == pytest.approx(
            0.0035, abs=1e-6)

    def test_sink_wall_is_a_cone(self):
        part = _countersink_plate()
        csk = _countersink_cut(part)
        attrs = _cut_face(part, f'{csk.name}.wall')
        assert attrs['kind'] == 'cone'
        # Mouth at z=10 mm, cut −Z, 90° sink: apex 8 mm along −Z.
        assert attrs['apex'][0] == pytest.approx(0.0, abs=1e-6)
        assert attrs['apex'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['apex'][2] == pytest.approx(2.0, abs=1e-6)
        assert attrs['axis'][2] == pytest.approx(-1.0, abs=1e-9)
        assert attrs['half_angle'] == pytest.approx(-math.pi / 4.0, abs=1e-9)

    def test_sink_wall_is_not_a_plane_or_cylinder(self):
        part = _countersink_plate()
        csk = _countersink_cut(part)
        attrs = _cut_face(part, f'{csk.name}.wall')
        assert attrs['kind'] == 'cone'
        assert attrs['kind'] != 'plane'
        assert attrs['kind'] != 'cylinder'

    def test_bore_sibling_stays_a_cylinder(self):
        """The bore carries the same cone stamps but ``hole_role='bore'``."""
        part = _countersink_plate()
        bore = _bore_cut(part)
        assert bore.params.get('hole_countersink_dia_si') is not None
        attrs = _cut_face(part, f'{bore.name}.wall')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(4.5, abs=1e-6)

    def test_incomplete_stamps_stay_unknown(self):
        helper = TestExpectedCutExtrude()
        part = _MockPart()
        helper._setup_circular_sketch(
            part, 'sk_csk', cx=0.0, cy=0.0, r=0.008, offset_si=0.010)
        part.add('Sink', 'cut_extrude', {
            'depth_si': 0.0035, 'direction': '-Z', 'sketch': 'sk_csk',
            'hole_role': 'countersink',
        })
        attrs = expected_attrs(_MockNamedFace('Sink.wall'), part)
        assert attrs['kind'] == 'unknown'
        assert 'cone stamps' in attrs['reason']

    def test_source_pins_the_cone_branch_and_the_plane_gate(self):
        source = (Path(__file__).resolve().parents[1]
                  / 'kenforma' / 'drawing' / 'binding' / 'expected.py')
        text = source.read_text(encoding='utf-8')
        assert 'def _countersink_cut_wall(' in text
        assert "hole_role') == 'countersink'" in text
        assert 'countersink_export_cone' in text
        match = (Path(__file__).resolve().parents[1]
                 / 'kenforma' / 'drawing' / 'binding' / 'match.py')
        match_text = match.read_text(encoding='utf-8')
        assert "e_kind == 'plane' and a_kind != 'plane'" in match_text


# ── expected_attrs after Part.draft ───────────────────────────────────────────


def _undrafted_box_side_source() -> Part:
    part = Part(name='plain_box', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    return part


def _drafted_cylinder_boss() -> Part:
    """r=10 mm × 20 mm boss, 5° on the lateral, pull +Z, hinge at z=0."""
    part = Part(name='draft_cyl', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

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
    return part


def _undrafted_cylinder_boss() -> Part:
    part = Part(name='plain_cyl', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        o = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(o, 10 * mm, name='c')
        return sk

    part.extrude(disc, depth=20 * mm, name='Boss')
    return part


class TestExpectedDraftUsesPartKeys:
    """``Part.draft`` already writes the keys STEP DraftAngle reads.
    The predictor used to ignore them.
    """

    def test_part_draft_writes_the_tilt_keys(self):
        part = _drafted_cylinder_boss()
        node = part._feature_index['Taper']
        assert node.kind == 'draft'
        assert node.params['faces'] == ['Boss.lateral']
        assert node.params['angle_si'] == pytest.approx(
            math.radians(5.0), rel=1e-9)
        assert node.params['direction'] == '+Z'
        assert node.params['neutral'] == 'Boss.bottom'

    def test_drafted_side_is_the_tilted_plane(self):
        from kenforma.geometry.rounding_select import drafted_plane

        plain = _undrafted_box_side_source()
        plus_x = None
        for i in range(4):
            raw = _cut_face(plain, f'Boss.side_{i}')
            if (raw.get('kind') == 'plane'
                    and raw.get('normal') is not None
                    and raw['normal'][0] > 0.9):
                plus_x = i
                break
        assert plus_x is not None
        part = Part(name='draft_box', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        part.draft(
            f'Boss.side_{plus_x}', 5 * degree, direction='+Z',
            neutral='Boss.bottom', name='Taper',
        )
        raw = _cut_face(plain, f'Boss.side_{plus_x}')
        attrs = _cut_face(part, f'Boss.side_{plus_x}')
        assert raw['kind'] == 'plane'
        assert attrs['kind'] == 'plane'
        assert attrs['kind'] != 'cylinder'
        point_si = tuple(c * 1e-3 for c in raw['point'])
        predicted = drafted_plane(
            point_si, raw['normal'], (0.0, 0.0, 1.0),
            math.radians(5.0), (0.0, 0.0, 0.0),
        )
        assert predicted is not None
        new_normal, hinge_si = predicted
        assert attrs['normal'] == pytest.approx(new_normal, abs=1e-9)
        assert attrs['point'] == pytest.approx(
            tuple(c / 1e-3 for c in hinge_si), abs=1e-6)

    def test_drafted_lateral_is_the_cone(self):
        part = _drafted_cylinder_boss()
        attrs = _cut_face(part, 'Boss.lateral')
        angle = math.radians(5.0)
        assert attrs['kind'] == 'cone'
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'plane'
        assert attrs['half_angle'] == pytest.approx(-angle, abs=1e-12)
        assert attrs['axis'][2] == pytest.approx(1.0, abs=1e-9)
        assert attrs['apex'][0] == pytest.approx(0.0, abs=1e-6)
        assert attrs['apex'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['apex'][2] == pytest.approx(
            10.0 / math.tan(angle), abs=1e-6)

    def test_undrafted_lateral_stays_a_cylinder(self):
        attrs = _cut_face(_undrafted_cylinder_boss(), 'Boss.lateral')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0, abs=1e-6)

    def test_a_face_the_draft_does_not_name_is_unchanged(self):
        part = _drafted_cylinder_boss()
        top = _cut_face(part, 'Boss.top')
        assert top['kind'] == 'plane'
        assert top['point'][2] == pytest.approx(20.0, abs=1e-6)

    def test_oblique_pull_leaves_the_cylinder(self):
        part = _undrafted_cylinder_boss()
        part.draft(
            'Boss.lateral', 5 * degree, direction='+X',
            neutral='Boss.bottom', name='Nope',
        )
        attrs = _cut_face(part, 'Boss.lateral')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0, abs=1e-6)

    def test_in_flight_draft_still_predicts_the_host_cylinder(self):
        """``_draft`` looks up Boss.lateral on the un-tapered solid.
        Predicting the cone scores ``inf`` and evaluate refuses.
        ``_building_feature`` is that in-flight skip.
        """
        part = _drafted_cylinder_boss()
        part._building_feature = 'Taper'
        try:
            attrs = _cut_face(part, 'Boss.lateral')
        finally:
            part._building_feature = None
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0, abs=1e-6)

    def test_a_feature_before_the_draft_still_sees_the_cylinder(self):
        part = _drafted_cylinder_boss()
        part._building_feature = 'Boss'
        try:
            attrs = _cut_face(part, 'Boss.lateral')
        finally:
            part._building_feature = None
        assert attrs['kind'] == 'cylinder'

    def test_binding_after_evaluate_still_predicts_the_cone(self):
        part = _drafted_cylinder_boss()
        assert getattr(part, '_building_feature', None) is None
        attrs = _cut_face(part, 'Boss.lateral')
        assert attrs['kind'] == 'cone'

    def test_source_pins_the_draft_branch_and_the_plane_gate(self):
        source = (Path(__file__).resolve().parents[1]
                  / 'kenforma' / 'drawing' / 'binding' / 'expected.py')
        text = source.read_text(encoding='utf-8')
        assert 'def _apply_drafts_to_attrs(' in text
        assert 'def _active_draft_nodes(' in text
        assert 'def _apply_one_draft(' in text
        assert 'def _draft_already_on_solid(' in text
        assert 'drafted_cylinder' in text
        assert 'drafted_plane' in text
        from kenforma.geometry.format_spec import step_export_source
        step = step_export_source()
        assert '_building_feature' in step
        match = (Path(__file__).resolve().parents[1]
                 / 'kenforma' / 'drawing' / 'binding' / 'match.py')
        match_text = match.read_text(encoding='utf-8')
        assert "e_kind == 'plane' and a_kind != 'plane'" in match_text


# ── expected_attrs for hole-rim fillet torus ──────────────────────────────────


def _rim_plate(*, two_holes=False, pattern=False, chamfer=False,
               countersink=False, fillet_bottom=False) -> Part:
    """10 mm plate, Ø10 hole(s), 2 mm whole-face rounding on one cap.

    ``Part.fillet`` writes ``radius_si`` / ``selector``. The propagator
    already names ``Plate.top.Hole.rim.fillet``. The predictor used
    to return unknown because it only understood ``.side_N``.
    """
    part = Part(name='rim_plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                     (40 * mm, 40 * mm), (-40 * mm, 40 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    if countersink:
        part.hole(plane=top, center=(0 * mm, 0 * mm),
                  kind='countersink', size='M8', through=True)
    else:
        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(20 * mm, 0 * mm), radius=5 * mm)
            return sk

        hole = part.cut_extrude(hole_sk, depth=10 * mm,
                                direction='-Z', name='Hole')
        if two_holes:
            @part.sketch(top, name='hole2_sk')
            def hole2_sk(sk):
                sk.circle(sk.point(-20 * mm, 0 * mm), radius=5 * mm)
                return sk

            part.cut_extrude(hole2_sk, depth=10 * mm,
                             direction='-Z', name='Hole2')
        if pattern:
            part.pattern_circular(hole, axis='Z', count=4,
                                  angle=360 * degree, name='Ring')

    cap = 'Plate.bottom' if fillet_bottom else 'Plate.top'
    if chamfer:
        part.chamfer(part.named_face(cap), distance=2 * mm, name='EB')
    else:
        part.fillet(part.named_face(cap), radius=2 * mm, name='EB')
    return part


class TestExpectedHoleRimFillet:
    """``<cap>.<hole>.rim.fillet`` used to be unknown. Part already
    writes the fillet keys and the propagator already names the rim.
    """

    def test_part_fillet_writes_the_radius_and_selector(self):
        part = _rim_plate()
        node = part._feature_index['EB']
        assert node.kind == 'fillet'
        assert node.params['selector'] == 'Plate.top'
        assert node.params['radius_si'] == pytest.approx(0.002, abs=1e-12)

    def test_rim_is_the_torus(self):
        part = _rim_plate()
        attrs = _cut_face(part, 'Plate.top.Hole.rim.fillet')
        assert attrs['kind'] == 'torus'
        assert attrs['major_radius'] == pytest.approx(7.0, abs=1e-6)
        assert attrs['minor_radius'] == pytest.approx(2.0, abs=1e-6)
        assert attrs['center'][0] == pytest.approx(20.0, abs=1e-6)
        assert attrs['center'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['center'][2] == pytest.approx(8.0, abs=1e-6)
        assert abs(attrs['axis'][2]) == pytest.approx(1.0, abs=1e-9)

    def test_rim_is_not_a_plane_or_cylinder(self):
        attrs = _cut_face(_rim_plate(), 'Plate.top.Hole.rim.fillet')
        assert attrs['kind'] == 'torus'
        assert attrs['kind'] != 'plane'
        assert attrs['kind'] != 'cylinder'

    def test_side_fillet_stays_a_cylinder(self):
        attrs = _cut_face(_rim_plate(), 'Plate.top.side_0.fillet')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(2.0, abs=1e-6)

    def test_bottom_rim_offsets_into_the_material(self):
        part = _rim_plate(fillet_bottom=True)
        attrs = _cut_face(part, 'Plate.bottom.Hole.rim.fillet')
        assert attrs['kind'] == 'torus'
        assert attrs['center'][2] == pytest.approx(2.0, abs=1e-6)
        assert attrs['major_radius'] == pytest.approx(7.0, abs=1e-6)

    def test_two_holes_have_distinct_centres(self):
        part = _rim_plate(two_holes=True)
        a = _cut_face(part, 'Plate.top.Hole.rim.fillet')
        b = _cut_face(part, 'Plate.top.Hole2.rim.fillet')
        assert a['kind'] == 'torus' and b['kind'] == 'torus'
        assert a['center'][0] == pytest.approx(20.0, abs=1e-6)
        assert b['center'][0] == pytest.approx(-20.0, abs=1e-6)
        assert a['major_radius'] == b['major_radius']

    def test_patterned_rim_rotates_the_centre(self):
        part = _rim_plate(pattern=True)
        seed = _cut_face(part, 'Plate.top.Hole.rim.fillet')
        inst = _cut_face(part, 'Plate.top.Ring.instance_1.Hole.rim.fillet')
        assert seed['kind'] == 'torus' and inst['kind'] == 'torus'
        assert seed['center'][0] == pytest.approx(20.0, abs=1e-6)
        assert seed['center'][1] == pytest.approx(0.0, abs=1e-6)
        # Full 360° × 4: instance 1 is +90° about +Z.
        assert inst['center'][0] == pytest.approx(0.0, abs=1e-6)
        assert inst['center'][1] == pytest.approx(20.0, abs=1e-6)
        assert inst['center'][2] == pytest.approx(8.0, abs=1e-6)

    def test_countersink_rim_stays_unknown(self):
        part = _rim_plate(countersink=True)
        csk = next(f.name for f in part._features
                   if f.params.get('hole_role') == 'countersink')
        attrs = _cut_face(part, f'Plate.top.{csk}.rim.fillet')
        assert attrs['kind'] == 'unknown'
        assert 'cylinder' in attrs['reason'] or 'torus' in attrs['reason']

    def test_source_pins_the_rim_branch_and_the_plane_gate(self):
        source = (Path(__file__).resolve().parents[1]
                  / 'kenforma' / 'drawing' / 'binding' / 'expected.py')
        text = source.read_text(encoding='utf-8')
        assert 'def _rounding_rim_attrs(' in text
        assert 'def _torus_from_hole_rim_fillet(' in text
        assert "endswith('.rim.fillet')" in text
        match = (Path(__file__).resolve().parents[1]
                 / 'kenforma' / 'drawing' / 'binding' / 'match.py')
        match_text = match.read_text(encoding='utf-8')
        assert "e_kind == 'plane' and a_kind != 'plane'" in match_text
        assert 'def _torus_score(' in match_text


class TestExpectedHoleRimChamfer:
    """``<cap>.<hole>.rim.chamfer`` used to be unknown. Part already
    writes the chamfer keys and the propagator already names the rim.
    #877 left this as a cone it would not invent.
    """

    def test_part_chamfer_writes_the_distance_and_selector(self):
        part = _rim_plate(chamfer=True)
        node = part._feature_index['EB']
        assert node.kind == 'chamfer'
        assert node.params['selector'] == 'Plate.top'
        assert node.params['distance_si'] == pytest.approx(0.002, abs=1e-12)

    def test_rim_is_the_cone(self):
        part = _rim_plate(chamfer=True)
        attrs = _cut_face(part, 'Plate.top.Hole.rim.chamfer')
        assert attrs['kind'] == 'cone'
        assert abs(attrs['half_angle']) == pytest.approx(math.pi / 4, abs=1e-9)
        assert attrs['apex'][0] == pytest.approx(20.0, abs=1e-6)
        assert attrs['apex'][1] == pytest.approx(0.0, abs=1e-6)
        assert attrs['apex'][2] == pytest.approx(3.0, abs=1e-6)
        assert abs(attrs['axis'][2]) == pytest.approx(1.0, abs=1e-9)

    def test_rim_is_not_a_plane_cylinder_or_torus(self):
        attrs = _cut_face(_rim_plate(chamfer=True),
                          'Plate.top.Hole.rim.chamfer')
        assert attrs['kind'] == 'cone'
        assert attrs['kind'] != 'plane'
        assert attrs['kind'] != 'cylinder'
        assert attrs['kind'] != 'torus'

    def test_side_chamfer_stays_a_plane(self):
        attrs = _cut_face(_rim_plate(chamfer=True), 'Plate.top.side_0.chamfer')
        assert attrs['kind'] == 'plane'

    def test_an_asymmetric_chamfer_is_not_the_45_degree_plane(self):
        part = _rim_plate(chamfer=True)
        part._feature_index['EB'].params['distance2_si'] = 0.004
        side = _cut_face(part, 'Plate.top.side_0.chamfer')
        rim = _cut_face(part, 'Plate.top.Hole.rim.chamfer')
        assert side['kind'] == 'unknown'
        assert rim['kind'] == 'unknown'

    def test_a_fillet_set_supplies_the_side_radius(self):
        part = _rim_plate()
        node = part._feature_index['EB']
        node.params.pop('radius_si', None)
        node.params['sets'] = [{
            'radius_si': 0.003,
            'edges': ['Plate.top.edge_0'],
        }]
        attrs = _cut_face(part, 'Plate.top.side_0.fillet')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(3.0)

    def test_fillet_rim_stays_a_torus(self):
        attrs = _cut_face(_rim_plate(), 'Plate.top.Hole.rim.fillet')
        assert attrs['kind'] == 'torus'

    def test_bottom_rim_apex_is_in_the_material(self):
        part = _rim_plate(chamfer=True, fillet_bottom=True)
        attrs = _cut_face(part, 'Plate.bottom.Hole.rim.chamfer')
        assert attrs['kind'] == 'cone'
        assert attrs['apex'][2] == pytest.approx(7.0, abs=1e-6)
        assert abs(attrs['half_angle']) == pytest.approx(math.pi / 4, abs=1e-9)

    def test_two_holes_have_distinct_apexes(self):
        part = _rim_plate(two_holes=True, chamfer=True)
        a = _cut_face(part, 'Plate.top.Hole.rim.chamfer')
        b = _cut_face(part, 'Plate.top.Hole2.rim.chamfer')
        assert a['kind'] == 'cone' and b['kind'] == 'cone'
        assert a['apex'][0] == pytest.approx(20.0, abs=1e-6)
        assert b['apex'][0] == pytest.approx(-20.0, abs=1e-6)
        assert abs(a['half_angle']) == abs(b['half_angle'])

    def test_patterned_rim_rotates_the_apex(self):
        part = _rim_plate(pattern=True, chamfer=True)
        seed = _cut_face(part, 'Plate.top.Hole.rim.chamfer')
        inst = _cut_face(part, 'Plate.top.Ring.instance_1.Hole.rim.chamfer')
        assert seed['kind'] == 'cone' and inst['kind'] == 'cone'
        assert seed['apex'][0] == pytest.approx(20.0, abs=1e-6)
        assert seed['apex'][1] == pytest.approx(0.0, abs=1e-6)
        # Full 360° × 4: instance 1 is +90° about +Z.
        assert inst['apex'][0] == pytest.approx(0.0, abs=1e-6)
        assert inst['apex'][1] == pytest.approx(20.0, abs=1e-6)
        assert inst['apex'][2] == pytest.approx(3.0, abs=1e-6)

    def test_countersink_chamfer_rim_stays_unknown(self):
        part = _rim_plate(countersink=True, chamfer=True)
        csk = next(f.name for f in part._features
                   if f.params.get('hole_role') == 'countersink')
        attrs = _cut_face(part, f'Plate.top.{csk}.rim.chamfer')
        assert attrs['kind'] == 'unknown'
        assert 'cylinder' in attrs['reason'] or 'cone' in attrs['reason']

    def test_source_pins_the_chamfer_cone_and_the_plane_gate(self):
        source = (Path(__file__).resolve().parents[1]
                  / 'kenforma' / 'drawing' / 'binding' / 'expected.py')
        text = source.read_text(encoding='utf-8')
        assert 'def _rounding_rim_attrs(' in text
        assert 'def _cone_from_hole_rim_chamfer(' in text
        assert "endswith('.rim.chamfer')" in text
        match = (Path(__file__).resolve().parents[1]
                 / 'kenforma' / 'drawing' / 'binding' / 'match.py')
        match_text = match.read_text(encoding='utf-8')
        assert "e_kind == 'plane' and a_kind != 'plane'" in match_text
        assert 'e_kind == \'cone\' and a_kind != \'cone\'' in match_text


# ── expected_attrs for shell .inner / .outer ─────────────────────────────────


def _shell_face(part, identifier):
    return expected_attrs(_MockNamedFace(identifier), part)


def _shelled_cylinder(*, openings=None, wall_mm=2.0, radius_mm=10.0,
                      depth_mm=20.0) -> Part:
    """Circular extrude, then a uniform inward shell."""
    part = Part(name='shell_cyl', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        o = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(o, radius_mm * mm, name='c')
        return sk

    part.extrude(disc, depth=depth_mm * mm, name='Boss')
    kwargs = {'name': 'Skin'}
    if openings is not None:
        kwargs['openings'] = openings
    part.shell(wall_mm * mm, **kwargs)
    return part


def _shelled_box(*, openings='Boss.top', wall_mm=2.0) -> Part:
    """10 mm cube, optionally opened, then a uniform inward shell."""
    part = Part(name='shell_box', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    kwargs = {'name': 'Skin'}
    if openings is not None:
        kwargs['openings'] = openings
    part.shell(wall_mm * mm, **kwargs)
    return part


class TestExpectedShellInner:
    """``Skin.inner`` / ``Skin.outer`` used to be unknown. Part already
    writes ``thickness_si`` / ``openings`` and the propagator already
    names the cavity. A lone extrude is the host this slice can offset.
    """

    def test_part_shell_writes_thickness_and_openings(self):
        part = _shelled_cylinder(openings=['Boss.top', 'Boss.bottom'])
        node = part._feature_index['Skin']
        assert node.kind == 'shell'
        assert node.params['thickness_si'] == pytest.approx(0.002, abs=1e-12)
        assert node.params['openings'] == ['Boss.top', 'Boss.bottom']

    def test_pipe_inner_is_the_coaxial_cylinder(self):
        part = _shelled_cylinder(openings=['Boss.top', 'Boss.bottom'])
        attrs = _shell_face(part, 'Skin.inner')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(8.0, abs=1e-6)
        assert abs(attrs['axis'][2]) == pytest.approx(1.0, abs=1e-9)
        assert attrs.get('shell_inner_segments') is None

    def test_pipe_inner_is_not_the_host_lateral(self):
        part = _shelled_cylinder(openings=['Boss.top', 'Boss.bottom'])
        inner = _shell_face(part, 'Skin.inner')
        host = _shell_face(part, 'Boss.lateral')
        assert inner['kind'] == 'cylinder'
        assert host['kind'] == 'cylinder'
        assert inner['radius'] == pytest.approx(8.0, abs=1e-6)
        assert host['radius'] == pytest.approx(10.0, abs=1e-6)

    def test_pipe_outer_is_the_host_lateral_alongside(self):
        part = _shelled_cylinder(openings=['Boss.top', 'Boss.bottom'])
        attrs = _shell_face(part, 'Skin.outer')
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(10.0, abs=1e-6)
        assert attrs.get('alongside') is True

    def test_open_box_inner_is_five_offset_planes(self):
        part = _shelled_box()
        attrs = _shell_face(part, 'Skin.inner')
        assert attrs['kind'] == 'plane'
        segs = attrs.get('shell_inner_segments')
        assert segs is not None and len(segs) == 5
        assert all(s['kind'] == 'plane' for s in segs)
        bottoms = [s for s in segs if abs(s['normal'][2]) > 0.9]
        assert len(bottoms) == 1
        assert bottoms[0]['point'][2] == pytest.approx(2.0, abs=1e-6)

    def test_open_box_outer_stays_unknown(self):
        attrs = _shell_face(_shelled_box(), 'Skin.outer')
        assert attrs['kind'] == 'unknown'
        assert 'polygonal' in attrs['reason'] or 'host' in attrs['reason']

    def test_host_sides_still_bind_as_the_outer_planes(self):
        part = _shelled_box()
        side = _shell_face(part, 'Boss.side_0')
        assert side['kind'] == 'plane'
        inner = _shell_face(part, 'Skin.inner')
        # Inward offset of a side is not the host side.
        assert any(
            math.dist(s['point'], side['point']) > 1.0
            for s in inner['shell_inner_segments']
            if s['kind'] == 'plane'
        )

    def test_a_cut_before_the_shell_stays_unknown(self):
        part = Part(name='cut_then_shell', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(10 * mm, 10 * mm), radius=3 * mm)
            return sk

        part.cut_extrude(hole_sk, depth=10 * mm, direction='-Z', name='Hole')
        part.shell(1 * mm, openings='Boss.top', name='Skin')
        attrs = _shell_face(part, 'Skin.inner')
        assert attrs['kind'] == 'unknown'
        assert 'lone extrude' in attrs['reason'] or 'cut' in attrs['reason']

    def test_too_thick_a_wall_is_not_a_negative_cylinder(self):
        part = _shelled_cylinder(openings=['Boss.top', 'Boss.bottom'],
                                 wall_mm=10.0, radius_mm=10.0)
        attrs = _shell_face(part, 'Skin.inner')
        assert attrs['kind'] == 'unknown'

    def test_unknown_suffix_is_unknown(self):
        attrs = _shell_face(_shelled_box(), 'Skin.wall')
        assert attrs['kind'] == 'unknown'
        assert 'suffix' in attrs['reason']

    def test_source_pins_the_shell_branch(self):
        source = (Path(__file__).resolve().parents[1]
                  / 'kenforma' / 'drawing' / 'binding' / 'expected.py')
        text = source.read_text(encoding='utf-8')
        assert 'def _shell_attrs(' in text
        assert 'def _offset_surface_inward(' in text
        assert "'shell'" in text
        match = (Path(__file__).resolve().parents[1]
                 / 'kenforma' / 'drawing' / 'binding' / 'match.py')
        match_text = match.read_text(encoding='utf-8')
        assert 'def _with_shell_inners(' in match_text
        assert 'shell_inner_segments' in match_text


def _fillet_variable_box() -> Part:
    """20 mm cube with a multi-point fillet on ``Box.top.edge_0``."""
    part = Part(name='block', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
        return sk

    part.extrude(outline, depth=20 * mm, name='Box')
    part.fillet_variable(
        'Box.top.edge_0',
        radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
        name='VarRail',
    )
    return part


class TestFilletVariableExpectedPins:
    """FU-1: pin the three ``expected.py`` fillet_variable hunks.

    Each test fails when its hunk is reverted. M1 is the multi-point
    unknown *before* the size lookup; M2 is ``_SHELL_DIRTY_KINDS``;
    M3 is the fillet-kind lookup that finds ``fillet_variable``.
    """

    def test_m1_fillet_variable_is_unknown_before_size_lookup(self):
        part = _fillet_variable_box()
        attrs = expected_attrs(
            _MockNamedFace('Box.top.side_0.fillet'), part)
        assert attrs['kind'] == 'unknown'
        assert 'multi-point radius law' in attrs['reason']
        assert 'no positive size' not in attrs['reason']
        src = inspect.getsource(_rounding_attrs)
        assert src.index("rounding.kind == 'fillet_variable'") < src.index(
            '_rounding_size_mm')

    def test_m2_fillet_variable_is_in_shell_dirty_kinds(self):
        assert 'fillet_variable' in _SHELL_DIRTY_KINDS
        part = _fillet_variable_box()
        part.shell(1 * mm, openings='Box.top', name='Skin')
        attrs = expected_attrs(
            _MockNamedFace('Skin.inner', created_by='Skin'), part)
        assert attrs['kind'] == 'unknown'
        assert 'lone extrude' in attrs['reason']

    def test_m3_fillet_variable_matches_the_fillet_lookup(self):
        part = _fillet_variable_box()
        node = _rounding_feature_for(part, 'Box.top', 'fillet')
        assert node is not None
        assert node.kind == 'fillet_variable'
        src = inspect.getsource(_rounding_feature_for)
        assert "node.kind not in ('fillet', 'fillet_variable')" in src
        attrs = expected_attrs(
            _MockNamedFace('Box.top.side_0.fillet'), part)
        assert attrs['kind'] == 'unknown'
        assert 'multi-point radius law' in attrs['reason']
        assert 'no fillet feature' not in attrs['reason']
