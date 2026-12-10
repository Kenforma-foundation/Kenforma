"""
tests/test_side_plane_implementations_agree.py
==============================================
Two implementations predict a prism's side plane. Pin them together.

``kenforma/geometry/_propagation.py``'s ``resolve_extrude_side_plane``
walks a closed ``sk.line`` chain. ``kenforma/drawing/binding/expected.py``'s
``_polygon_side_plane`` reads both that and a single ``sk.polyline``, and
serves a cut's ``.wall_N`` besides. ``_extrude_attrs`` tries the kernel one
first for ``.side_N`` and falls back to the polygon helper, so a polyline
extrude's sides are predicted either way.

They agree today — measured, not assumed, and that is exactly the problem:
nothing asserted it, so either could have drifted and only a wrong drawing
would have said so. STATUS §4 item 7's note records the measurement; this
file is the assertion the lead asked for in its place.

**Scope, and why the two halves are not symmetric.** ``.side_N`` gets a
genuine two-sided comparison: both implementations answer, so they are
compared against each other. ``.wall_N`` does not, because
``resolve_extrude_side_plane`` is an *extrude* function and now refuses
anything else.

It did not always refuse. When this file was written it answered for a
``cut_extrude`` too, with a plane on the wrong side of the sketch by the
cut's full depth — 19.05 mm on ``gearbox_flange``, 20.00 mm on
``spur_gear``, normals exactly anti-parallel — because it lifts along the
sketch normal, which is where an extrude's material goes and the opposite
of a cut's. Nothing called it that way, so nothing was wrong; it was a
confident answer waiting outside its own contract. The ``node.kind``
guard closed it, and this paragraph is kept rather than deleted because
the shape of that near-miss is the reason the cut half below is written
the way it is.

So the cut path is pinned against what ``expected_attrs`` actually
publishes, which is the only honest second opinion available for it.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.drawing.binding import expected_attrs
from kenforma.drawing.binding._frame import extrude_axis, sketch_frame
from kenforma.drawing.binding.expected import _polygon_side_plane
from kenforma.geometry._propagation import resolve_extrude_side_plane
from kenforma.units import execute_kenforma_source


EXAMPLES = Path(__file__).parent.parent / 'examples'

#: Normals are unit vectors built by different arithmetic, so they differ
#: in the last bit or two; points are the same lift of the same vertices
#: and must land exactly. Both were measured before being chosen:
#: worst normal difference 1.1e-16, worst point difference 0.
NORMAL_TOL = 1e-12


def _parts():
    """Every shipped example that builds a Part, as ``(stem, part)``."""
    out = []
    for path in sorted(EXAMPLES.glob('*.kenforma')):
        try:
            namespace = execute_kenforma_source(
                path.read_text(encoding='utf-8'), extra_globals={'__file__': str(path)})
        except Exception:
            continue                      # assemblies and non-part files
        part = namespace.get('part')
        if part is not None:
            out.append((path.stem, part))
    return out


PARTS = _parts()


def _indexed_faces(suffix_prefix: str):
    """``(label, part, node, index)`` for every ``<prefix>N`` face."""
    found = []
    for stem, part in PARTS:
        for named in part._face_registry.active_faces():
            feature, suffix = named.identifier.rsplit('.', 1)
            if not suffix.startswith(suffix_prefix):
                continue
            tail = suffix[len(suffix_prefix):]
            if not tail.isdigit():
                continue                  # wall_outer / wall_inner
            node = part._feature_index.get(feature)
            if node is None:
                continue
            found.append((f'{stem}:{named.identifier}', part, node, int(tail)))
    return found


SIDE_FACES = _indexed_faces('side_')
WALL_FACES = _indexed_faces('wall_')

#: One castle wall per distinct code path (kind, winding, flip). The other
#: 628 castle walls run identical arithmetic. A new wall *shape* gets one row here.
_CASTLE_KEEP = frozenset({
    'castle_dice_tower:Crenel_0.wall_0',     # polyline, ccw, flip (XY)
    'castle_dice_tower:Reveal_left.wall_0',  # polyline, ccw, no flip (XZ, +Y)
    'castle_dice_tower:Reveal_hood.wall_0',  # polyline, cw, no flip
})
WALL_PINS = [row for row in WALL_FACES
             if not row[0].startswith('castle_dice_tower:') or row[0] in _CASTLE_KEEP]

#: The side faces where the kernel walker actually answers, and so the
#: only ones a *two-sided* comparison is possible on. Measured: 8 of 182,
#: all from ``bracket`` and ``mount_plate``, the two shipped examples that
#: build their profile from individual ``sk.line`` calls. Every other side
#: face comes from a ``sk.polyline``, which the kernel declines and only
#: the polygon helper answers — so the drift pin below is genuinely 8
#: faces wide, not 182. Narrow, but it is the whole of the overlap, and
#: an overlap is the only place two implementations *can* drift.
TWO_SIDED = [row for row in SIDE_FACES
             if resolve_extrude_side_plane(row[2], row[1], row[3]) is not None]


def _unit(vector) -> tuple:
    magnitude = math.sqrt(sum(c * c for c in vector)) or 1.0
    return tuple(c / magnitude for c in vector)


class TestTheTwoSidePlaneImplementationsAgree:
    """``.side_N``: the kernel walker against the polygon helper.

    The comparison the note asked for. Where both answer they must
    describe the same plane — same outward normal, same point — because
    ``_extrude_attrs`` will hand back whichever answers first and a
    drawing cannot tell which one it got.
    """

    @pytest.mark.parametrize(
        'label,part,node,index', TWO_SIDED,
        ids=[f[0] for f in TWO_SIDED])
    def test_the_same_plane_either_way(self, label, part, node, index):
        kernel = resolve_extrude_side_plane(node, part, index)
        assert kernel is not None, label

        frame = sketch_frame(node.params.get('sketch'), part)
        assert frame is not None, label
        direction = extrude_axis(frame, node.params.get('direction', '+Z'))
        depth_mm = float(node.params.get('depth_si') or 0.0) * 1000.0
        polygon = _polygon_side_plane(node, part, frame, index,
                                      direction, depth_mm)
        assert polygon is not None, label

        assert kernel['kind'] == polygon['kind'] == 'plane'
        for got, want in zip(_unit(kernel['normal']), _unit(polygon['normal'])):
            assert got == pytest.approx(want, abs=NORMAL_TOL), label
        assert kernel['point'] == pytest.approx(polygon['point'], abs=0.0), label

    def test_the_overlap_is_not_empty(self):
        """A stale walk finding nothing would pass the comparison above.

        Parametrizing over an empty list is a green test that asserts
        nothing, which is the failure mode this whole file exists to
        prevent one level up.
        """
        assert TWO_SIDED, 'no side face exercised both implementations'
        assert len(SIDE_FACES) >= 180, (
            f'expected the shipped examples to carry side faces; '
            f'found {len(SIDE_FACES)}')

    def test_the_overlap_is_the_line_chain_examples(self):
        """Names what the 8 are, so a change in coverage is visible.

        If a polyline example were re-authored as a line chain, or the
        kernel walker learned to read polylines, this count moves and the
        message says by how much — rather than the pin silently widening
        or narrowing.
        """
        assert len(TWO_SIDED) == 8, (
            f'the kernel walker answers for {len(TWO_SIDED)} side faces, '
            f'not the 8 measured when this was written: '
            f'{sorted(row[0] for row in TWO_SIDED)}')


class TestTheCutWallPathIsPinnedToWhatItPublishes:
    """``.wall_N``: one-sided, and the docstring says why.

    ``resolve_extrude_side_plane`` is an extrude function, so there is no
    honest second opinion to compare against here. What can be pinned is
    that the helper and the binder agree — that ``_polygon_side_plane``
    with ``outward=False`` is what ``expected_attrs`` actually publishes
    for a cut wall, rather than the two drifting apart.

    Castle rows are filtered to one per distinct code path (kind, winding,
    flip) because the other 628 castle walls run identical arithmetic.
    """

    @pytest.mark.parametrize(
        'label,part,node,index', WALL_PINS,
        ids=[f[0] for f in WALL_PINS])
    def test_the_helper_is_what_the_binder_publishes(
            self, label, part, node, index):
        frame = sketch_frame(node.params.get('sketch'), part)
        assert frame is not None, label
        direction = extrude_axis(frame, node.params.get('direction', '-Z'))
        depth_mm = float(node.params.get('depth_si') or 0.0) * 1000.0
        helper = _polygon_side_plane(node, part, frame, index,
                                     direction, depth_mm, outward=False)
        if helper is None:
            pytest.skip('profile is not a polygon this module reads')

        named = next(f for f in part._face_registry.active_faces()
                     if f.identifier.endswith(f'.wall_{index}')
                     and f.identifier.startswith(node.name + '.'))
        published = expected_attrs(named, part)

        assert published['kind'] == 'plane', label
        for got, want in zip(_unit(published['normal']), _unit(helper['normal'])):
            assert got == pytest.approx(want, abs=NORMAL_TOL), label
        assert published['point'] == pytest.approx(helper['point'], abs=0.0), label

    def test_the_sweep_found_walls_to_check(self):
        assert len(WALL_FACES) >= 8, (
            f'expected the shipped examples to carry indexed cut walls; '
            f'found {len(WALL_FACES)}')


class TestTheKernelPredictorIsExtrudeOnly:
    """The guard that closed the near-miss the module docstring describes.

    Asserted rather than trusted, because the failure it prevents is
    silent: a caller that passed a cut node got a plausible plane on the
    wrong side of the sketch, and no exception, no warning and no wrong
    drawing would have said so until someone measured a bound face.
    """

    @staticmethod
    def _cut_nodes():
        found = []
        for stem, part in PARTS:
            for node in part.features:
                if node.kind == 'cut_extrude':
                    found.append((f'{stem}:{node.name}', part, node))
        return found

    def test_a_cut_node_is_declined(self):
        cuts = self._cut_nodes()
        assert cuts, 'no cut_extrude in the shipped examples to check'
        for label, part, node in cuts:
            assert resolve_extrude_side_plane(node, part, 0) is None, label

    def test_an_extrude_node_is_still_answered(self):
        """The guard must not have closed the door it exists to keep open."""
        assert TWO_SIDED, 'no extrude face to check the guard against'
        for label, part, node, index in TWO_SIDED:
            assert node.kind == 'extrude', label
            assert resolve_extrude_side_plane(node, part, index) is not None, label
