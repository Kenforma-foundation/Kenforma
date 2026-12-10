"""
tests/test_geometry_hash_rollback.py
====================================
The rollback bar is part of the geometry hash, and only while it is down.

Propagation ignores the bar (``propagate_all`` honours ``suppressed``
and not ``_rollback_index``), so a rolled-back part keeps every named
face. Without an explicit line the part hash cannot tell "parked after
feature 0" from "parked after feature 1" or from the full tree.

The line is omitted when the bar is up. A part that has never rolled
back — which is every shipped example — stays byte-identical to v1.

A ``.kendraw`` geometry pin taken while the bar is down reads stale
(``geometry_changed=True``) once the bar is moved back to the end, and
a pin taken at the end reads stale once the bar is down. Face
relevance does not move with the bar; the part hash does.
"""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.relevance import drawing_relevance_hash
from kenforma.geometry import part_geometry_hash
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _part() -> Part:
    return Part(name='bar', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _rectangle(part: Part, sketch_name: str):
    @part.sketch(part.XY_plane, name=sketch_name)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (10 * mm, 10 * mm),
            (0 * mm, 10 * mm),
        ], name='p')
        return sk

    return profile


def _three(names=('Boss1', 'Boss2', 'Boss3')) -> Part:
    part = _part()
    for index, name in enumerate(names):
        sketch = _rectangle(part, f'sk{index}')
        part.extrude(sketch, depth=(index + 1) * mm, name=name)
    return part


class TestTheRollbackBarIsInTheHash:

    def test_no_bar_matches_a_part_that_never_rolled_back(self):
        left = _three()
        right = _three()
        assert left.rollback_index is None
        assert part_geometry_hash(left) == part_geometry_hash(right)

    def test_clearing_the_bar_restores_the_full_hash(self):
        part = _three()
        full = part_geometry_hash(part)
        part.rollback_to('Boss1')
        assert part_geometry_hash(part) != full
        part.clear_rollback()
        assert part.rollback_index is None
        assert part_geometry_hash(part) == full

    def test_a_rolled_back_part_is_not_the_full_part(self):
        full = _three()
        parked = _three()
        parked.rollback_to('Boss1')
        assert parked.rollback_index == 1
        assert part_geometry_hash(parked) != part_geometry_hash(full)

    def test_two_parking_points_do_not_hash_equal(self):
        early = _three()
        later = _three()
        early.rollback_to('Boss1')
        later.rollback_to('Boss2')
        assert early.rollback_index != later.rollback_index
        assert part_geometry_hash(early) != part_geometry_hash(later)

    def test_the_same_parking_point_hashes_equal(self):
        left = _three()
        right = _three()
        left.rollback_to('Boss2')
        right.rollback_to('Boss2')
        assert part_geometry_hash(left) == part_geometry_hash(right)

    def test_the_index_distinguishes_two_features_with_one_name(self):
        """``rollback_to`` by name parks on the first match. The hash
        reads the stored index, so parking on the second ``Rib`` — the
        same name, a later slot — is a different part."""
        def parked(slot):
            part = _three(('Rib', 'Rib', 'Rib'))
            ribs = [node for node in part.features if node.kind == 'extrude']
            part._rollback_index = part.features.index(ribs[slot])
            return part

        first = parked(0)
        second = parked(1)
        assert first.rollback_index != second.rollback_index
        assert first.rollback_feature_name == second.rollback_feature_name == 'Rib'
        assert part_geometry_hash(first) != part_geometry_hash(second)
        assert part_geometry_hash(first) != part_geometry_hash(_three(('Rib', 'Rib', 'Rib')))


_BOSSES = """\
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
units = UnitSystem(length=mm, angle=degree)
part = Part(name='bar', units=units, material=Material.aluminum())

def _box(sk):
    sk.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 10*mm), (0*mm, 10*mm)],
                name='p')
    return sk

@part.sketch(part.XY_plane, name='sk0')
def sk0(sk):
    return _box(sk)

@part.sketch(part.XY_plane, name='sk1')
def sk1(sk):
    return _box(sk)

@part.sketch(part.XY_plane, name='sk2')
def sk2(sk):
    return _box(sk)

part.extrude(sk0, depth=1*mm, name='Boss1')
part.extrude(sk1, depth=2*mm, name='Boss2')
part.extrude(sk2, depth=3*mm, name='Boss3')
"""


def _write_bosses(directory: Path, *, rolled_back: bool) -> Path:
    path = directory / ('parked.kenforma' if rolled_back else 'full.kenforma')
    text = _BOSSES
    if rolled_back:
        text += "part.rollback_to('Boss1')\n"
    path.write_text(text, encoding='utf-8')
    return path


def _load(tmp: Path, source: Path, pinned: str):
    kendraw = tmp / f'{source.stem}.kendraw'
    kendraw.write_text(
        'from kenforma.drawing import Drawing, Sheet\n'
        'd = Drawing(sheet=Sheet.B())\n'
        f'd.load_part(__file__, {source.as_posix()!r},\n'
        f'             geometry_hash={pinned!r})\n',
        encoding='utf-8')
    return runpy.run_path(str(kendraw))['d']


