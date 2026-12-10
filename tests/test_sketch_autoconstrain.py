"""
tests/test_sketch_autoconstrain.py
=================================
Private sketch auto-constrain engine (kernel S1) and the public
``infer_relations`` wrapper (A12).

``kenforma.ui.sketch_snap`` infers while drawing. This file pins
inference over an *existing* sketch — the DXF / freehand case —
through ``kenforma.sketch._autoconstrain``. The engine stays
private; ``infer_relations`` is the public entry.

Pins
----
1. Raw axis-aligned rectangle → 4 coincident + 2 H + 2 V, DOF 16→4.
2. A second run proposes nothing.
3. 0.5° from horizontal gets H; 2.0° gets none (default 1°).
4. Line + arc within 0.3° → coincident + tangent.
5. Two r=5 concentric circles → concentric + equal.
6. A DOF-0 sketch → ``()``.
7. Deterministic order and residuals.
8. A 400-entity chain finishes in < 2.0 s on CPU CI (``timing``).
9. ``dir(kenforma.sketch)`` exports ``infer_relations`` only.
B1. Rotated rectangle → 4 coincident + 2 parallel + 1 perpendicular;
    no implied equals (KR-A #3577).
S1. ``lin_tol`` scales with the bbox diagonal at 1e3 m and 1e-5 m.
S2. Line×arc tangent requires a shared endpoint on the arc span.
S3. Tie-break is insertion index, not ``id()``.
S4. Trial copy is ``deepcopy`` and isolated.
A12. Default ``infer_relations`` equals ``_infer_relations``; ``tol``
     is a length Quantity (1 µm when omitted).
"""

from __future__ import annotations

import math
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest

import kenforma.sketch as sketch_pkg
from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane, infer_relations
from kenforma.sketch._autoconstrain import (
    HV_SNAP_ANGLE_DEG,
    _Suggestion,
    _apply_relations,
    _copy_sketch,
    _infer_relations,
    _ordered_entities,
    _scaled_lin_tol,
)
from kenforma.units import UnitSystem, degree, meter, mm


_MSG_NON_LENGTH_TOL = (
    'infer_relations(tol=...) requires a length Quantity (e.g. 0.1 * mm).'
)
_MSG_NONPOSITIVE_TOL = 'infer_relations(tol=...) must be a positive length.'


def _sketch() -> Sketch:
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _pin_dof(sketch: Sketch) -> int:
    """Authored-point DOF: origin excluded; coincident / concentric cost 2."""
    n_pts = sum(
        1 for point in sketch._points.values()
        if not sketch.is_origin(point)
    )
    dof = 2 * n_pts + len(sketch._circles) + 2 * len(sketch._arcs)
    for expr in sketch.constraints:
        if expr.is_reference:
            continue
        dof -= 2 if expr.kind in ('coincident', 'concentric') else 1
    return dof


def _kinds(suggestions) -> Counter:
    return Counter(item.kind for item in suggestions)


def _names(suggestion: _Suggestion) -> tuple:
    return tuple(getattr(ent, 'name', '') for ent in suggestion.entities)


def _raw_rectangle(sketch: Sketch):
    """Eight distinct endpoints — DXF-style, corners not shared."""
    corners = (
        (0.0, 0.0), (40.0, 0.0),
        (40.0, 0.0), (40.0, 20.0),
        (40.0, 20.0), (0.0, 20.0),
        (0.0, 20.0), (0.0, 0.0),
    )
    points = []
    for i, (x, y) in enumerate(corners):
        points.append(sketch.point(x * mm, y * mm, name=f'P{i}'))
    lines = []
    for i, name in enumerate(('bottom', 'right', 'top', 'left')):
        lines.append(sketch.line(points[2 * i], points[2 * i + 1], name=name))
    return points, lines


# ── pin 1 / 2 ────────────────────────────────────────────────────────────────


