"""
tests/test_drawing_autodim_rules.py
====================================
Tests for Phase D4.2.b — diametral rule.

Pure-Python with synthetic catalogs and stub Drawings. The catalog
is the OCC-touching layer; rules consume catalogs, so they're
testable in the sandbox without OCC.

OCC-gated tests against the bracket fixture verify the rule runs
end-to-end on real catalog data.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.drawing.autodim import (
    DimensionIntent,
    CatalogNote,
    diametral_rule,
    FeatureCatalog,
    CylindricalFeature,
    HolePattern,
)
from kenforma.drawing.autodim._rules import (
    _view_look_direction,
    _pick_view_for_axis,
    _compute_diametral_pos,
    _diametral_code,
    _DIAMETRAL_DEFAULT_TOL_MM,
)


# ── Test helpers ──────────────────────────────────────────────────────────────

def _make_catalog(*, cylinders=(), linear_edges=(), hole_patterns=(),
                   part_name='test', bbox=(0, 0, 0, 100, 50, 10)):
    """Build a tiny FeatureCatalog for testing."""
    return FeatureCatalog(
        part_name=part_name,
        cylinders=tuple(cylinders),
        linear_edges=tuple(linear_edges),
        hole_patterns=tuple(hole_patterns),
        bbox=bbox,
    )


def _make_cyl(*, count=1, radius_mm=4.7625, axis=(0, 0, 1),
              face_ids=None, centroids=None):
    """Build a CylindricalFeature."""
    if face_ids is None:
        face_ids = tuple(f'Cut{i}.wall' for i in range(count))
    if centroids is None:
        centroids = tuple((i * 10.0, 5.0, 0.0) for i in range(count))
    return CylindricalFeature(
        named_faces=face_ids,
        radius_mm=radius_mm,
        axis=axis,
        centroids=centroids,
        bbox=(0, 0, 0, 1, 1, 1),
    )


def _make_view(projection='top', pos=(100, 100)):
    """Stub view: just enough surface for the rule."""
    return SimpleNamespace(projection=projection, pos=pos)


def _make_drawing(views=()):
    """Stub Drawing with the views attribute the rule reads."""
    return SimpleNamespace(views=list(views))


# ── _view_look_direction ──────────────────────────────────────────────────────

class TestViewLookDirection:

    def test_top_view_looks_down_z(self):
        v = _make_view(projection='top')
        assert _view_look_direction(v) == (0.0, 0.0, -1.0)

    def test_bottom_view_looks_up_z(self):
        v = _make_view(projection='bottom')
        assert _view_look_direction(v) == (0.0, 0.0, 1.0)

    def test_front_view_looks_along_y(self):
        v = _make_view(projection='front')
        assert _view_look_direction(v) == (0.0, 1.0, 0.0)

    def test_iso_returns_zero(self):
        # Non-orthographic projection has no principal-axis look dir.
        v = _make_view(projection='iso')
        assert _view_look_direction(v) == (0.0, 0.0, 0.0)


# ── _pick_view_for_axis ───────────────────────────────────────────────────────

class TestPickViewForAxis:

    def test_z_axis_picks_top_view(self):
        records = [('top', _make_view('top'), (0.0, 0.0, -1.0))]
        result = _pick_view_for_axis(records, (0.0, 0.0, 1.0))
        assert result is not None
        assert result[0] == 'top'

    def test_x_axis_picks_right_view(self):
        records = [
            ('top', _make_view('top'),     (0.0, 0.0, -1.0)),
            ('rt',  _make_view('right'),   (-1.0, 0.0, 0.0)),
        ]
        result = _pick_view_for_axis(records, (1.0, 0.0, 0.0))
        assert result is not None
        assert result[0] == 'rt'

    def test_no_matching_view_returns_none(self):
        # Only a top view; cylinder axis is X (perpendicular to top's
        # look direction). No match.
        records = [('top', _make_view('top'), (0.0, 0.0, -1.0))]
        result = _pick_view_for_axis(records, (1.0, 0.0, 0.0))
        assert result is None

    def test_iso_view_skipped(self):
        # Iso view's look direction is (0,0,0) — skipped, even if axes
        # might otherwise match by some interpretation.
        records = [('iso', _make_view('iso'), (0.0, 0.0, 0.0))]
        result = _pick_view_for_axis(records, (0.0, 0.0, 1.0))
        assert result is None


# ── _compute_diametral_pos ────────────────────────────────────────────────────

class TestComputeDiametralPos:

    def test_first_slot_upper_right(self):
        view = _make_view(pos=(100, 100))
        pos = _compute_diametral_pos(
            catalog_bbox=(0, 0, 0, 100, 50, 10),
            view=view, slot_index=0,
        )
        # Upper-right of the view → both coords increase.
        assert pos[0] > 100
        assert pos[1] > 100

    def test_second_slot_upper_left(self):
        view = _make_view(pos=(100, 100))
        pos = _compute_diametral_pos(
            catalog_bbox=(0, 0, 0, 100, 50, 10),
            view=view, slot_index=1,
        )
        assert pos[0] < 100
        assert pos[1] > 100

    def test_slot_rotation_through_four_quadrants(self):
        view = _make_view(pos=(0, 0))
        slots = [
            _compute_diametral_pos(
                catalog_bbox=(0, 0, 0, 100, 50, 10),
                view=view, slot_index=i,
            )
            for i in range(4)
        ]
        # All four slots should be in different quadrants.
        signs = {(pos[0] > 0, pos[1] > 0) for pos in slots}
        assert len(signs) == 4

    def test_fifth_slot_wraps_to_first(self):
        view = _make_view(pos=(0, 0))
        s0 = _compute_diametral_pos(
            catalog_bbox=(0, 0, 0, 100, 50, 10),
            view=view, slot_index=0,
        )
        s4 = _compute_diametral_pos(
            catalog_bbox=(0, 0, 0, 100, 50, 10),
            view=view, slot_index=4,
        )
        assert s0 == s4


# ── _diametral_code ───────────────────────────────────────────────────────────

class TestDiametralCode:

    def test_basic_snippet_structure(self):
        code = _diametral_code(
            drawing_var='d', part_var='part', view_var='top',
            face_id='Cut1.wall', pos=(150.0, 200.0),
            tolerance_mm=0.025,
        )
        assert 'd.annotate(DiametralDimension(' in code
        assert "circle=top.circle(part.named_face('Cut1.wall'))" in code
        assert 'pos=(150.000, 200.000)' in code
        assert 'BilateralTol(0.025)' in code

    def test_count_comment_included(self):
        code = _diametral_code(
            drawing_var='d', part_var='part', view_var='top',
            face_id='Cut1.wall', pos=(150.0, 200.0),
            tolerance_mm=0.025, count_comment='4× ⌀9.525 mm',
        )
        assert '# 4× ⌀9.525 mm' in code

    def test_default_comment_when_no_count(self):
        code = _diametral_code(
            drawing_var='d', part_var='part', view_var='top',
            face_id='Cut1.wall', pos=(150.0, 200.0),
            tolerance_mm=0.025,
        )
        assert '# (auto-dim)' in code


# ── diametral_rule end-to-end ─────────────────────────────────────────────────

class TestDiametralRule:

    def test_empty_catalog_returns_empty_intents(self):
        catalog = _make_catalog()
        drawing = _make_drawing(views=[_make_view('top')])
        intents, notes = diametral_rule(catalog, drawing=drawing)
        assert intents == []
        assert notes == []

    def test_single_cylinder_one_intent(self):
        cyl = _make_cyl(count=1, radius_mm=4.7625, axis=(0, 0, 1))
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])
        view_var_map = {id(view): 'top'}

        intents, notes = diametral_rule(
            catalog, drawing=drawing, view_var_map=view_var_map,
        )
        assert len(intents) == 1
        assert len(notes) == 0
        intent = intents[0]
        assert intent.kind == 'diametral'
        assert intent.priority == 1
        assert intent.view_name == 'top'
        assert intent.feature_refs == ('Cut0.wall',)

    def test_4_holes_collapsed_to_one_intent(self):
        # 4 identical holes share a CylindricalFeature → 1 dim.
        cyl = _make_cyl(count=4, radius_mm=4.7625, axis=(0, 0, 1))
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert len(intents) == 1
        assert '4× ⌀9.525' in intents[0].rationale or '4x' in intents[0].rationale.lower()

    def test_rationale_includes_diameter(self):
        cyl = _make_cyl(count=1, radius_mm=5.0)   # ⌀10.0
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert '10.000' in intents[0].rationale

    def test_snippet_comment_includes_diameter_for_singleton(self):
        # The pasted snippet's comment line should be self-explanatory.
        # Before the D4.2.e followup, singletons got "# (auto-dim)" with
        # no diameter — a reader of the .kendraw had no clue what was
        # being dimensioned without looking up the face. Now the
        # comment carries the diameter.
        cyl = _make_cyl(count=1, radius_mm=5.0)   # ⌀10.0
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        first_line = intents[0].suggested_code.split('\n')[0]
        assert '⌀10.000 mm' in first_line
        assert '(auto-dim)' in first_line

    def test_snippet_comment_includes_count_and_diameter_for_multihole(self):
        # The bracket case: 4 identical holes at ⌀9.525. Snippet
        # comment should include BOTH the count AND the diameter so
        # the pasted line reads as "# 4× ⌀9.525 mm (auto-dim)".
        cyl = _make_cyl(count=4, radius_mm=4.7625)   # ⌀9.525
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        first_line = intents[0].suggested_code.split('\n')[0]
        assert '4×' in first_line
        assert '⌀9.525 mm' in first_line
        assert '(auto-dim)' in first_line

    def test_snippet_includes_count_parameter_for_multihole(self):
        # The pasted snippet must include count=N so the rendered
        # callout reads 'N× ⌀X.XXX'. Without count, only the
        # representative hole would get the callout and the other
        # N-1 holes would render undimensioned.
        cyl = _make_cyl(count=4, radius_mm=4.7625)
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert 'count=4' in intents[0].suggested_code

    def test_snippet_omits_count_parameter_for_singleton(self):
        # count=1 is the default; emitting it explicitly would be
        # noise. Singleton snippets stay clean.
        cyl = _make_cyl(count=1, radius_mm=4.7625)
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert 'count=' not in intents[0].suggested_code

    def test_suggested_code_uses_correct_face_id(self):
        cyl = _make_cyl(
            count=4, radius_mm=4.7625,
            face_ids=('Cut1.wall', 'Cut2.wall', 'Cut3.wall', 'Cut4.wall'),
        )
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        # Representative face = alphabetically first = 'Cut1.wall'.
        assert "part.named_face('Cut1.wall')" in intents[0].suggested_code

    def test_drawing_var_and_part_var_in_snippet(self):
        cyl = _make_cyl()
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            drawing_var='dwg', part_var='bracket',
            view_var_map={id(view): 'top'},
        )
        code = intents[0].suggested_code
        assert 'dwg.annotate(' in code
        assert 'bracket.named_face(' in code

    def test_no_views_emits_warning(self):
        cyl = _make_cyl()
        catalog = _make_catalog(cylinders=[cyl])
        drawing = _make_drawing(views=[])

        intents, notes = diametral_rule(catalog, drawing=drawing)
        assert intents == []
        assert len(notes) == 1
        assert notes[0].severity == 'warning'
        assert 'no views' in notes[0].message.lower()

    def test_no_compatible_view_emits_warning(self):
        # Cylinder along X axis; only a top view (look dir Z) — no match.
        cyl = _make_cyl(axis=(1, 0, 0))
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, notes = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert intents == []
        assert len(notes) == 1
        assert 'circle' in notes[0].message.lower()

    def test_multiple_cylinders_get_different_slot_positions(self):
        # Two distinct cylindrical features (different radii) — both
        # along Z, both should land on the top view, but in different
        # quadrants.
        cyl_a = _make_cyl(radius_mm=4.0, face_ids=('A.wall',))
        cyl_b = _make_cyl(radius_mm=6.0, face_ids=('B.wall',))
        catalog = _make_catalog(cylinders=[cyl_a, cyl_b])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert len(intents) == 2
        # The two positions should differ (slot rotation).
        assert intents[0].suggested_pos != intents[1].suggested_pos

    def test_default_tolerance_in_snippet(self):
        cyl = _make_cyl()
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert f'BilateralTol({_DIAMETRAL_DEFAULT_TOL_MM})' in intents[0].suggested_code

    def test_fallback_view_name_when_not_in_map(self):
        # User didn't provide view_var_map — rule uses view_0 fallback.
        cyl = _make_cyl()
        catalog = _make_catalog(cylinders=[cyl])
        view = _make_view('top', pos=(100, 100))
        drawing = _make_drawing(views=[view])

        intents, _ = diametral_rule(catalog, drawing=drawing)
        assert intents[0].view_name == 'view_0'
        assert 'view_0.circle(' in intents[0].suggested_code


# ── DimensionIntent / CatalogNote dataclass smoke tests ───────────────────────

class TestDimensionIntentDataclass:

    def test_frozen(self):
        di = DimensionIntent(
            kind='diametral', feature_refs=('x',), view_name='top',
            priority=1, suggested_pos=(0, 0), rationale='', suggested_code='',
        )
        with pytest.raises(Exception):    # frozen → FrozenInstanceError
            di.priority = 2

    def test_fields_present(self):
        fields = set(DimensionIntent.__dataclass_fields__)
        assert fields == {
            'kind', 'feature_refs', 'view_name', 'priority',
            'suggested_pos', 'rationale', 'suggested_code',
        }


class TestCatalogNoteDataclass:

    def test_frozen(self):
        n = CatalogNote(severity='info', message='', feature_kind='linear')
        with pytest.raises(Exception):
            n.severity = 'warning'


# ── OCC-gated end-to-end on the bracket ───────────────────────────────────────

try:
    import OCC.Core  # noqa: F401
    OCC_AVAILABLE = True
except ImportError:
    OCC_AVAILABLE = False


@pytest.mark.occ
@pytest.mark.skipif(not OCC_AVAILABLE, reason='OCC not available')
class TestDiametralRuleOnBracket:
    """End-to-end: build the bracket's catalog, run the diametral rule,
    verify the output is a real DiametralDimension snippet for the 4
    holes."""

    @pytest.fixture
    def bracket_catalog(self):
        from pathlib import Path
        from kenforma.runner import KenformaRunner
        from kenforma.drawing.autodim import build_feature_catalog
        bracket_path = (Path(__file__).parent.parent
                        / 'examples' / 'bracket.kenforma')
        if not bracket_path.is_file():
            pytest.skip(f'bracket fixture not at {bracket_path}')
        result = KenformaRunner().run(str(bracket_path))
        if not result.success or result.part is None:
            pytest.skip(f'bracket fixture failed: {result.errors}')
        return build_feature_catalog(result.part)

    def test_bracket_emits_one_diametral(self, bracket_catalog):
        # 4 identical holes → 1 CylindricalFeature → 1 diametral dim.
        view = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[view])
        intents, notes = diametral_rule(
            bracket_catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert len(intents) == 1
        assert intents[0].kind == 'diametral'
        assert intents[0].priority == 1

    def test_bracket_diametral_uses_real_face_id(self, bracket_catalog):
        view = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[view])
        intents, _ = diametral_rule(
            bracket_catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        # Representative face is alphabetically first — 'Cut1.wall'
        # on the bracket (the HolePattern.instance_N variants come
        # after lexicographically).
        assert intents[0].feature_refs == ('Cut1.wall',)
        assert "part.named_face('Cut1.wall')" in intents[0].suggested_code

    def test_bracket_diametral_rationale_mentions_4x(self, bracket_catalog):
        view = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[view])
        intents, _ = diametral_rule(
            bracket_catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert '4×' in intents[0].rationale or '4x' in intents[0].rationale.lower()
        assert '9.525' in intents[0].rationale


# ── _axis_name_to_vec ─────────────────────────────────────────────────────────

class TestAxisNameToVec:

    def test_x(self):
        from kenforma.drawing.autodim._rules import _axis_name_to_vec
        assert _axis_name_to_vec('x') == (1.0, 0.0, 0.0)

    def test_y(self):
        from kenforma.drawing.autodim._rules import _axis_name_to_vec
        assert _axis_name_to_vec('y') == (0.0, 1.0, 0.0)

    def test_z(self):
        from kenforma.drawing.autodim._rules import _axis_name_to_vec
        assert _axis_name_to_vec('z') == (0.0, 0.0, 1.0)

    def test_unknown_returns_zero(self):
        from kenforma.drawing.autodim._rules import _axis_name_to_vec
        assert _axis_name_to_vec('q') == (0.0, 0.0, 0.0)


# ── _pick_view_perpendicular_to_axis ──────────────────────────────────────────

class TestPickViewPerpendicularToAxis:

    def test_z_edge_picks_top_or_front(self):
        from kenforma.drawing.autodim._rules import _pick_view_perpendicular_to_axis
        # Z-axis edge needs a view whose look_dir is perp to Z.
        # Top view looks along Z → NOT perpendicular.
        # Front view looks along Y → perpendicular ✓.
        records = [
            ('top',   _make_view('top'),   (0.0, 0.0, -1.0)),
            ('front', _make_view('front'), (0.0,  1.0, 0.0)),
        ]
        result = _pick_view_perpendicular_to_axis(records, (0.0, 0.0, 1.0))
        assert result is not None
        # Front comes second but is the first perpendicular.
        assert result[0] == 'front'

    def test_x_edge_picks_top(self):
        from kenforma.drawing.autodim._rules import _pick_view_perpendicular_to_axis
        # X-axis edge: top (look_dir Z) is perp ✓, front (look_dir Y)
        # is also perp ✓. First match wins.
        records = [
            ('top',   _make_view('top'),   (0.0, 0.0, -1.0)),
            ('front', _make_view('front'), (0.0,  1.0, 0.0)),
        ]
        result = _pick_view_perpendicular_to_axis(records, (1.0, 0.0, 0.0))
        assert result[0] == 'top'

    def test_no_perpendicular_view_returns_none(self):
        from kenforma.drawing.autodim._rules import _pick_view_perpendicular_to_axis
        # Right view (look_dir X) projects an X-axis edge to a point.
        records = [('right', _make_view('right'), (-1.0, 0.0, 0.0))]
        result = _pick_view_perpendicular_to_axis(records, (1.0, 0.0, 0.0))
        assert result is None

    def test_iso_view_skipped(self):
        from kenforma.drawing.autodim._rules import _pick_view_perpendicular_to_axis
        records = [('iso', _make_view('iso'), (0.0, 0.0, 0.0))]
        result = _pick_view_perpendicular_to_axis(records, (1.0, 0.0, 0.0))
        assert result is None


# ── _linear_code ──────────────────────────────────────────────────────────────

class TestLinearCode:

    def test_snippet_uses_both_face_ids(self):
        from kenforma.drawing.autodim._rules import _linear_code
        code = _linear_code(
            drawing_var='d', part_var='part', view_var='top',
            face_from='Boss1.bottom', face_to='Boss1.top',
            pos=(216.0, 100.0), tolerance_mm=0.13,
            axis='z', distance_mm=6.35,
        )
        assert "part.named_face('Boss1.bottom')" in code
        assert "part.named_face('Boss1.top')" in code

    def test_snippet_includes_axis_and_distance_comment(self):
        from kenforma.drawing.autodim._rules import _linear_code
        code = _linear_code(
            drawing_var='d', part_var='part', view_var='top',
            face_from='Boss1.bottom', face_to='Boss1.top',
            pos=(216.0, 100.0), tolerance_mm=0.13,
            axis='z', distance_mm=6.35,
        )
        assert 'Z-axis' in code
        assert '6.350' in code

    def test_snippet_uses_centroid_anchor(self):
        from kenforma.drawing.autodim._rules import _linear_code
        code = _linear_code(
            drawing_var='d', part_var='part', view_var='top',
            face_from='A', face_to='B', pos=(0, 0),
            tolerance_mm=0.13, axis='x', distance_mm=10.0,
        )
        # The centroid anchor is what makes parallel-face centroids
        # span the bbox-axis distance.
        assert "at='centroid'" in code

    def test_snippet_uses_bilateral_tolerance(self):
        from kenforma.drawing.autodim._rules import _linear_code
        code = _linear_code(
            drawing_var='d', part_var='part', view_var='top',
            face_from='A', face_to='B', pos=(0, 0),
            tolerance_mm=0.13, axis='x', distance_mm=10.0,
        )
        assert 'BilateralTol(0.13)' in code


# ── _compute_linear_pos ───────────────────────────────────────────────────────

class TestComputeLinearPos:

    def test_x_dim_goes_below_view(self):
        from kenforma.drawing.autodim._rules import _compute_linear_pos
        view = _make_view('top', pos=(216, 180))
        pos = _compute_linear_pos(
            catalog_bbox=(0, 0, 0, 100, 50, 10),
            view=view, edge_axis='x',
            view_look_dir=(0, 0, -1),
        )
        # X-axis dim: text below view.
        assert pos[0] == 216
        assert pos[1] < 180

    def test_y_dim_goes_right_of_view(self):
        from kenforma.drawing.autodim._rules import _compute_linear_pos
        view = _make_view('top', pos=(216, 180))
        pos = _compute_linear_pos(
            catalog_bbox=(0, 0, 0, 100, 50, 10),
            view=view, edge_axis='y',
            view_look_dir=(0, 0, -1),
        )
        # Y-axis dim: text right of view.
        assert pos[0] > 216
        assert pos[1] == 180

    def test_z_dim_goes_left_of_view(self):
        from kenforma.drawing.autodim._rules import _compute_linear_pos
        view = _make_view('front', pos=(216, 80))
        pos = _compute_linear_pos(
            catalog_bbox=(0, 0, 0, 100, 50, 10),
            view=view, edge_axis='z',
            view_look_dir=(0, 1, 0),
        )
        assert pos[0] < 216
        assert pos[1] == 80


# ── linear_rule end-to-end ────────────────────────────────────────────────────

def _make_linear_edge(*, axis='x', distance_mm=100.0,
                      faces=('Face.A', 'Face.B'),
                      dimensionable=True):
    """Build a LinearEdgeFeature."""
    from kenforma.drawing.autodim import LinearEdgeFeature
    return LinearEdgeFeature(
        named_faces=faces if dimensionable else None,
        axis=axis,
        distance_mm=distance_mm,
        dimensionable=dimensionable,
    )


class TestLinearRule:

    def test_empty_catalog_returns_empty(self):
        from kenforma.drawing.autodim import linear_rule
        catalog = _make_catalog()
        drawing = _make_drawing(views=[_make_view('top')])
        intents, notes = linear_rule(catalog, drawing=drawing)
        assert intents == []
        assert notes == []

    def test_one_dimensionable_edge_one_intent(self):
        from kenforma.drawing.autodim import linear_rule
        edge = _make_linear_edge(
            axis='z', distance_mm=6.35,
            faces=('Boss1.bottom', 'Boss1.top'),
            dimensionable=True,
        )
        catalog = _make_catalog(linear_edges=[edge])
        # Front view: look_dir Y is perpendicular to Z axis ✓
        view = _make_view('front', pos=(216, 80))
        drawing = _make_drawing(views=[view])

        intents, notes = linear_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'front'},
        )
        assert len(intents) == 1
        assert len(notes) == 0
        assert intents[0].kind == 'linear'
        assert intents[0].priority == 1
        assert intents[0].view_name == 'front'
        assert intents[0].feature_refs == ('Boss1.bottom', 'Boss1.top')

    def test_unaddressable_edge_emits_note_not_intent(self):
        from kenforma.drawing.autodim import linear_rule
        edge = _make_linear_edge(
            axis='x', distance_mm=152.4, dimensionable=False,
        )
        catalog = _make_catalog(linear_edges=[edge])
        view = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[view])

        intents, notes = linear_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'top'},
        )
        assert intents == []
        assert len(notes) == 1
        assert notes[0].severity == 'info'
        assert '152.400' in notes[0].message
        assert 'named-face' in notes[0].message.lower()

    def test_mixed_edges_three_axes(self):
        from kenforma.drawing.autodim import linear_rule
        # The bracket pattern: Z dimensionable, X and Y not.
        edges = [
            _make_linear_edge(axis='x', distance_mm=152.4, dimensionable=False),
            _make_linear_edge(axis='y', distance_mm=101.6, dimensionable=False),
            _make_linear_edge(
                axis='z', distance_mm=6.35,
                faces=('Boss1.bottom', 'Boss1.top'),
                dimensionable=True,
            ),
        ]
        catalog = _make_catalog(linear_edges=edges)
        # Need a view that's perpendicular to Z for the dimensionable edge.
        top   = _make_view('top',   pos=(216, 220))
        front = _make_view('front', pos=(216, 80))
        drawing = _make_drawing(views=[top, front])

        intents, notes = linear_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top', id(front): 'front'},
        )
        # 1 intent for Z, 2 notes for X and Y.
        assert len(intents) == 1
        assert intents[0].feature_refs == ('Boss1.bottom', 'Boss1.top')
        assert len(notes) == 2
        # Notes should mention the right axes and distances.
        joined = ' '.join(n.message for n in notes)
        assert '152.400' in joined and 'X-axis' in joined
        assert '101.600' in joined and 'Y-axis' in joined

    def test_no_perpendicular_view_emits_warning(self):
        from kenforma.drawing.autodim import linear_rule
        # Z-axis edge but only a top view (look_dir Z, not perp to Z).
        edge = _make_linear_edge(
            axis='z', distance_mm=6.35,
            faces=('Boss1.bottom', 'Boss1.top'),
            dimensionable=True,
        )
        catalog = _make_catalog(linear_edges=[edge])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, notes = linear_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        assert intents == []
        assert len(notes) == 1
        assert notes[0].severity == 'warning'
        assert 'no view' in notes[0].message.lower()

    def test_rationale_includes_distance_and_faces(self):
        from kenforma.drawing.autodim import linear_rule
        edge = _make_linear_edge(
            axis='z', distance_mm=6.35,
            faces=('Boss1.bottom', 'Boss1.top'),
            dimensionable=True,
        )
        catalog = _make_catalog(linear_edges=[edge])
        view = _make_view('front', pos=(216, 80))
        drawing = _make_drawing(views=[view])

        intents, _ = linear_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'front'},
        )
        rationale = intents[0].rationale
        assert '6.350' in rationale
        assert 'Boss1.bottom' in rationale
        assert 'Boss1.top' in rationale

    def test_drawing_var_propagates_to_snippet(self):
        from kenforma.drawing.autodim import linear_rule
        edge = _make_linear_edge(
            axis='z', distance_mm=6.35,
            faces=('A', 'B'), dimensionable=True,
        )
        catalog = _make_catalog(linear_edges=[edge])
        view = _make_view('front', pos=(216, 80))
        drawing = _make_drawing(views=[view])

        intents, _ = linear_rule(
            catalog, drawing=drawing,
            drawing_var='dwg', part_var='myPart',
            view_var_map={id(view): 'front'},
        )
        assert 'dwg.annotate(' in intents[0].suggested_code
        assert 'myPart.named_face(' in intents[0].suggested_code

    def test_default_tolerance_in_snippet(self):
        from kenforma.drawing.autodim import linear_rule
        from kenforma.drawing.autodim._rules import _LINEAR_DEFAULT_TOL_MM
        edge = _make_linear_edge(
            axis='z', distance_mm=6.35,
            faces=('A', 'B'), dimensionable=True,
        )
        catalog = _make_catalog(linear_edges=[edge])
        view = _make_view('front', pos=(216, 80))
        drawing = _make_drawing(views=[view])

        intents, _ = linear_rule(
            catalog, drawing=drawing,
            view_var_map={id(view): 'front'},
        )
        assert f'BilateralTol({_LINEAR_DEFAULT_TOL_MM})' in intents[0].suggested_code


# ── OCC-gated linear-rule tests on the bracket ────────────────────────────────

@pytest.mark.occ
@pytest.mark.skipif(not OCC_AVAILABLE, reason='OCC not available')
class TestLinearRuleOnBracket:
    """End-to-end: build the bracket's catalog, run the linear rule,
    verify all three bbox axes get real dims. X and Y used to fall
    out as info notes ("consider adding named-face aliases"); since
    097a098 taught expected_attrs to predict side_N face geometry
    from the sketch's line chain, the Boss1.side_N faces bind to OCC
    faces and both spans are dimensionable."""

    @pytest.fixture
    def bracket_catalog(self):
        from pathlib import Path
        from kenforma.runner import KenformaRunner
        from kenforma.drawing.autodim import build_feature_catalog
        bracket_path = (Path(__file__).parent.parent
                        / 'examples' / 'bracket.kenforma')
        if not bracket_path.is_file():
            pytest.skip(f'bracket fixture not at {bracket_path}')
        result = KenformaRunner().run(str(bracket_path))
        if not result.success or result.part is None:
            pytest.skip(f'bracket fixture failed: {result.errors}')
        return build_feature_catalog(result.part)

    def test_bracket_z_emits_intent(self, bracket_catalog):
        from kenforma.drawing.autodim import linear_rule
        # Need a view perpendicular to Z — front works.
        front = _make_view('front', pos=(216, 80))
        drawing = _make_drawing(views=[front])
        intents, notes = linear_rule(
            bracket_catalog, drawing=drawing,
            view_var_map={id(front): 'front'},
        )
        # 1 intent for the dimensionable Z edge.
        z_intents = [i for i in intents if 'Z' in i.rationale]
        assert len(z_intents) == 1
        assert 'Boss1.bottom' in z_intents[0].feature_refs
        assert 'Boss1.top' in z_intents[0].feature_refs

    def test_bracket_xy_emit_linear_intents(self, bracket_catalog):
        from kenforma.drawing.autodim import linear_rule
        # Both bbox spans need a view perpendicular to their axis:
        # the top view carries X and Y, the front view carries Z.
        top   = _make_view('top',   pos=(216, 220))
        front = _make_view('front', pos=(216, 80))
        drawing = _make_drawing(views=[top, front])
        intents, notes = linear_rule(
            bracket_catalog, drawing=drawing,
            view_var_map={id(top): 'top', id(front): 'front'},
        )
        # X (152.4), Y (101.6) and Z (6.35) are all dimensionable —
        # no notes of any severity.
        assert notes == []
        assert len(intents) == 3
        assert {i.kind for i in intents} == {'linear'}
        assert {i.priority for i in intents} == {1}

        by_refs = {i.feature_refs: i for i in intents}
        # named_faces is (geometric_low, geometric_high) since c120e95.
        x_dim = by_refs[('Boss1.side_3', 'Boss1.side_1')]
        y_dim = by_refs[('Boss1.side_0', 'Boss1.side_2')]
        z_dim = by_refs[('Boss1.bottom', 'Boss1.top')]

        assert 'X-axis bbox dimension (152.400 mm)' in x_dim.rationale
        assert 'Y-axis bbox dimension (101.600 mm)' in y_dim.rationale
        assert 'Z-axis bbox dimension (6.350 mm)'   in z_dim.rationale

        # The X/Y spans read off the top view, Z off the front view.
        assert x_dim.view_name == 'top'
        assert y_dim.view_name == 'top'
        assert z_dim.view_name == 'front'

        # Each snippet anchors both named faces through the view it
        # lives on, at the centroid.
        for dim, faces in ((x_dim, ('Boss1.side_3', 'Boss1.side_1')),
                           (y_dim, ('Boss1.side_0', 'Boss1.side_2')),
                           (z_dim, ('Boss1.bottom', 'Boss1.top'))):
            for face in faces:
                assert f"named_face({face!r})" in dim.suggested_code
            assert dim.suggested_code.count("at='centroid'") == 2


# ── baseline_rule end-to-end ──────────────────────────────────────────────────

def _make_hole_pattern(*, n_holes=4, spacing_mm=38.1, axis='x',
                       face_id_prefix='Hole'):
    """Build a HolePattern with N holes evenly spaced along ``axis``."""
    from kenforma.drawing.autodim import CylindricalFeature, HolePattern
    face_ids = tuple(f'{face_id_prefix}{i}.wall' for i in range(n_holes))
    # Centroids along the chosen axis.
    centroids = []
    for i in range(n_holes):
        if axis == 'x':
            c = (i * spacing_mm, 10.0, 0.0)
        elif axis == 'y':
            c = (10.0, i * spacing_mm, 0.0)
        else:
            c = (10.0, 5.0, i * spacing_mm)
        centroids.append(c)
    cyl = CylindricalFeature(
        named_faces=face_ids,
        radius_mm=4.7625,
        axis=(0, 0, 1) if axis != 'z' else (1, 0, 0),
        centroids=tuple(centroids),
        bbox=(0, 0, 0, 0, 0, 0),
    )
    spacings = tuple([spacing_mm] * (n_holes - 1))
    return HolePattern(
        cylinders=(cyl,), pattern_axis=axis, spacings_mm=spacings,
    )


class TestBaselineRule:

    def test_empty_catalog_returns_empty(self):
        from kenforma.drawing.autodim import baseline_rule
        catalog = _make_catalog()
        drawing = _make_drawing(views=[_make_view('top')])
        intents, notes = baseline_rule(catalog, drawing=drawing)
        assert intents == []
        assert notes == []

    def test_four_holes_emits_three_dims(self):
        from kenforma.drawing.autodim import baseline_rule
        pattern = _make_hole_pattern(n_holes=4, axis='x')
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, notes = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        assert len(intents) == 3    # N-1 baseline dims for N holes
        assert len(notes) == 0
        for i in intents:
            assert i.kind == 'baseline'
            assert i.priority == 1
            assert i.view_name == 'top'

    def test_levels_increment(self):
        from kenforma.drawing.autodim import baseline_rule
        pattern = _make_hole_pattern(n_holes=4, axis='x')
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, _ = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # Levels should be 0, 1, 2 in suggested_code.
        for i, intent in enumerate(intents):
            assert f'level={i}' in intent.suggested_code

    def test_cumulative_distances_correct(self):
        from kenforma.drawing.autodim import baseline_rule
        # 4 holes spaced 38.1 mm → cumulative 38.1, 76.2, 114.3.
        pattern = _make_hole_pattern(n_holes=4, spacing_mm=38.1, axis='x')
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, _ = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # Rationale text should mention 38.100 / 76.200 / 114.300.
        rationales = [i.rationale for i in intents]
        assert any('38.100' in r for r in rationales)
        assert any('76.200' in r for r in rationales)
        assert any('114.300' in r for r in rationales)

    def test_origin_is_leftmost_hole(self):
        from kenforma.drawing.autodim import baseline_rule
        pattern = _make_hole_pattern(
            n_holes=3, spacing_mm=20.0, axis='x',
            face_id_prefix='Hole',
        )
        # The pattern's underlying centroids are at x=0, 20, 40.
        # Origin should be 'Hole0.wall' (smallest x).
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, _ = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # Every intent uses Hole0 as origin.
        for i in intents:
            assert "named_face('Hole0.wall')" in i.suggested_code
            assert i.feature_refs[0] == 'Hole0.wall'

    def test_feature_face_progresses_along_axis(self):
        from kenforma.drawing.autodim import baseline_rule
        pattern = _make_hole_pattern(n_holes=3, axis='x')
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, _ = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # First intent's feature should be Hole1, second's Hole2.
        assert intents[0].feature_refs[1] == 'Hole1.wall'
        assert intents[1].feature_refs[1] == 'Hole2.wall'

    def test_alphabetic_face_order_re_sorted_to_geometric(self):
        # The CylindricalFeature stores named_faces sorted
        # alphabetically; the rule must re-sort to geometric order
        # along the pattern axis. With prefixes like 'Cut1.wall' and
        # 'HolePattern.instance_1.Cut1.wall', alphabetical and
        # geometric order differ.
        from kenforma.drawing.autodim import (
            baseline_rule, CylindricalFeature, HolePattern,
        )
        cyl = CylindricalFeature(
            named_faces=(
                'Cut1.wall',    # alphabetically first
                'HolePattern.instance_1.Cut1.wall',
                'HolePattern.instance_2.Cut1.wall',
                'HolePattern.instance_3.Cut1.wall',
            ),
            radius_mm=4.7625,
            axis=(0, 0, 1),
            centroids=(
                # Geometrically: Cut1 at x=19.05 (smallest), instances
                # at 57.15/95.25/133.35.
                (19.05, 19.05, 6.35),
                (57.15, 19.05, 6.35),
                (95.25, 19.05, 6.35),
                (133.35, 19.05, 6.35),
            ),
            bbox=(0, 0, 0, 0, 0, 0),
        )
        pattern = HolePattern(
            cylinders=(cyl,), pattern_axis='x',
            spacings_mm=(38.1, 38.1, 38.1),
        )
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, _ = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # The leftmost hole is Cut1 (x=19.05); it's the origin.
        for i in intents:
            assert i.feature_refs[0] == 'Cut1.wall'
        # The feature faces should progress geometrically.
        assert intents[0].feature_refs[1] == 'HolePattern.instance_1.Cut1.wall'
        assert intents[1].feature_refs[1] == 'HolePattern.instance_2.Cut1.wall'
        assert intents[2].feature_refs[1] == 'HolePattern.instance_3.Cut1.wall'

    def test_no_perpendicular_view_emits_warning(self):
        from kenforma.drawing.autodim import baseline_rule
        # X-axis pattern but only a right view (look_dir X — not perp).
        pattern = _make_hole_pattern(n_holes=4, axis='x')
        catalog = _make_catalog(hole_patterns=[pattern])
        right = _make_view('right', pos=(300, 180))
        drawing = _make_drawing(views=[right])

        intents, notes = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(right): 'right'},
        )
        assert intents == []
        assert len(notes) == 1
        assert notes[0].severity == 'warning'

    def test_two_hole_pattern_emits_one_dim(self):
        from kenforma.drawing.autodim import baseline_rule
        pattern = _make_hole_pattern(n_holes=2, axis='x')
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, _ = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        assert len(intents) == 1
        assert intents[0].feature_refs == ('Hole0.wall', 'Hole1.wall')

    def test_drawing_var_propagates_to_snippet(self):
        from kenforma.drawing.autodim import baseline_rule
        pattern = _make_hole_pattern(n_holes=3, axis='x')
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, _ = baseline_rule(
            catalog, drawing=drawing,
            drawing_var='dwg', part_var='myPart',
            view_var_map={id(top): 'top'},
        )
        for i in intents:
            assert 'dwg.annotate(' in i.suggested_code
            assert 'myPart.named_face(' in i.suggested_code

    def test_default_tolerance_in_snippet(self):
        from kenforma.drawing.autodim import baseline_rule
        from kenforma.drawing.autodim._rules import _BASELINE_DEFAULT_TOL_MM
        pattern = _make_hole_pattern(n_holes=3, axis='x')
        catalog = _make_catalog(hole_patterns=[pattern])
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])

        intents, _ = baseline_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        for i in intents:
            assert f'BilateralTol({_BASELINE_DEFAULT_TOL_MM})' in i.suggested_code


# ── OCC-gated baseline-rule tests on the bracket ──────────────────────────────

@pytest.mark.occ
@pytest.mark.skipif(not OCC_AVAILABLE, reason='OCC not available')
class TestBaselineRuleOnBracket:
    """End-to-end on the bracket's 4-hole pattern."""

    @pytest.fixture
    def bracket_catalog(self):
        from pathlib import Path
        from kenforma.runner import KenformaRunner
        from kenforma.drawing.autodim import build_feature_catalog
        bracket_path = (Path(__file__).parent.parent
                        / 'examples' / 'bracket.kenforma')
        if not bracket_path.is_file():
            pytest.skip(f'bracket fixture not at {bracket_path}')
        result = KenformaRunner().run(str(bracket_path))
        if not result.success or result.part is None:
            pytest.skip(f'bracket fixture failed: {result.errors}')
        return build_feature_catalog(result.part)

    def test_bracket_emits_three_baselines(self, bracket_catalog):
        from kenforma.drawing.autodim import baseline_rule
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, notes = baseline_rule(
            bracket_catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # 4 holes → 3 baseline dims.
        assert len(intents) == 3
        for i in intents:
            assert i.kind == 'baseline'

    def test_bracket_baseline_origin_is_cut1(self, bracket_catalog):
        from kenforma.drawing.autodim import baseline_rule
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, _ = baseline_rule(
            bracket_catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # Geometrically leftmost is Cut1 (x=19.05).
        for i in intents:
            assert i.feature_refs[0] == 'Cut1.wall'

    def test_bracket_baseline_distances_are_multiples_of_spacing(
        self, bracket_catalog,
    ):
        from kenforma.drawing.autodim import baseline_rule
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, _ = baseline_rule(
            bracket_catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # 38.1, 76.2, 114.3 in rationales.
        rationales = [i.rationale for i in intents]
        assert any('38.100' in r for r in rationales)
        assert any('76.200' in r for r in rationales)
        assert any('114.300' in r for r in rationales)


# ── pattern_position_rule ────────────────────────────────────────────────────

def _make_linear_edge_dim(*, axis, distance_mm, faces=('Side.A', 'Side.B')):
    """Build a dimensionable LinearEdgeFeature."""
    from kenforma.drawing.autodim import LinearEdgeFeature
    return LinearEdgeFeature(
        named_faces=faces, axis=axis, distance_mm=distance_mm,
        dimensionable=True,
    )


def _make_linear_edge_undim(*, axis, distance_mm):
    """Build an unaddressable LinearEdgeFeature (no named faces)."""
    from kenforma.drawing.autodim import LinearEdgeFeature
    return LinearEdgeFeature(
        named_faces=None, axis=axis, distance_mm=distance_mm,
        dimensionable=False,
    )


def _make_pattern(*, n_holes=4, axis='x', spacing_mm=38.1,
                  first_hole_offset=19.05, off_axis_offset=19.05):
    """Build a HolePattern with the bracket-like geometry."""
    from kenforma.drawing.autodim import CylindricalFeature, HolePattern
    face_ids = (
        'Cut1.wall',
        *[f'HolePattern.instance_{i}.Cut1.wall' for i in range(1, n_holes)],
    )
    centroids = []
    for i in range(n_holes):
        if axis == 'x':
            c = (first_hole_offset + i * spacing_mm,
                 off_axis_offset, 0.0)
        elif axis == 'y':
            c = (off_axis_offset,
                 first_hole_offset + i * spacing_mm, 0.0)
        else:
            c = (off_axis_offset, 0.0,
                 first_hole_offset + i * spacing_mm)
        centroids.append(c)
    cyl = CylindricalFeature(
        named_faces=face_ids,
        radius_mm=4.7625,
        axis=(0, 0, 1) if axis != 'z' else (1, 0, 0),
        centroids=tuple(centroids),
        bbox=(0, 0, 0, 0, 0, 0),
    )
    spacings = tuple([spacing_mm] * (n_holes - 1))
    return HolePattern(
        cylinders=(cyl,), pattern_axis=axis, spacings_mm=spacings,
    )


class TestPatternPositionRule:

    def test_empty_catalog_returns_empty(self):
        from kenforma.drawing.autodim import pattern_position_rule
        catalog = _make_catalog()
        drawing = _make_drawing(views=[_make_view('top')])
        intents, notes = pattern_position_rule(catalog, drawing=drawing)
        assert intents == []
        assert notes == []

    def test_bracket_pattern_emits_two_intents(self):
        # Standard bracket: X-axis 4-hole pattern, all 3 edges dimensionable.
        from kenforma.drawing.autodim import pattern_position_rule
        pattern = _make_pattern(n_holes=4, axis='x')
        edges = [
            _make_linear_edge_dim(axis='x', distance_mm=152.4,
                                  faces=('Boss1.side_0', 'Boss1.side_2')),
            _make_linear_edge_dim(axis='y', distance_mm=101.6,
                                  faces=('Boss1.side_1', 'Boss1.side_3')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, notes = pattern_position_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # 2 intents: one for X (pattern axis), one for Y (off-axis row).
        assert len(intents) == 2
        # Emitted as BaselineDimensions, not LinearDimensions. A
        # position dimension has to measure ALONG its axis — "the first
        # hole sits 19.05 mm in from this edge" — and LinearDimension
        # measures straight-line distance between its anchors. The
        # datum edge and the hole centre differ on two axes, so a
        # LinearDimension between them renders the diagonal (26.941 mm
        # on the bracket), not the 19.050 mm the dimension means.
        # BaselineDimension takes an axis and measures along it, which
        # is also how Y14.5 §1.8.15 locates a feature from a datum.
        assert all(i.kind == 'baseline' for i in intents)
        assert all(i.priority == 1 for i in intents)
        for i in intents:
            assert 'BaselineDimension' in i.suggested_code
            assert "axis=" in i.suggested_code

    def test_first_intent_anchors_to_first_hole(self):
        from kenforma.drawing.autodim import pattern_position_rule
        pattern = _make_pattern(n_holes=4, axis='x')
        edges = [
            _make_linear_edge_dim(axis='x', distance_mm=152.4,
                                  faces=('Boss1.side_0', 'Boss1.side_2')),
            _make_linear_edge_dim(axis='y', distance_mm=101.6,
                                  faces=('Boss1.side_1', 'Boss1.side_3')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, _ = pattern_position_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # Every intent should reference Cut1.wall (the first/leftmost hole).
        for i in intents:
            assert 'Cut1.wall' in i.feature_refs

    def test_intents_reference_side_faces(self):
        from kenforma.drawing.autodim import pattern_position_rule
        pattern = _make_pattern(n_holes=4, axis='x')
        edges = [
            _make_linear_edge_dim(axis='x', distance_mm=152.4,
                                  faces=('Boss1.side_0', 'Boss1.side_2')),
            _make_linear_edge_dim(axis='y', distance_mm=101.6,
                                  faces=('Boss1.side_1', 'Boss1.side_3')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, _ = pattern_position_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # Each intent should reference a Boss1.side_N face.
        for i in intents:
            side_refs = [r for r in i.feature_refs
                         if r.startswith('Boss1.side_')]
            assert len(side_refs) == 1

    def test_undimensionable_along_edge_emits_note(self):
        # Pattern exists but the X-edge isn't named-face-addressable.
        from kenforma.drawing.autodim import pattern_position_rule
        pattern = _make_pattern(n_holes=4, axis='x')
        edges = [
            _make_linear_edge_undim(axis='x', distance_mm=152.4),
            _make_linear_edge_dim(axis='y', distance_mm=101.6,
                                  faces=('Boss1.side_1', 'Boss1.side_3')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, notes = pattern_position_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # Only 1 intent now (Y), plus 1 info note about the missing X.
        assert len(intents) == 1
        info_notes = [n for n in notes if n.severity == 'info']
        assert len(info_notes) == 1
        assert 'X-axis' in info_notes[0].message or 'X' in info_notes[0].message

    def test_no_view_perpendicular_to_pattern_axis_warns(self):
        # X-axis pattern but only a 'right' view (look_dir = X, not perp).
        from kenforma.drawing.autodim import pattern_position_rule
        pattern = _make_pattern(n_holes=4, axis='x')
        edges = [
            _make_linear_edge_dim(axis='x', distance_mm=152.4,
                                  faces=('Boss1.side_0', 'Boss1.side_2')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        right = _make_view('right', pos=(216, 180))
        drawing = _make_drawing(views=[right])
        intents, notes = pattern_position_rule(
            catalog, drawing=drawing,
            view_var_map={id(right): 'right'},
        )
        assert intents == []
        warn_notes = [n for n in notes if n.severity == 'warning']
        assert len(warn_notes) >= 1

    def test_singleton_pattern_skipped(self):
        # Pattern with only 1 hole (technically not a pattern). Rule
        # skips it because pattern.count < 2.
        from kenforma.drawing.autodim import pattern_position_rule
        pattern = _make_pattern(n_holes=1, axis='x')
        edges = [
            _make_linear_edge_dim(axis='x', distance_mm=152.4,
                                  faces=('Boss1.side_0', 'Boss1.side_2')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, notes = pattern_position_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        # Singleton: rule emits nothing.
        assert intents == []
        assert notes == []

    def test_y_axis_pattern_produces_off_x_dim(self):
        # Pattern along Y → along-axis dim is Y, off-axis is X.
        from kenforma.drawing.autodim import pattern_position_rule
        pattern = _make_pattern(n_holes=3, axis='y', spacing_mm=25.0,
                                first_hole_offset=10.0, off_axis_offset=15.0)
        edges = [
            _make_linear_edge_dim(axis='x', distance_mm=100.0,
                                  faces=('Boss1.side_0', 'Boss1.side_2')),
            _make_linear_edge_dim(axis='y', distance_mm=100.0,
                                  faces=('Boss1.side_1', 'Boss1.side_3')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, _ = pattern_position_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        assert len(intents) == 2
        # One intent's snippet should have 'Y-axis', the other 'X-axis'.
        comments = [i.suggested_code.split('\n')[0] for i in intents]
        joined = ' '.join(comments)
        assert 'X-axis' in joined
        assert 'Y-axis' in joined

    def test_default_tolerance_in_snippet(self):
        from kenforma.drawing.autodim import pattern_position_rule
        from kenforma.drawing.autodim._rules import (
            _PATTERN_POSITION_DEFAULT_TOL_MM,
        )
        pattern = _make_pattern(n_holes=4, axis='x')
        edges = [
            _make_linear_edge_dim(axis='x', distance_mm=152.4,
                                  faces=('Boss1.side_0', 'Boss1.side_2')),
            _make_linear_edge_dim(axis='y', distance_mm=101.6,
                                  faces=('Boss1.side_1', 'Boss1.side_3')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, _ = pattern_position_rule(
            catalog, drawing=drawing,
            view_var_map={id(top): 'top'},
        )
        for i in intents:
            assert f'BilateralTol({_PATTERN_POSITION_DEFAULT_TOL_MM})' in i.suggested_code

    def test_drawing_var_propagates(self):
        from kenforma.drawing.autodim import pattern_position_rule
        pattern = _make_pattern(n_holes=4, axis='x')
        edges = [
            _make_linear_edge_dim(axis='x', distance_mm=152.4,
                                  faces=('Boss1.side_0', 'Boss1.side_2')),
            _make_linear_edge_dim(axis='y', distance_mm=101.6,
                                  faces=('Boss1.side_1', 'Boss1.side_3')),
        ]
        catalog = _make_catalog(
            hole_patterns=[pattern], linear_edges=edges,
        )
        top = _make_view('top', pos=(216, 180))
        drawing = _make_drawing(views=[top])
        intents, _ = pattern_position_rule(
            catalog, drawing=drawing,
            drawing_var='dwg', part_var='myPart',
            view_var_map={id(top): 'top'},
        )
        for i in intents:
            assert 'dwg.annotate(' in i.suggested_code
            assert 'myPart.named_face(' in i.suggested_code
