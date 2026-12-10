"""
tests/test_step_xcaf_face_color.py
==================================
XCAF per-face colour on named faces, written into the STEP CAF
document.

4d (#504) put ``STEPCAFControl_Writer`` in production. 4e (#559)
attached named-face labels and GeomTolerance. This slice lets a
named face carry an RGB colour onto those same labels via XCAF
ColorTool. Unnamed faces, and named faces with no colour, stay
unstyled. DimTol / PMI / ``kenforma/face_name`` stay on the #559
path — this file does not reopen them.

What is pinned here, and why each one is a way this could go wrong
without anything failing:

- **A named face can carry a colour.** ``NamedFace.set_color`` plus
  ColorTool on the document. A writer that only colours the free
  shape would paint every face, named or not.
- **Unnamed / uncoloured faces stay unstyled.** The default box
  export must not grow ``COLOUR_RGB`` just because ColorMode is on.
- **S1 import consume is not this file.** Colour reconstruct
  lives in ``step_color_consume``; the exporter still has no
  STEP reader.
- **Colour does not reclassify.** #563 already marked
  ``Strake.bottom`` INTERIOR; Boss and the remaining vane bottoms
  stay ACTIVE.

OCC tests skip where pythonocc-core is not installed. The source
and registry tests do not need it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.geometry.face import FaceStatus
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, inch, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
from kenforma.geometry.format_spec import step_export_source
EXAMPLES = REPO_ROOT / 'examples'


def _box_part(name='color_box'):
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name=name, material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    return part


def _colour_rgb_triples(text: str) -> list[tuple[float, float, float]]:
    """Every ``COLOUR_RGB`` triple in a STEP record."""
    import re
    found = []
    for match in re.finditer(
            r'COLOUR_RGB\s*\(\s*[^,]*\s*,\s*'
            r'([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)',
            text):
        found.append(tuple(float(match.group(i)) for i in (1, 2, 3)))
    return found


def _close_rgb(got, expected, tol=1e-4) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(got, expected))


# ── Source: colour is this slice; S1 and reclassify are not ──────────────────


class TestTheWriterPathKeepsColorBesideGeomTolerance:
    def test_colortool_is_on_the_exporter(self):
        source = step_export_source()
        assert 'ColorTool' in source
        assert 'SetColor' in source
        assert '_attach_named_face_colors' in source
        assert 'Quantity_TOC_sRGB' in source

    def test_s1_import_is_not_in_the_exporter(self):
        source = step_export_source()
        assert 'STEPControl_Reader' not in source
        assert 'STEPCAFControl_Reader' not in source

    def test_the_color_helpers_do_not_reclassify_faces(self):
        # Exclude history.py (#4693), which legitimately tracks
        # BRepTools_History FaceStatus.INTERIOR retirements (not XCAF color).
        step_dir = REPO_ROOT / 'kenforma' / 'export' / '_step'
        files = [REPO_ROOT / 'kenforma' / 'export' / 'step.py'] + sorted(
            p for p in step_dir.glob('*.py') if p.name != 'history.py'
        )
        source = '\n'.join(p.read_text(encoding='utf-8') for p in files)
        assert 'FaceStatus.INTERIOR' not in source
        assert '_mark_fused' not in source
        assert '_mark_extrude_cap_buried' not in source


# ── Colour survives a rebuild the way aliases do ─────────────────────────────


class TestColorSurvivesALaterFeature:
    def test_set_color_then_another_extrude(self):
        part = _box_part()
        part.named_face('Box.top').set_color((0.25, 0.5, 0.75))

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([(3 * inch, 0 * inch), (4 * inch, 0 * inch),
                         (4 * inch, 1 * inch), (3 * inch, 1 * inch)])
            return sk

        part.extrude(pad, depth=0.5 * inch, name='Pad')
        assert part.named_face('Box.top').color == (0.25, 0.5, 0.75)
        assert part.named_face('Box.bottom').color is None
        assert part.named_face('Pad.top').color is None


# ── Remaining phantoms stay documented; Strake already retired ───────────────


class TestBossAndVanesStayDocumented:
    """Colour is presentation. #563 already marked Strake.bottom
    INTERIOR; Boss and the remaining vane bottoms stay ACTIVE."""

    def test_strake_is_interior_boss_stays_active(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma'))
        reg = result.part._face_registry
        assert reg.get('Strake.bottom').status == FaceStatus.INTERIOR
        assert reg.get('Boss.bottom').status == FaceStatus.ACTIVE

    def test_impeller_vane_bottoms_stay_active(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'turbopump_impeller.kenforma'))
        vanes = [
            f.identifier for f in result.part._face_registry.active_faces()
            if f.identifier.endswith('Vane1.bottom')
        ]
        assert len(vanes) == 6, sorted(vanes)

    def test_transparency_vanes_stay_active(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'transparency_inner.kenforma'))
        vanes = [
            f.identifier for f in result.part._face_registry.active_faces()
            if f.identifier.endswith('Vane0.bottom')
        ]
        assert len(vanes) == 4, sorted(vanes)


# ── OCC: colours on the document, not on unnamed faces ───────────────────────


class TestNamedFaceColorReachesTheCafDocument:
    pytestmark = pytest.mark.occ

    def test_an_uncoloured_box_writes_no_colour_rgb(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import export_step

        path = tmp_path / 'plain.step'
        result = export_step(_box_part(), path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'MANIFOLD_SOLID_BREP' in text
        assert 'GEOMETRIC_TOLERANCE' not in text
        assert _colour_rgb_triples(text) == []

    def test_a_coloured_named_face_is_on_the_document(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            FeatureEvaluator, _bind_active_faces, _label_has_color,
            _xcaf_document_with_shape,
        )
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

        part = _box_part()
        part.named_face('Box.top').set_color((1.0, 0.0, 0.0))
        compound, _ = FeatureEvaluator(part).evaluate()
        bindings = _bind_active_faces(compound, part)
        assert 'Box.top' in bindings
        _doc, face_labels = _xcaf_document_with_shape(
            compound, part.name, part=part, bindings=bindings)
        color_tool = XCAFDoc_DocumentTool.ColorTool(_doc.Main())

        painted = []
        unpainted = []
        for identifier, occ_faces in bindings.items():
            styled = any(
                _label_has_color(color_tool, label)
                for label in face_labels.get(identifier, ())
            ) or any(
                _label_has_color(color_tool, occ_face)
                for occ_face in occ_faces
            )
            (painted if styled else unpainted).append(identifier)
        assert 'Box.top' in painted
        assert 'Box.bottom' in unpainted
        assert 'Box.side_0' in unpainted

    def test_a_coloured_named_face_reaches_the_step_file(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import export_step

        part = _box_part()
        part.named_face('Box.top').set_color((0.2, 0.4, 0.8))
        path = tmp_path / 'painted.step'
        result = export_step(part, path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert 'MANIFOLD_SOLID_BREP' in text
        assert 'GEOMETRIC_TOLERANCE' not in text
        triples = _colour_rgb_triples(text)
        assert triples, 'named-face colour never reached COLOUR_RGB'
        assert any(_close_rgb(rgb, (0.2, 0.4, 0.8)) for rgb in triples), triples

    def test_a_raw_shape_without_a_part_stays_unstyled(self):
        """Unnamed faces: the product-only document path is unchanged."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import (
            _iter_occ_faces, _label_has_color, _xcaf_document_with_shape,
        )
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

        box = BRepPrimAPI_MakeBox(10.0, 20.0, 5.0).Shape()
        doc, _face_labels = _xcaf_document_with_shape(box, 'raw')
        color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
        assert not _label_has_color(color_tool, box)
        assert not any(_label_has_color(color_tool, face)
                       for face in _iter_occ_faces(box))