class TestRawRectangle:
    def test_axis_aligned_rectangle_gets_corners_and_hv(self):
        sketch = _sketch()
        _raw_rectangle(sketch)
        assert _pin_dof(sketch) == 16

        suggestions = _infer_relations(sketch)
        counts = _kinds(suggestions)
        assert counts['coincident'] == 4
        assert counts['horizontal'] == 2
        assert counts['vertical'] == 2
        assert set(counts) == {'coincident', 'horizontal', 'vertical'}

        applied = _apply_relations(sketch, suggestions)
        assert applied == 8
        assert _pin_dof(sketch) == 4
        assert counts['coincident'] + counts['horizontal'] + counts['vertical'] == 8

    def test_second_run_is_empty(self):
        sketch = _sketch()
        _raw_rectangle(sketch)
        first = _infer_relations(sketch)
        assert first
        assert _apply_relations(sketch, first) == 8
        assert _infer_relations(sketch) == ()
        assert _apply_relations(sketch) == 0


# ── pin 3 ────────────────────────────────────────────────────────────────────


class TestAngleTolerance:
    def _sloped(self, deg: float) -> Sketch:
        sketch = _sketch()
        length = 10.0
        rad = math.radians(deg)
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(
            (length * math.cos(rad)) * mm,
            (length * math.sin(rad)) * mm,
            name='B',
        )
        sketch.line(a, b, name='L')
        return sketch

    def test_half_degree_gets_horizontal(self):
        suggestions = _infer_relations(self._sloped(0.5))
        assert [item.kind for item in suggestions] == ['horizontal']
        assert _names(suggestions[0]) == ('L',)

    def test_two_degrees_gets_none(self):
        assert _infer_relations(self._sloped(2.0)) == ()


# ── pin 4 ────────────────────────────────────────────────────────────────────


class TestLineArcTangent:
    def test_line_and_arc_within_third_degree(self):
        sketch = _sketch()
        radius = 10.0
        start_deg = 30.0
        center = sketch.point(0.0 * mm, 0.0 * mm, name='C')
        arc = sketch.arc(
            center, radius * mm, start_deg * degree, 90.0 * degree, name='A',
        )
        sx = radius * math.cos(math.radians(start_deg))
        sy = radius * math.sin(math.radians(start_deg))
        # Tangent at the CCW start is start + 90°. Offset 0.3° from that.
        tang = start_deg + 90.0 + 0.3
        length = 20.0
        p0 = sketch.point(sx * mm, sy * mm, name='P0')
        p1 = sketch.point(
            (sx + length * math.cos(math.radians(tang))) * mm,
            (sy + length * math.sin(math.radians(tang))) * mm,
            name='P1',
        )
        sketch.line(p0, p1, name='L')

        suggestions = _infer_relations(sketch)
        counts = _kinds(suggestions)
        assert counts['coincident'] == 1
        assert counts['tangent'] == 1
        assert set(counts) <= {'coincident', 'tangent'}
        coincident = next(item for item in suggestions if item.kind == 'coincident')
        tangent = next(item for item in suggestions if item.kind == 'tangent')
        assert 'P0' in _names(coincident)
        assert arc.start in coincident.entities or arc.end in coincident.entities
        assert set(_names(tangent)) == {'L', 'A'}


# ── pin 5 ────────────────────────────────────────────────────────────────────


class TestConcentricEqual:
    def test_two_equal_concentric_circles(self):
        sketch = _sketch()
        o1 = sketch.point(0.0 * mm, 0.0 * mm, name='O1')
        o2 = sketch.point(0.0 * mm, 0.0 * mm, name='O2')
        sketch.circle(o1, 5.0 * mm, name='C1')
        sketch.circle(o2, 5.0 * mm, name='C2')

        suggestions = _infer_relations(sketch)
        counts = _kinds(suggestions)
        assert counts['concentric'] == 1
        assert counts['equal'] == 1
        assert 'coincident' not in counts
        assert set(counts) == {'concentric', 'equal'}
        for item in suggestions:
            assert set(_names(item)) == {'C1', 'C2'}


class TestParallelPerp:
    def test_free_diagonals_get_parallel_or_perp(self):
        sketch = _sketch()
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(10.0 * mm, 10.0 * mm, name='B')
        c = sketch.point(4.0 * mm, 0.0 * mm, name='C')
        d = sketch.point(14.0 * mm, 10.0 * mm, name='D')
        e = sketch.point(0.0 * mm, 8.0 * mm, name='E')
        f = sketch.point(10.0 * mm, -2.0 * mm, name='F')
        sketch.line(a, b, name='L1')
        sketch.line(c, d, name='L2')
        sketch.line(e, f, name='L3')
        counts = _kinds(_infer_relations(sketch))
        assert counts['parallel'] >= 1
        assert counts['perpendicular'] >= 1


