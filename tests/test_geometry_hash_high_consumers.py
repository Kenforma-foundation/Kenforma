"""
tests/test_geometry_hash_high_consumers.py
==========================================
The three HIGH consumers from the geometry-hash audit. Each one used
to treat an edit of an earlier same-named feature as no change.

Consumer modules are not edited. The audit's two demos are the
drawing pin (release skipped, ``geometry_changed`` stayed false) and
the viewport reload (``update='reuse'``). Both must now notice.
"""

from __future__ import annotations

import types
from pathlib import Path

import numpy as np
import pytest

from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.annotation.dimension import LinearDimension
from kenforma.drawing.document import PartGeometryChangedError
from kenforma.drawing.relevance import drawing_relevance_hash, is_relevant
from kenforma.drawing.view.orthographic import ViewPoint
from kenforma.geometry.face import FaceStatus, NamedFace
from kenforma.gpu.shape_match import REUSE, instance_shape_key
from kenforma.ui.gl.compiler import GlslSdfCompiler
from tests.test_geometry_hash_feature_identity import _ribs


def _pose():
    return np.eye(4)


def _assembly(part):
    return types.SimpleNamespace(
        name='ribs',
        instances=[types.SimpleNamespace(part=part, transform=_pose())],
    )


def _write_ribs(directory: Path, first: int) -> Path:
    """A ``.kenforma`` of the audit pads, first Rib ``first`` mm deep."""
    path = directory / f'ribs_{first}.kenforma'
    path.write_text(
        'from kenforma.units import UnitSystem, mm, degree\n'
        'from kenforma.part import Part, Material\n'
        'units = UnitSystem(length=mm, angle=degree)\n'
        'part = Part(name="ribs", units=units, material=Material.aluminum())\n'
        f'for i, depth in enumerate(({first}, 20, 1)):\n'
        '    x0 = 20.0 * i\n'
        '    @part.sketch(part.XY_plane, name=f"Rib{i}Sk")\n'
        '    def pad(sk, x0=x0):\n'
        '        sk.polyline([(x0 * mm, 0 * mm), ((x0 + 10) * mm, 0 * mm),\n'
        '                     ((x0 + 10) * mm, 10 * mm), (x0 * mm, 10 * mm)])\n'
        '        return sk\n'
        '    part.extrude(pad, depth=depth * mm, name="Rib")\n',
        encoding='utf-8')
    return path


def _anchor_rib_top(drawing: Drawing, part) -> None:
    """One dimension on ``Rib.top``, the face id the three Ribs share."""
    view = type('V', (), {})()
    view.part = part
    drawing.views.append(view)
    face = NamedFace(identifier='Rib.top', status=FaceStatus.ACTIVE,
                     created_by='Rib')
    point = ViewPoint(view=view, geom_ref=face)
    drawing.annotate(LinearDimension(from_=point, to_=point))


def _load_edited(tmp_path: Path):
    """A drawing of the 30 mm first Rib, pinned to the 5 mm part.

    The relevance pin is the sheet of the 5 mm part. Under the
    name-keyed hash those two sheets hashed equal, so release took
    fast-forward rule 3 and did not raise.
    """
    short = _write_ribs(tmp_path, 5)
    long = _write_ribs(tmp_path, 30)
    pinned = Drawing(sheet=Sheet.B())
    pinned.load_part(str(tmp_path / 'pinned.kendraw'), short)
    _anchor_rib_top(pinned, pinned.part_refs[0].part)
    old_geometry = pinned.part_refs[0].geometry_hash
    old_relevance = drawing_relevance_hash(pinned)

    kendraw = tmp_path / 'sheet.kendraw'
    kendraw.write_text(f'geometry_hash={old_geometry}\n', encoding='utf-8')
    drawing = Drawing(sheet=Sheet.B(), pinned_relevance_hash=old_relevance)
    drawing.source_path = kendraw
    drawing.load_part(str(kendraw), long, geometry_hash=old_geometry)
    _anchor_rib_top(drawing, drawing.part_refs[0].part)
    return drawing, old_geometry, old_relevance, kendraw


class TestTheReleaseGateFlagsAnEarlierRib:
    """drawing/document.py release. An edit of the first Rib is flagged
    and release is not silently allowed."""

    def test_release_is_not_silently_allowed(self, tmp_path):
        drawing, old_geometry, _old_relevance, _kendraw = _load_edited(
            tmp_path)
        ref = drawing.part_refs[0]
        assert ref.geometry_changed is True
        assert ref.geometry_hash != old_geometry
        with pytest.raises(PartGeometryChangedError) as exc:
            drawing.release(tmp_path / 'sheet.tex')
        message = str(exc.value)
        assert old_geometry in message
        assert ref.geometry_hash in message
        assert 'reaches what this sheet shows' in message


class TestRelevanceDoesNotFastForwardASameNamedEdit:
    """drawing/relevance.py rule 3. A change that reaches ``Rib.top``
    is relevant, so release must not fast-forward the geometry pin."""

    def test_a_relevant_change_is_not_fast_forwarded(self, tmp_path):
        drawing, old_geometry, old_relevance, kendraw = _load_edited(
            tmp_path)
        assert drawing_relevance_hash(drawing) != old_relevance
        assert is_relevant(drawing, old_relevance) is True
        with pytest.raises(PartGeometryChangedError):
            drawing.release(tmp_path / 'sheet.tex')
        ref = drawing.part_refs[0]
        assert ref.geometry_changed is True
        assert ref.pinned_geometry_hash == old_geometry
        assert kendraw.read_text(encoding='utf-8') == (
            f'geometry_hash={old_geometry}\n')


class TestTheViewportDoesNotReuseASameNamedEdit:
    """gpu/shape_match.py ``instance_shape_key`` via
    ``GlslSdfCompiler._slot_fingerprints``. After the first Rib moves,
    the slot fingerprint moves and ``update_assembly`` is not
    ``reuse``."""

    def test_the_fingerprint_changes_and_update_is_not_reuse(self):
        short = _ribs((5, 20, 1))
        long = _ribs((30, 20, 1))
        assert instance_shape_key(short) != instance_shape_key(long)
        short_keys, _short_xforms = GlslSdfCompiler._slot_fingerprints(
            _assembly(short))
        long_keys, _long_xforms = GlslSdfCompiler._slot_fingerprints(
            _assembly(long))
        assert short_keys != long_keys

        compiler = GlslSdfCompiler()
        compiler.update_assembly(_assembly(short))
        compiler.update_assembly(_assembly(short))
        assert compiler.last_compile_stats.update == REUSE

        compiler.update_assembly(_assembly(long))
        assert compiler.last_compile_stats.update != REUSE
