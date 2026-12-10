"""
tests/test_bracket_is_not_filletable.py
=======================================
Both reasons the bracket carried no fillet, and the fact that neither
is left.

`docs/handoffs/seat-kernel-2026-09-09.md` §7 item 2 names one blocker:
the SDF viewport draws a constrained-line host as its sketch's *bounding
box* and refuses to round that, so re-spelling `flange_profile` as one
`sk.polyline` would unblock the fillet. That half is true. There was a
second the note does not mention, found when the re-spelling was
attempted (#383) and closed since — so this file now records one live
blocker and one that is history, and says which is which. Both are
history now.

**Blocker 1, the viewport — closed too.** `Boss1` is four constrained
`sk.line` calls, and the emitter used to draw that as the sketch's
bounding box and refuse to round it. It reads the chain as the profile
now (#396, `tests/test_gl_compiler_line_chain.py`), so the refusal is
gone on the shipped spelling and the re-spelling's costs below are costs
with nothing left to buy.

**Blocker 2, the hole rims — closed.** Whole-face rounding takes every
edge of the named face, and the bracket's four bolt holes go *through*
the plate, so each cap carries four hole rims as well as the four
outline edges. OCC rounds a rim into a **torus**, which `side_<i>` had
no name for: eight rounding faces built, **four** named. That is what
kept a fillet out of the example even once the viewport would draw one.

`propagate_rounding` now names them —
`Boss1.top.HolePattern.instance_2.Cut1.rim.fillet` and its three
siblings — so both caps are eight for eight. The naming, the spelling
and every case it refuses live in
`tests/test_rounded_rim_names.py`; what this file keeps is the
bracket-shaped end of it, because the bracket is the part the counts
were measured on.

So **neither blocker is left**. This file's own instruction, in
`TestBothCapsCarryTheHoleRims` below, is what follows from that: *"if
the named count rises to eight, a rim naming scheme landed and the
bracket should gain its fillet."* It has, and it should — measured on
this tree, `Boss1.top` names eight rounding faces and the viewport
compiles the rounding. Adding it is a `part.fillet(...)` line in
`examples/bracket.kenforma` and a moved `'bracket'` row in
`EXAMPLE_HASHES`, both seat 1's, and the `built == named` rule it has to
satisfy is asserted against a real B-rep, so it wants the OCC tier.

What this file is for from here is keeping both closed. The
re-spelling's costs in the last section are unchanged and now buy
nothing at all, which is the argument against ever paying them.

Reads `kenforma/ui/gl/compiler.py` and `kenforma/ui/sketch_dimension.py`
(seat 4's and seat 5's) but changes neither: the refusals and the
dimensions are what is being measured.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner

EXAMPLE = Path(__file__).parent.parent / 'examples' / 'bracket.kenforma'

#: An edge break a reviewer would accept on a 1/4" plate, and far clear
#: of the holes: the nearest hole edge is 0.5625" from the plate edge,
#: so the viewport's own seam rule is not what refuses any of this.
PROBE_RADIUS_IN = 0.0625

#: The rectangle is `flange_profile` spelled as one call instead of four
#: constrained lines. Same four corners, same winding.
POLYLINE_PROFILE = """@part.sketch(part.XY_plane)
def flange_profile(sk):
    sk.polyline([
        (0.0 * inch, 0.0 * inch),
        (WIDTH,      0.0 * inch),
        (WIDTH,      HEIGHT),
        (0.0 * inch, HEIGHT),
    ], name='outline')
    return sk