# ── pin 6 ────────────────────────────────────────────────────────────────────


class TestZeroDof:
    def test_dof_zero_sketch_proposes_nothing(self):
        sketch = _sketch()
        a = sketch.point(1.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(2.0 * mm, 0.0 * mm, name='B')
        line = sketch.line(a, b, name='L')
        sketch.constrain(
            sketch.fixed_point(a),
            sketch.fixed_point(b),
            sketch.horizontal(line),
            sketch.length(line) == 1.0 * mm,
            sketch.coincident(a, sketch.origin),
            sketch.distance(a, b) == 1.0 * mm,
        )
        assert sketch.degrees_of_freedom() <= 0
        assert _infer_relations(sketch) == ()


# ── pin 7 ────────────────────────────────────────────────────────────────────


class TestDeterministic:
    def test_same_sketch_same_suggestions(self):
        sketch = _sketch()
        _raw_rectangle(sketch)
        first = _infer_relations(sketch)
        second = _infer_relations(sketch)
        assert first == second
        rank = (
            'coincident', 'horizontal', 'vertical', 'tangent',
            'concentric', 'parallel', 'perpendicular', 'equal',
        )
        kinds = [item.kind for item in first]
        assert kinds == sorted(kinds, key=rank.index)
        assert all(isinstance(item, _Suggestion) for item in first)
        assert all(item.residual >= 0.0 for item in first)


# ── pin 8 ────────────────────────────────────────────────────────────────────


class TestChainBudget:
    def _staircase(self, n: int) -> Sketch:
        sketch = _sketch()
        x = y = 0.0
        for i in range(n):
            x0, y0 = x, y
            if i % 2 == 0:
                x = x0 + 1.0
            else:
                y = y0 + 1.0
            a = sketch.point(x0 * mm, y0 * mm, name=f'A{i}')
            b = sketch.point(x * mm, y * mm, name=f'B{i}')
            sketch.line(a, b, name=f'L{i}')
        return sketch

    @pytest.mark.timing
    def test_four_hundred_entity_chain_under_two_seconds(self):
        sketch = self._staircase(400)
        assert len(sketch._lines) == 400
        t0 = time.perf_counter()
        suggestions = _infer_relations(sketch)
        elapsed = time.perf_counter() - t0
        assert elapsed < 2.0
        assert suggestions


# ── pin 9 ────────────────────────────────────────────────────────────────────


class TestPrivateSurface:
    def test_dir_kenforma_sketch_exports_infer_relations_only(self):
        init = Path(sketch_pkg.__file__).read_text(encoding='utf-8')
        assert 'infer_relations' in init
        assert '_infer_relations' not in init
        assert '_apply_relations' not in init
        assert '_Suggestion' not in init
        assert 'infer_relations' in sketch_pkg.__all__
        assert '_infer_relations' not in sketch_pkg.__all__
        assert '_apply_relations' not in sketch_pkg.__all__
        assert '_Suggestion' not in sketch_pkg.__all__
        assert 'HV_SNAP_ANGLE_DEG' not in sketch_pkg.__all__
        proc = subprocess.run(
            [sys.executable, '-c',
             'import kenforma.sketch as m; print("\\n".join(dir(m)))'],
            check=True, capture_output=True, text=True,
        )
        names = proc.stdout.splitlines()
        assert 'infer_relations' in names
        assert '_infer_relations' not in names
        assert '_apply_relations' not in names
        assert '_Suggestion' not in names
        assert 'HV_SNAP_ANGLE_DEG' not in names
        for public in sketch_pkg.__all__:
            assert public in names

    def test_hv_constant_is_copied_not_imported(self):
        import kenforma.sketch._autoconstrain as ac

        assert HV_SNAP_ANGLE_DEG == 3.0
        source = Path(ac.__file__).read_text(encoding='utf-8')
        assert not any(
            line.lstrip().startswith(('from kenforma.ui', 'import kenforma.ui'))
            for line in source.splitlines()
        )
        assert 'HV_SNAP_ANGLE_DEG = 3.0' in source


# ── B1 / S1–S4 (KR-A review 5728668040) ──────────────────────────────────────


def _rotated_rectangle(sketch: Sketch, deg: float = 30.0):
    """DXF-style 8-endpoint rectangle rotated ``deg`` about the origin."""
    ang = math.radians(deg)
    cos_a, sin_a = math.cos(ang), math.sin(ang)
    width, height = 40.0, 20.0
    local = (
        (0.0, 0.0), (width, 0.0),
        (width, 0.0), (width, height),
        (width, height), (0.0, height),
        (0.0, height), (0.0, 0.0),
    )
    points = []
    for i, (x, y) in enumerate(local):
        rx = cos_a * x - sin_a * y
        ry = sin_a * x + cos_a * y
        points.append(sketch.point(rx * mm, ry * mm, name=f'P{i}'))
    lines = []
    for i, name in enumerate(('L1', 'L2', 'L3', 'L4')):
        lines.append(sketch.line(points[2 * i], points[2 * i + 1], name=name))
    return points, lines


class TestRotatedRectangleMinimal:
    def test_four_coincident_two_parallel_one_perp_no_equal(self):
        sketch = _sketch()
        _rotated_rectangle(sketch)
        suggestions = _infer_relations(sketch)
        counts = _kinds(suggestions)
        assert counts['coincident'] == 4
        assert counts['parallel'] == 2
        assert counts['perpendicular'] == 1
        assert 'equal' not in counts
        assert set(counts) == {'coincident', 'parallel', 'perpendicular'}
        assert _apply_relations(sketch, suggestions) == 7
        assert _infer_relations(sketch) == ()

    def test_equivalent_minimal_direction_set(self):
        """4 coincident + 3 perp is also minimal; this engine prefers 2∥+1⊥."""
        sketch = _sketch()
        _rotated_rectangle(sketch)
        counts = _kinds(_infer_relations(sketch))
        direction = counts['parallel'] + counts['perpendicular']
        assert direction == 3
        assert counts['coincident'] == 4


class TestScaleRelativeTolerance:
    def test_kilometre_scale_merges_relative_neighbours(self):
        sketch = _sketch()
        sketch.point(0.0 * meter, 0.0 * meter, name='A')
        sketch.point(1.0e3 * meter, 0.0 * meter, name='B')
        sketch.point(0.0 * meter, 1.0e-4 * meter, name='C')
        tol = _scaled_lin_tol(sketch, 1e-6)
        assert tol >= 1.0e-4
        suggestions = _infer_relations(sketch)
        counts = _kinds(suggestions)
        assert counts['coincident'] == 1
        names = {_names(item) for item in suggestions if item.kind == 'coincident'}
        assert ('A', 'C') in names or ('C', 'A') in names

    def test_kilometre_scale_does_not_merge_real_geometry(self):
        sketch = _sketch()
        sketch.point(0.0 * meter, 0.0 * meter, name='A')
        sketch.point(1.0e3 * meter, 0.0 * meter, name='B')
        sketch.point(0.0 * meter, 1.0e-2 * meter, name='C')
        assert _kinds(_infer_relations(sketch))['coincident'] == 0

    def test_ten_micrometre_scale_keeps_floor(self):
        sketch = _sketch()
        side = 1.0e-5
        corners = (
            (0.0, 0.0), (side, 0.0),
            (side, 0.0), (side, side),
            (side, side), (0.0, side),
            (0.0, side), (0.0, 0.0),
        )
        points = [
            sketch.point(x * meter, y * meter, name=f'P{i}')
            for i, (x, y) in enumerate(corners)
        ]
        for i, name in enumerate(('bottom', 'right', 'top', 'left')):
            sketch.line(points[2 * i], points[2 * i + 1], name=name)
        assert _scaled_lin_tol(sketch, 1e-6) == 1e-6
        counts = _kinds(_infer_relations(sketch))
        assert counts['coincident'] == 4
        assert counts['horizontal'] == 2
        assert counts['vertical'] == 2


class TestLineArcSpanTangent:
    def test_endpoint_on_circle_outside_span_is_not_tangent(self):
        sketch = _sketch()
        center = sketch.point(0.0 * mm, 0.0 * mm, name='C')
        sketch.arc(center, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A')
        p0 = sketch.point(-10.0 * mm, 0.0 * mm, name='T')
        p1 = sketch.point(-10.0 * mm, 20.0 * mm, name='U')
        sketch.line(p0, p1, name='L')
        kinds = set(_kinds(_infer_relations(sketch)))
        assert 'tangent' not in kinds

    def test_far_line_at_radius_distance_is_not_tangent(self):
        sketch = _sketch()
        center = sketch.point(0.0 * mm, 0.0 * mm, name='C')
        sketch.arc(center, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A')
        p0 = sketch.point(100.0 * mm, 10.0 * mm, name='T')
        p1 = sketch.point(120.0 * mm, 10.0 * mm, name='U')
        sketch.line(p0, p1, name='L')
        kinds = set(_kinds(_infer_relations(sketch)))
        assert 'tangent' not in kinds


class TestInsertionOrderTie:
    def test_unnamed_pair_follows_creation_order_not_id(self):
        sketch = _sketch()
        a = sketch.point(0.0 * mm, 0.0 * mm)
        b = sketch.point(10.0 * mm, 10.0 * mm)
        c = sketch.point(4.0 * mm, 0.0 * mm)
        d = sketch.point(14.0 * mm, 10.0 * mm)
        first = sketch.line(a, b)
        second = sketch.line(c, d)
        suggestions = _infer_relations(sketch)
        parallel = next(item for item in suggestions if item.kind == 'parallel')
        assert parallel.entities == (first, second)
        again = _infer_relations(sketch)
        assert again == suggestions

    def test_reversed_creation_swaps_pair_order(self):
        sketch = _sketch()
        a = sketch.point(4.0 * mm, 0.0 * mm)
        b = sketch.point(14.0 * mm, 10.0 * mm)
        c = sketch.point(0.0 * mm, 0.0 * mm)
        d = sketch.point(10.0 * mm, 10.0 * mm)
        earlier = sketch.line(a, b)
        later = sketch.line(c, d)
        parallel = next(
            item for item in _infer_relations(sketch) if item.kind == 'parallel'
        )
        assert parallel.entities == (earlier, later)

    def test_sort_key_is_not_id(self):
        import kenforma.sketch._autoconstrain as ac

        source = Path(ac.__file__).read_text(encoding='utf-8')
        assert 'def _entity_sort_key' in source
        assert 'index_of.get(id(entity)' in source
        assert "id(entity))" not in source.split('def _entity_sort_key')[1].split(
            'def _ordered_pair')[0]


class TestDeepTrialCopy:
    def test_deepcopy_isolated_from_live_sketch(self):
        sketch = _sketch()
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        sketch.line(a, b, name='L')
        clone = _copy_sketch(sketch)
        assert clone is not sketch
        assert clone._constraints is not sketch._constraints
        assert clone._points is not sketch._points
        live = _ordered_entities(sketch)
        copied = _ordered_entities(clone)
        assert len(live) == len(copied)
        assert all(left is not right for left, right in zip(live, copied))
        clone.constrain(clone.horizontal(copied[-1]))
        assert sketch.n_constraints == 0
        assert clone.n_constraints == 1
        _infer_relations(sketch)
        assert sketch.n_constraints == 0

    def test_no_shallow_copy_fallback(self):
        import kenforma.sketch._autoconstrain as ac

        source = Path(ac.__file__).read_text(encoding='utf-8')
        assert 'copy.deepcopy' in source
        assert 'copy.copy(' not in source
        assert 'except TypeError' not in source.split('def _copy_sketch')[1].split(
            'def _bind_map')[0]


class TestNearDuplicateAndZeros:
    def test_three_point_cluster_is_transitive(self):
        sketch = _sketch()
        sketch.point(0.0 * mm, 0.0 * mm, name='P0')
        sketch.point(1.0e-7 * mm, 0.0 * mm, name='P1')
        sketch.point(0.0 * mm, 1.0e-7 * mm, name='P2')
        suggestions = _infer_relations(sketch)
        coinc = [item for item in suggestions if item.kind == 'coincident']
        assert len(coinc) == 2

    def test_zero_length_line_is_skipped(self):
        sketch = _sketch()
        a = sketch.point(1.0 * mm, 1.0 * mm, name='A')
        b = sketch.point(1.0 * mm, 1.0 * mm, name='B')
        sketch.line(a, b, name='Z')
        c = sketch.point(4.0 * mm, 1.0 * mm, name='C')
        d = sketch.point(8.0 * mm, 1.0 * mm, name='D')
        sketch.line(c, d, name='H')
        counts = _kinds(_infer_relations(sketch))
        assert counts['horizontal'] == 1
        names = {
            _names(item) for item in _infer_relations(sketch)
            if item.kind == 'horizontal'
        }
        assert ('H',) in names
        assert ('Z',) not in names

    def test_circle_circle_external_tangent(self):
        sketch = _sketch()
        o1 = sketch.point(0.0 * mm, 0.0 * mm, name='O1')
        o2 = sketch.point(10.0 * mm, 0.0 * mm, name='O2')
        sketch.circle(o1, 5.0 * mm, name='C1')
        sketch.circle(o2, 5.0 * mm, name='C2')
        counts = _kinds(_infer_relations(sketch))
        assert counts['tangent'] == 1
        assert 'concentric' not in counts


# ── A12 public infer_relations(tol=...) ──────────────────────────────────────


def _two_points(gap):
    sketch = _sketch()
    sketch.point(0.0 * mm, 0.0 * mm, name='A')
    sketch.point(gap, 0.0 * mm, name='B')
    return sketch


class TestPublicInferRelations:
    def test_default_equals_private_engine_on_existing_fixtures(self):
        raw = _sketch()
        _raw_rectangle(raw)
        rotated = _sketch()
        _rotated_rectangle(rotated)
        sloped = TestAngleTolerance()._sloped(0.5)
        cluster = _sketch()
        cluster.point(0.0 * mm, 0.0 * mm, name='P0')
        cluster.point(1.0e-7 * mm, 0.0 * mm, name='P1')
        cluster.point(0.0 * mm, 1.0e-7 * mm, name='P2')
        km = _sketch()
        km.point(0.0 * meter, 0.0 * meter, name='A')
        km.point(1.0e3 * meter, 0.0 * meter, name='B')
        km.point(0.0 * meter, 1.0e-4 * meter, name='C')
        for sketch in (raw, rotated, sloped, cluster, km):
            assert infer_relations(sketch) == _infer_relations(sketch)

    def test_fifty_um_gap_is_coincident_at_tenth_mm(self):
        sketch = _two_points(0.05 * mm)
        assert _kinds(infer_relations(sketch))['coincident'] == 0
        counts = _kinds(infer_relations(sketch, tol=0.1 * mm))
        assert counts['coincident'] == 1
        names = {_names(item) for item in infer_relations(sketch, tol=0.1 * mm)
                 if item.kind == 'coincident'}
        assert ('A', 'B') in names or ('B', 'A') in names

    def test_two_tenth_mm_gap_is_not_coincident_at_tenth_mm(self):
        sketch = _two_points(0.2 * mm)
        assert _kinds(infer_relations(sketch, tol=0.1 * mm))['coincident'] == 0
        assert infer_relations(sketch, tol=0.1 * mm) == infer_relations(sketch)

    def test_nonpositive_tol_is_refused(self):
        sketch = _two_points(0.05 * mm)
        with pytest.raises(ValueError, match=re.escape(_MSG_NONPOSITIVE_TOL)) as zero:
            infer_relations(sketch, tol=0.0 * mm)
        assert str(zero.value) == _MSG_NONPOSITIVE_TOL
        with pytest.raises(ValueError, match=re.escape(_MSG_NONPOSITIVE_TOL)) as neg:
            infer_relations(sketch, tol=-0.1 * mm)
        assert str(neg.value) == _MSG_NONPOSITIVE_TOL

    def test_non_length_tol_is_refused(self):
        sketch = _two_points(0.05 * mm)
        with pytest.raises(TypeError, match=re.escape(_MSG_NON_LENGTH_TOL)) as bare:
            infer_relations(sketch, tol=0.1)
        assert str(bare.value) == _MSG_NON_LENGTH_TOL
        with pytest.raises(TypeError, match=re.escape(_MSG_NON_LENGTH_TOL)) as ang:
            infer_relations(sketch, tol=0.1 * degree)
        assert str(ang.value) == _MSG_NON_LENGTH_TOL
