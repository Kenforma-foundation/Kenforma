"""
tests/test_geometry_hash_v1_pins.py
===================================
Unique-name parts hash byte-identical to v1. There is no version bump
and no re-pin: the example table, the starfighter wing, the part
metadata pin, a ``.kendraw`` geometry pin, and a pinned relevance hash
all still match.

A part with repeated feature names now hashes differently from the v1
value, the one that keyed every feature by name and kept only the last
digest. An old ``.kendraw`` pin of that value reads stale
(``geometry_changed=True``). That stale result is the intended fix,
not a regression: the old pin described the wrong solid.
"""

from __future__ import annotations

import runpy
from pathlib import Path

from kenforma.drawing.relevance import drawing_relevance_hash, is_relevant
from kenforma.geometry import part_geometry_hash
from kenforma.runner import KenformaRunner
from tests.test_geometry_hash import EXAMPLE_HASHES, _sweep
from tests.test_geometry_hash_feature_identity import _ribs

_ROOT = Path(__file__).resolve().parents[1]

#: ``EXAMPLE_HASHES['bracket']`` before this branch, and still.
_BRACKET_V1 = (
    'sha256:977fd2741f884512b4f488d0e049ae4093455fdc5692aa6b4bff3a44b0d7f739'
)

#: The wing literal shared by ``tests/test_starfighter.py`` and
#: ``tests/test_part_metadata.py``, and by ``EXAMPLE_HASHES``.
_WING_V1 = (
    'sha256:855aa032715cda4b72e09a7cc1a86850292833621899de53c074a0d9f03330a6'
)

#: Relevance hash of a sheet whose only anchor is the bracket's
#: ``Boss1.bottom``. Face digests do not carry the version marker, and
#: a unique name keeps its own feature digest, so this is the v1 pin.
_BRACKET_RELEVANCE_V1 = (
    'sha256:2fa23fd4b43b845d323b4635ef9d3151a04644594041514bcf24ddf734b1cabb'
)

#: ``part_geometry_hash(_ribs((5, 20, 1)))`` on main @ d2584a58, where
#: three features named Rib contributed the last Rib's digest only.
_RIBS_V1 = (
    'sha256:d4ba75c509cf4d321bf2f3992f5f641533b918dc2ecda385ce5cd9f118dde61e'
)


def _bracket_sheet(part):
    """The sheet ``_BRACKET_RELEVANCE_V1`` was taken from."""
    from kenforma.drawing import Drawing, DrawingMetadata, Sheet
    from kenforma.drawing.annotation.dimension import LinearDimension
    from kenforma.drawing.view.orthographic import ViewPoint
    from kenforma.geometry.face import FaceStatus, NamedFace

    drawing = Drawing(sheet=Sheet.B(),
                      metadata=DrawingMetadata(title='Bracket',
                                               drawing_number='VAS-0001-01'))
    view = type('V', (), {})()
    view.part = part
    drawing.views.append(view)
    face = NamedFace(identifier='Boss1.bottom', status=FaceStatus.ACTIVE,
                     created_by='Boss1')
    point = ViewPoint(view=view, geom_ref=face)
    drawing.annotate(LinearDimension(from_=point, to_=point))
    return drawing