"""


def _source(*, polyline: bool, fillet: str | None) -> str:
    """The shipped example, optionally re-spelled and optionally rounded.

    Built from the example's own text rather than from a lookalike
    fixture, so what is measured is the shipped part.
    """
    source = EXAMPLE.read_text(encoding='utf-8')
    if polyline:
        head = source.index('@part.sketch(part.XY_plane)\n'
                            'def flange_profile(sk):')
        tail = source.index('# ── Feature 1:')
        source = source[:head] + POLYLINE_PROFILE + '\n' + source[tail:]
    if fillet is not None:
        source += (f"\npart.fillet(part.named_face({fillet!r}), "
                   f"radius={PROBE_RADIUS_IN} * inch, name='EdgeBreak')\n")
    return source


def _build(tmp_path, *, polyline=False, fillet=None):
    path = tmp_path / 'probe.kenforma'
    path.write_text(_source(polyline=polyline, fillet=fillet),
                    encoding='utf-8')
    result = KenformaRunner().run(str(path))
    assert result.success, result.errors
    return result.part


# ── Blocker 1: the viewport, and what clears it ──────────────────────────────


class TestTheViewportDrawsTheShippedProfile:
    """**Blocker 1 is cleared, and not by the re-spelling.**

    This class asserted that a fillet on the shipped bracket raised
    `FeatureBuildError` ("as the bounding box of its sketch") and that
    re-spelling as a polyline was what cleared it. Both were true when
    measured. The GPU seat then taught the emitter to read a closed chain
    of `sk.line` calls as the profile it is
    (`tests/test_gl_compiler_line_chain.py`), so the refusal no longer
    fires on the shipped spelling and the re-spelling buys nothing here.

    Everything else in this file stands. The re-spelling's costs below
    are unchanged and are now unpaid for, and **blocker 2 — the hole rims
    — is untouched**, which is still why the bracket ships without a
    fillet.
    """

    def test_a_fillet_on_the_shipped_bracket_now_compiles(self, tmp_path):
        """Was: refused, 'bounding box'. The four constrained lines are
        read as the rectangle they are, so the rounding is exact against
        the profile rather than against a guess at it."""
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = _build(tmp_path, fillet='Boss1.top')
        glsl = GlslSdfCompiler().compile(part)
        assert 'sdf_round_intersect' in glsl
        assert 'sdf_box2d' in glsl

    def test_the_polyline_spelling_compiles_the_same_way(self, tmp_path):
        """It always did. What changed is that this is no longer the
        *only* spelling that does, which is what removed the reason to
        pay the costs measured below."""
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = _build(tmp_path, polyline=True, fillet='Boss1.top')
        assert 'sdf_round_intersect' in GlslSdfCompiler().compile(part)

    def test_a_lateral_face_is_refused_either_way(self, tmp_path):
        """So `side_1` is not a way round blocker 2 below: the viewport
        rounds `top` or `bottom` of an extrude and defers a lateral face
        rather than approximating it, whatever the profile is."""
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        for polyline in (False, True):
            part = _build(tmp_path, polyline=polyline, fillet='Boss1.side_1')
            compiler = GlslSdfCompiler()
            glsl = compiler.compile(part)
            assert any(item[2] == 'lateral_face'
                       for item in compiler.last_undrawn)
            assert 'sdf_round_intersect' not in glsl


class TestWhatTheRespellingWouldCost:
    """Measured so the trade is a number rather than a feeling. None of
    this is an argument against the re-spelling *once the fillet can
    land*; it is the reason for not paying it before then.
    """

    def test_it_loses_the_two_draggable_dimensions(self, tmp_path):
        """`WIDTH` and `HEIGHT` reach the UI as `sk.length` constraints,
        and a polyline has none. Seat 5's dimension drag on the flagship
        example goes from two dimensions to none."""
        from kenforma.ui.sketch_dimension import dimension_boxes

        def dims(polyline):
            part = _build(tmp_path, polyline=polyline)
            sketch = next(f.params['sketch'] for f in part.features
                          if f.kind == 'sketch')
            return sorted(round(b.length_mm, 1)
                          for b in dimension_boxes(sketch))

        assert dims(False) == [101.6, 152.4]
        assert dims(True) == []

    def test_and_they_cannot_be_put_back(self, tmp_path):
        """Not an oversight in the rewrite above. `SketchPolyline` holds
        points, not segments — there is no entity for `sk.length` to
        constrain — so the loss is a property of the spelling."""
        from kenforma.sketch._entities_curve import SketchPolyline

        part = _build(tmp_path, polyline=True)
        sketch = next(f.params['sketch'] for f in part.features
                      if f.kind == 'sketch')
        polyline = next(iter(sketch._polylines.values()))
        assert isinstance(polyline, SketchPolyline)
        assert not hasattr(polyline, 'segments')
        assert not hasattr(polyline, 'lines')

    def test_it_trades_an_exact_box_for_a_polygon_walk(self, tmp_path):
        """The bracket is a plain rectangle, so `sdf_box` is *exact* for
        it and the polygon SDF buys no fidelity — only four
        `_sdPolygonEdge` calls on every step of every ray.
        `docs/STATUS.md` records profile complexity as the viewport's
        dominant cost. Direction only; no frame time is claimed here."""
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        lines = GlslSdfCompiler().compile(_build(tmp_path))
        poly = GlslSdfCompiler().compile(_build(tmp_path, polyline=True))
        assert 'sdf_box(' in lines and lines.count('_sdPolygonEdge') == 0
        assert 'sdf_box(' not in poly and poly.count('_sdPolygonEdge') == 4


# ── Blocker 2: the hole rims, which the re-spelling does not touch ───────────


@pytest.mark.occ
class TestBothCapsCarryTheHoleRims:
    """The blocker on the B-rep rather than in an argument.

    If a cap starts building four rounding faces instead of eight,
    something changed about how the holes meet the caps. If the *named*
    count rises to eight, a rim naming scheme landed and the bracket
    should gain its fillet.
    """

    def _faces(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import (
            GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Torus,
        )
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[1][0]
        assert evaluator.warnings == [], evaluator.warnings

        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        counts = {'plane': 0, 'cylinder': 0, 'torus': 0}
        for i in range(1, seen.Size() + 1):
            kind = BRepAdaptor_Surface(topods.Face(seen.FindKey(i))).GetType()
            for name, code in (('plane', GeomAbs_Plane),
                               ('cylinder', GeomAbs_Cylinder),
                               ('torus', GeomAbs_Torus)):
                if kind == code:
                    counts[name] += 1
        return counts

    def test_the_unfilleted_bracket_is_six_planes_and_four_holes(
            self, tmp_path):
        """The baseline every count below is a delta from."""
        assert self._faces(_build(tmp_path)) == {
            'plane': 6, 'cylinder': 4, 'torus': 0}

    @pytest.mark.parametrize('cap', ['Boss1.top', 'Boss1.bottom'])
    @pytest.mark.parametrize('polyline', [False, True])
    def test_a_cap_fillet_names_every_rim_it_builds(
            self, cap, polyline, tmp_path):
        """**Was the measurement that kept the fillet out of the
        example**: eight built against four named, on either cap and
        under either spelling.

        Now eight for eight. Run under both spellings for the reason it
        always was — the rims come from the holes and not from how the
        outline is spelled, so the counts have to be identical either
        way, and a rim rule that quietly depended on the profile
        spelling would show up here as a difference.
        """
        part = _build(tmp_path, polyline=polyline, fillet=cap)
        counts = self._faces(part)
        built = (counts['cylinder'] - 4) + counts['torus']
        named = sorted(f.identifier for f in part._face_registry.all_faces()
                       if f.identifier.endswith('.fillet'))

        assert counts['torus'] == 4, counts
        assert built == len(named) == 8, (counts, named)
        assert named == sorted(
            [f'{cap}.Cut1.rim.fillet']
            + [f'{cap}.HolePattern.instance_{i}.Cut1.rim.fillet'
               for i in (1, 2, 3)]
            + [f'{cap}.side_{i}.fillet' for i in range(4)])

    def test_every_name_it_does_emit_is_correct(self, tmp_path):
        """The gap is a gap, not a lie — the distinction that makes this
        different from #302, #322 and #374. Each of the four names
        predicts a cylinder, so none points at a torus or at the wrong
        surface. What is missing is a name, not a face."""
        from kenforma.drawing.binding import expected_attrs

        part = _build(tmp_path, fillet='Boss1.top')
        for i in range(4):
            attrs = expected_attrs(
                part.named_face(f'Boss1.top.side_{i}.fillet'), part)
            assert attrs.get('kind') == 'cylinder', attrs.get('reason')

    def test_the_rim_free_face_is_the_one_nothing_can_use(self, tmp_path):
        """`Boss1.side_1` has no rims: OCC rounds its four edges cleanly
        and `propagate_rounding` names none of them, by the documented
        rule that a lateral face's edge set is not derivable from the
        profile. Four built, zero named — and the viewport refuses it
        anyway. It is the other half of the same no-shippable-face
        answer, not a way round it."""
        part = _build(tmp_path, fillet='Boss1.side_1')
        counts = self._faces(part)
        named = [f.identifier for f in part._face_registry.all_faces()
                 if f.identifier.endswith('.fillet')]
        assert counts['torus'] == 0, counts
        assert counts['cylinder'] - 4 == 4, counts
        assert named == []
