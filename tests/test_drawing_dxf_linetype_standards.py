"""
tests/test_drawing_dxf_linetype_standards.py
===========================================
U12 check 9: R2013 CENTER / PHANTOM patterns by ``linear_unit``.

Metric dots are DXF 0. Inch lengths are the transcribed ASME Y14.2
tuples, dashes positive and gaps negative.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.backend._styles import (
    DASH_CENTER,
    LINE_WIDTH_DIMENSION,
    _ACAD_LIN_PHANTOM_IN,
    _ACAD_LTSCALE_MM,
    dxf2013_center_pattern,
    dxf2013_pattern_from_dash,
    dxf2013_phantom_pattern,
)
from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES
from kenforma.drawing.layout.sheet_format import SheetFormat


STYLES = (
    Path(__file__).resolve().parent.parent
    / 'kenforma' / 'drawing' / 'backend' / '_styles.py'
)


def _signed(lengths, scale=1.0) -> tuple:
    return tuple(
        float(value) * scale if index % 2 == 0 else -float(value) * scale
        for index, value in enumerate(lengths)
    )


def _linetype_elements(doc, name):
    tags = doc.linetypes.get(name).pattern_tags
    raw = [
        float(tag.value) for tag in tags.tags if tag.code == 49
    ]
    return tuple(raw)


class TestMetricPatterns:
    def test_center_is_signed_centreline_chain_dash(self):
        sheet = Sheet.B()
        expected = dxf2013_pattern_from_dash(CENTRELINE_RULES.chain_dash)
        assert dxf2013_center_pattern(sheet) == expected
        assert expected == dxf2013_pattern_from_dash(DASH_CENTER)
        assert expected == (8.0, -1.2, 1.5, -1.2)

    def test_phantom_is_iso_05_1_with_zero_dots(self):
        sheet = Sheet.B()
        d = float(LINE_WIDTH_DIMENSION)
        assert dxf2013_phantom_pattern(sheet) == (
            24.0 * d, -3.0 * d, 0.0, -3.0 * d, 0.0, -3.0 * d)

    def test_comment_cites_iso_and_unverified_dot(self):
        text = STYLES.read_text(encoding='utf-8')
        assert 'ISO 128-2' in text
        assert '05.1' in text
        assert 'Table 4' in text
        assert 'not verified' in text
        assert 'encoded as length 0' in text
        assert 'CENTRELINE_RULES' in text


class TestInchPatterns:
    def test_center_equals_signed_chain_dash(self):
        sheet = Sheet.B(sheet_format=SheetFormat(linear_unit='IN'))
        expected = dxf2013_pattern_from_dash(CENTRELINE_RULES.chain_dash)
        assert dxf2013_center_pattern(sheet) == expected
        assert all(
            (value > 0.0 if index % 2 == 0 else value < 0.0)
            for index, value in enumerate(expected)
        )

    def test_phantom_equals_transcribed_asme_tuple(self):
        sheet = Sheet.B(sheet_format=SheetFormat(linear_unit='IN'))
        expected = _signed(_ACAD_LIN_PHANTOM_IN, _ACAD_LTSCALE_MM)
        assert dxf2013_phantom_pattern(sheet) == expected
        assert all(
            (value > 0.0 if index % 2 == 0 else value < 0.0)
            for index, value in enumerate(expected)
        )

    def test_comment_cites_asme_y14_2_and_clause(self):
        text = STYLES.read_text(encoding='utf-8')
        assert 'ASME Y14.2' in text
        assert '4.12' in text


@pytest.mark.skipif(
    __import__('importlib').util.find_spec('ezdxf') is None,
    reason='ezdxf required for the R2013 backend',
)
class TestWrittenLinetypes:
    def test_exported_file_matches_the_unit_switch(self, tmp_path):
        import ezdxf

        mm = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='MM', drawing_number='U12'),
        )
        inch = Drawing(
            sheet=Sheet.B(sheet_format=SheetFormat(linear_unit='IN')),
            metadata=DrawingMetadata(title='IN', drawing_number='U12'),
        )
        mm_path = tmp_path / 'mm.dxf'
        in_path = tmp_path / 'in.dxf'
        mm.export(mm_path, backend='dxf2013')
        inch.export(in_path, backend='dxf2013')
        mm_doc = ezdxf.readfile(str(mm_path))
        in_doc = ezdxf.readfile(str(in_path))
        d = float(LINE_WIDTH_DIMENSION)
        center = dxf2013_pattern_from_dash(CENTRELINE_RULES.chain_dash)
        assert _linetype_elements(mm_doc, 'CENTER') == center
        assert _linetype_elements(in_doc, 'CENTER') == center
        assert _linetype_elements(mm_doc, 'PHANTOM') == (
            24.0 * d, -3.0 * d, 0.0, -3.0 * d, 0.0, -3.0 * d)
        assert _linetype_elements(in_doc, 'PHANTOM') == _signed(
            _ACAD_LIN_PHANTOM_IN, _ACAD_LTSCALE_MM)

    def test_patched_chain_dash_changes_written_center(self, tmp_path, monkeypatch):
        import ezdxf

        from kenforma.drawing.layout import lead_rulings
        from kenforma.drawing.layout.lead_rulings import CentrelineRules

        monkeypatch.setattr(
            lead_rulings, 'CENTRELINE_RULES',
            CentrelineRules(chain_dash='12 3 2 3'))
        drawing = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='MM', drawing_number='U12'),
        )
        path = tmp_path / 'patched.dxf'
        drawing.export(path, backend='dxf2013')
        doc = ezdxf.readfile(str(path))
        assert _linetype_elements(doc, 'CENTER') == (12.0, -3.0, 2.0, -3.0)