def _relevance(part):
    from kenforma.drawing import Drawing, Sheet
    from kenforma.drawing.annotation.dimension import LinearDimension
    from kenforma.drawing.view.orthographic import ViewPoint
    from kenforma.geometry.face import FaceStatus, NamedFace

    drawing = Drawing(sheet=Sheet.B())
    view = type('V', (), {})()
    view.part = part
    drawing.views.append(view)
    face = NamedFace(identifier='Boss1.top', status=FaceStatus.ACTIVE,
                     created_by='Boss1')
    point = ViewPoint(view=view, geom_ref=face)
    drawing.annotate(LinearDimension(from_=point, to_=point))
    return drawing_relevance_hash(drawing)


class TestARollbackPinReadsStaleWhenTheBarMoves:
    """The part hash is the pin that moves with the bar.

    Face relevance does not: propagation ignores ``_rollback_index``,
    so a pinned relevance hash of ``Boss1.top`` still matches after the
    bar moves. The ``.kendraw`` geometry pin does not.
    """

    def test_no_rollback_is_byte_identical_to_v1(self):
        from kenforma.runner import KenformaRunner
        from tests.test_geometry_hash import EXAMPLE_HASHES

        part = KenformaRunner().run('examples/bracket.kenforma').part
        assert part.rollback_index is None
        live = part_geometry_hash(part)
        assert live == EXAMPLE_HASHES['bracket']
        assert live == (
            'sha256:977fd2741f884512b4f488d0e049ae4093455fdc5692aa6b4bff3a44b0d7f739'
        )
        restored = _three()
        restored.rollback_to('Boss1')
        restored.clear_rollback()
        assert restored.rollback_index is None
        assert part_geometry_hash(restored) == part_geometry_hash(_three())

    def test_a_pin_from_the_bar_down_is_stale_at_the_end(self, tmp_path):
        parked = _write_bosses(tmp_path, rolled_back=True)
        full = _write_bosses(tmp_path, rolled_back=False)
        pinned = _load(tmp_path, parked, pinned='sha256:' + 'ab' * 32)
        parked_hash = pinned.part_refs[0].geometry_hash
        drawing = _load(tmp_path, full, pinned=parked_hash)
        ref = drawing.part_refs[0]
        assert ref.geometry_changed is True
        assert ref.geometry_hash != parked_hash
        assert ref.pinned_geometry_hash == parked_hash

    def test_a_pin_from_the_end_is_stale_with_the_bar_down(self, tmp_path):
        parked = _write_bosses(tmp_path, rolled_back=True)
        full = _write_bosses(tmp_path, rolled_back=False)
        pinned = _load(tmp_path, full, pinned='sha256:' + 'ab' * 32)
        full_hash = pinned.part_refs[0].geometry_hash
        drawing = _load(tmp_path, parked, pinned=full_hash)
        ref = drawing.part_refs[0]
        assert ref.geometry_changed is True
        assert ref.geometry_hash != full_hash
        assert ref.pinned_geometry_hash == full_hash

    def test_face_relevance_does_not_move_with_the_bar(self):
        """The relevance pin of the faces still matches. The geometry
        pin above is what reads stale."""
        full = _three()
        parked = _three()
        parked.rollback_to('Boss1')
        assert parked.rollback_index == 1
        assert _relevance(full) == _relevance(parked)
        assert part_geometry_hash(full) != part_geometry_hash(parked)


def test_rollback_to_parks_on_the_occurrence():
    """A node parks on that feature. An ambiguous name does not guess.

    ``rollback_to(node)`` matches the node, so the second Rib is the
    second Rib. ``rollback_to('Rib')`` raises
    :class:`AmbiguousFeatureName`: a name that occurs more than once
    used to park on the first feature and hide the later one. A
    unique name still parks on that one feature, and an integer is
    the position in the feature list.
    """
    from kenforma.part.feature_names import AmbiguousFeatureName

    def extrudes(part):
        return [node for node in part.features if node.kind == 'extrude']

    by_node = _three(('Rib', 'Rib', 'Rib'))
    ribs = extrudes(by_node)
    by_node.rollback_to(ribs[1])
    assert by_node.rollback_index == by_node.features.index(ribs[1])
    assert by_node.rollback_index != by_node.features.index(ribs[0])

    by_name = _three(('Rib', 'Rib', 'Rib'))
    with pytest.raises(AmbiguousFeatureName, match="ambiguous") as raised:
        by_name.rollback_to('Rib')
    assert by_name.rollback_index is None
    assert raised.value.name == 'Rib'
    assert len(raised.value.occurrences) == 3

    by_position = _three(('Rib', 'Rib', 'Rib'))
    slot = by_position.features.index(extrudes(by_position)[1])
    by_position.rollback_to(slot)
    assert by_position.rollback_index == slot

    unique = _three()
    unique.rollback_to('Boss2')
    assert unique.rollback_feature_name == 'Boss2'
    assert unique.rollback_index == unique.features.index(
        next(node for node in unique.features if node.name == 'Boss2'))