class TestUniqueNamePinsAreTheV1Pins:

    def test_the_example_table_is_unchanged(self):
        assert EXAMPLE_HASHES['bracket'] == _BRACKET_V1
        assert EXAMPLE_HASHES['starfighter_wing'] == _WING_V1
        assert len(EXAMPLE_HASHES) == 69
        assert _sweep() == EXAMPLE_HASHES

    def test_the_starfighter_and_part_metadata_pins_still_match(self):
        part = KenformaRunner().run(
            str(_ROOT / 'examples' / 'starfighter_wing.kenforma')).part
        assert part_geometry_hash(part) == _WING_V1
        assert part.geometry_hash == _WING_V1

    def test_a_pinned_kendraw_geometry_hash_still_matches(self, tmp_path):
        """A ``.kendraw`` that pinned the bracket at v1 still loads clean."""
        kendraw = tmp_path / 'bracket.kendraw'
        part = (_ROOT / 'examples' / 'bracket.kenforma').as_posix()
        kendraw.write_text(
            'from kenforma.drawing import Drawing, Sheet, DrawingMetadata\n'
            'd = Drawing(sheet=Sheet.B(),\n'
            '            metadata=DrawingMetadata(title="Bracket",\n'
            '                                     drawing_number="VAS-0001-01"))\n'
            f'd.load_part(__file__, {part!r},\n'
            f'             geometry_hash={_BRACKET_V1!r})\n',
            encoding='utf-8')
        namespace = runpy.run_path(str(kendraw))
        ref = namespace['d'].part_refs[0]
        assert ref.geometry_changed is False
        assert ref.geometry_hash == _BRACKET_V1
        assert ref.pinned_geometry_hash == _BRACKET_V1

    def test_a_pinned_relevance_hash_still_matches(self):
        part = KenformaRunner().run(
            str(_ROOT / 'examples' / 'bracket.kenforma')).part
        drawing = _bracket_sheet(part)
        assert drawing_relevance_hash(drawing) == _BRACKET_RELEVANCE_V1
        drawing.pinned_relevance_hash = _BRACKET_RELEVANCE_V1
        assert is_relevant(drawing, drawing.pinned_relevance_hash) is False


class TestARepeatedNameIsStaleAgainstItsV1Pin:
    """The old pin is wrong. Reading it as stale is the fix.

    v1 stored one digest per name, so ``_ribs((5, 20, 1))`` and
    ``_ribs((30, 20, 1))`` shared ``_RIBS_V1``. A ``.kendraw`` pinned to
    that digest was pinned to the last Rib only. Loading the same part
    now reports ``geometry_changed=True``. That is not a regression and
    it is not a version bump: the part's names are not unique, and the
    hash it had did not describe it.
    """

    def test_the_part_hash_moved_off_the_v1_value(self):
        assert part_geometry_hash(_ribs((5, 20, 1))) != _RIBS_V1
        assert part_geometry_hash(_ribs((30, 20, 1))) != _RIBS_V1

    def test_an_old_kendraw_pin_reads_stale(self, tmp_path):
        part_file = tmp_path / 'ribs.kenforma'
        # The same tree as ``_ribs((5, 20, 1))``: 10×10 mm pads.
        part_file.write_text(
            'from kenforma.units import UnitSystem, mm, degree\n'
            'from kenforma.part import Part, Material\n'
            'units = UnitSystem(length=mm, angle=degree)\n'
            'part = Part(name="ribs", units=units, material=Material.aluminum())\n'
            'for i, depth in enumerate((5, 20, 1)):\n'
            '    x0 = 20.0 * i\n'
            '    @part.sketch(part.XY_plane, name=f"Rib{i}Sk")\n'
            '    def pad(sk, x0=x0):\n'
            '        sk.polyline([(x0 * mm, 0 * mm), ((x0 + 10) * mm, 0 * mm),\n'
            '                     ((x0 + 10) * mm, 10 * mm), (x0 * mm, 10 * mm)])\n'
            '        return sk\n'
            '    part.extrude(pad, depth=depth * mm, name="Rib")\n',
            encoding='utf-8')
        kendraw = tmp_path / 'ribs.kendraw'
        kendraw.write_text(
            'from kenforma.drawing import Drawing, Sheet\n'
            'd = Drawing(sheet=Sheet.B())\n'
            f'd.load_part(__file__, {part_file.as_posix()!r},\n'
            f'             geometry_hash={_RIBS_V1!r})\n',
            encoding='utf-8')
        namespace = runpy.run_path(str(kendraw))
        ref = namespace['d'].part_refs[0]
        assert ref.geometry_hash == part_geometry_hash(_ribs((5, 20, 1)))
        assert ref.pinned_geometry_hash == _RIBS_V1
        assert ref.geometry_changed is True
