"""Tests for pure-Python GD&T Feature Control Frames, Surface Finish & Weld Symbols."""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.gdt_symbols import (
    DatumRef,
    FeatureControlFrame,
    GDTCharacteristic,
    MaterialModifier,
    SurfaceFinishSymbol,
    WeldSymbol,
)
from kenforma.units import degree, inch, mm


def test_all_14_asme_characteristics_and_form_datum_refusal():
    assert len(GDTCharacteristic) == 14
    for char in GDTCharacteristic:
        datums = () if char.is_pure_form else ('A',)
        fcf = FeatureControlFrame(char, 0.05 * mm, datums=datums)
        svg = fcf.to_svg(0.0, 0.0)
        root = ET.fromstring(svg)
        assert root.tag == 'g'
        assert char.glyph in [el.text for el in root.findall('text')]

    # Pure form tolerances MUST refuse datums
    for form_char in (
        GDTCharacteristic.FLATNESS,
        GDTCharacteristic.STRAIGHTNESS,
        GDTCharacteristic.CIRCULARITY,
        GDTCharacteristic.CYLINDRICITY,
    ):
        with pytest.raises(ValueError, match='Pure form tolerance'):
            FeatureControlFrame(form_char, 0.02 * mm, datums=['A'])


def test_composite_multi_datum_fcf_svg_and_dict():
    lower = FeatureControlFrame(
        GDTCharacteristic.POSITION,
        0.05 * mm,
        diameter_zone=True,
        modifier=MaterialModifier.MMC,
        datums=['A'],
    )
    upper = FeatureControlFrame(
        GDTCharacteristic.POSITION,
        0.20 * mm,
        diameter_zone=True,
        modifier=MaterialModifier.MMC,
        datums=[DatumRef('A'), DatumRef('B', MaterialModifier.MMC), DatumRef('C')],
        lower_segment=lower,
    )

    data = upper.to_dict()
    assert data['characteristic'] == 'position'
    assert data['tolerance_mm'] == pytest.approx(0.20)
    assert len(data['datums']) == 3
    assert data['lower_segment']['tolerance_mm'] == pytest.approx(0.05)

    svg = upper.to_svg(10.0 * mm, 25.0 * mm)
    root = ET.fromstring(svg)
    assert 'translate(10.000,25.000)' in root.attrib['transform']
    texts = [el.text for el in root.findall('text')]
    assert 'Ø0.2Ⓜ' in texts
    assert 'BⓂ' in texts
    assert 'Ø0.05Ⓜ' in texts


def test_surface_finish_and_weld_symbols():
    sf = SurfaceFinishSymbol(ra_um=1.6, rz_um=6.3, lay_direction='⊥', machining_required=True)
    sf_root = ET.fromstring(sf.to_svg(5.0, 10.0))
    assert sf_root.tag == 'g'
    sf_texts = [el.text for el in sf_root.findall('text')]
    assert 'Ra 1.6' in sf_texts and 'Rz 6.3' in sf_texts and '⊥' in sf_texts
    assert sf.to_dict()['machining_required'] is True

    sf_no_mach = SurfaceFinishSymbol(ra_um=3.2, machining_required=False)
    assert ET.fromstring(sf_no_mach.to_svg()).find('circle') is not None

    for wtype in ('fillet', 'v_groove', 'bevel_groove', 'plug', 'spot'):
        w = WeldSymbol(
            wtype,
            0.25 * inch,
            length=50.0 * mm,
            pitch=100.0 * mm,
            side='both',
            all_around=True,
            field_weld=True,
            tail_note='GMAW & <WPS-1>',
        )
        svg = w.to_svg(2.0, 4.0)
        root = ET.fromstring(svg)
        assert root.tag == 'g'
        assert '&amp;' in svg and '&lt;WPS-1&gt;' in svg
        assert w.to_dict()['leg_size_mm'] == pytest.approx(6.35, abs=1e-6)


def test_pint_typeerror_refusals():
    with pytest.raises(TypeError, match='length Quantity'):
        FeatureControlFrame(GDTCharacteristic.FLATNESS, 0.05)
    with pytest.raises(TypeError, match='length Quantity'):
        FeatureControlFrame(GDTCharacteristic.PERPENDICULARITY, 0.5 * degree, datums=['A'])
    with pytest.raises(TypeError, match='length Quantity'):
        WeldSymbol('fillet', 6.0)
    with pytest.raises(TypeError, match='length Quantity'):
        WeldSymbol('fillet', 6.0 * mm, length=50.0)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.drawing.gdt_symbols import GDTCharacteristic, FeatureControlFrame, SurfaceFinishSymbol, WeldSymbol\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
