"""
tests/test_drawing_backend_dwg.py
=================================
DWG first slice — writer path, entity read-back, honest refusals.

What is measured
----------------
The DXF backend's acceptance number: ``bracket.kendraw``'s ⌀9.525 hole
is a ``CIRCLE`` at r = 4.762500, not a 32-gon. KF1DWG carries that
same R12 stream, so the same number has to survive write→read of a
``.dwg``. That test needs OCC and is marked ``occ``.

Everything else is pure Python, so the cloud tier still pins the
contract:

* a sheet-only ``Drawing.export(backend='kf1dwg')`` round-trips TEXT and
  a sheet POLYLINE
* a hand-built ``CIRCLE`` at the bracket hole radius survives the
  codec without a part
* vendor ``AC10xx`` DWG is refused
* a DXF handed in as DWG is refused
* a corrupt CRC is refused
* ``import_dwg`` refuses Drawing/Part reconstruction, including of a
  KF1DWG it could otherwise unwrap
* ``examples/dwg_first_slice.py`` writes, reads, and refuses import
* the exact-curve release gate that D6 Q3 put on DXF also covers DWG

Not AutoCAD parity. Not DualBrep. Not Decision 9.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip('ezdxf', reason='ezdxf required for the DWG first slice')

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.backend import get_backend
from kenforma.drawing.backend.dwg import DWGBackend
from kenforma.drawing.document import (
    DRAFT_ONLY_UNTIL_EXACT_BACKEND,
    DRAFT_ONLY_UNTIL_EXACT_BACKENDS,
    RELEASE_BACKEND,
    ReleaseRefused,
)
# Public package path — the one examples/dwg_first_slice.py uses.
# ``from kenforma.drawing.dwg import …`` after ``from kenforma.drawing
# import Drawing`` is what the laptop gate failed on (PEP 562).
from kenforma.drawing import (
    DWGFormatError,
    DWGRoundTripRefused,
    FIRST_SLICE_MAGIC,
    entity_census,
    import_dwg,
    read_first_slice_dwg,
    write_first_slice_dwg,
)


REPO = Path(__file__).resolve().parent.parent
EXAMPLE = REPO / 'examples' / 'dwg_first_slice.py'
DRAWINGS = REPO / 'drawings'

BRACKET_HOLE_RADIUS = 9.525 / 2


def _sheet_drawing() -> Drawing:
    return Drawing(
        sheet=Sheet.B(scale='1:1'),
        metadata=DrawingMetadata(
            title='DWG first slice',
            drawing_number='DWG-1',
            author='tests',
        ),
    )


def _circle_doc(radius=BRACKET_HOLE_RADIUS):
    import ezdxf

    doc = ezdxf.new('R12', setup=True)
    doc.modelspace().add_circle((100.0, 80.0), radius)
    return doc


# ── Registry ─────────────────────────────────────────────────────────────────

def test_dwg_is_a_distinct_backend():
    backend = get_backend('kf1dwg')
    assert isinstance(backend, DWGBackend)
    assert type(backend) is not type(get_backend('dxf'))


def test_exact_curve_gate_covers_dwg_without_replacing_dxf():
    assert DRAFT_ONLY_UNTIL_EXACT_BACKEND == 'dxf'
    assert DRAFT_ONLY_UNTIL_EXACT_BACKENDS == frozenset(
        {'dxf', 'dxf2013', 'kf1dwg'})
    assert RELEASE_BACKEND == 'latex'


# ── Writer path, no OCC ──────────────────────────────────────────────────────

class TestSheetOnlyRoundTrip:
    """A Drawing with no part still writes a measurable DWG."""

    def test_export_writes_kf1dwg_magic(self, tmp_path):
        out = tmp_path / 'sheet.kf1dwg'
        _sheet_drawing().export(out, backend='kf1dwg')
        raw = out.read_bytes()
        assert raw.startswith(FIRST_SLICE_MAGIC)
        assert not raw.startswith(b'AC10')

    def test_read_back_has_sheet_geometry_and_title_text(self, tmp_path):
        out = tmp_path / 'sheet.kf1dwg'
        _sheet_drawing().export(out, backend='kf1dwg')
        census = entity_census(read_first_slice_dwg(out))

        assert census.get('POLYLINE', 0) >= 1, (
            'the sheet border is a closed polyline; a DWG without one '
            'wrote nothing')
        assert census.get('TEXT', 0) >= 1, (
            'the title block letters; a DWG without TEXT dropped it')


class TestCodecPreservesACircle:
    """The DXF acceptance number, without a part or OCC."""

    def test_the_hole_radius_survives_write_then_read(self, tmp_path):
        out = tmp_path / 'hole.kf1dwg'
        write_first_slice_dwg(_circle_doc(), out)
        circles = [
            e for e in read_first_slice_dwg(out).modelspace()
            if e.dxftype() == 'CIRCLE'
        ]
        assert len(circles) == 1
        assert circles[0].dxf.radius == pytest.approx(
            BRACKET_HOLE_RADIUS, abs=1e-9)


# ── Honest refusals ──────────────────────────────────────────────────────────

class TestVendorDwgIsRefused:
    def test_read_refuses_ac1032(self, tmp_path):
        path = tmp_path / 'vendor.dwg'
        path.write_bytes(b'AC1032' + b'\x00' * 64)
        with pytest.raises(DWGFormatError, match='vendor'):
            read_first_slice_dwg(path)

    def test_import_refuses_ac1032(self, tmp_path):
        path = tmp_path / 'vendor.dwg'
        path.write_bytes(b'AC1032' + b'\x00' * 64)
        with pytest.raises(DWGRoundTripRefused, match='vendor'):
            import_dwg(path)


class TestDxfIsNotDwg:
    def test_read_refuses_a_renamed_dxf(self, tmp_path):
        import ezdxf

        dxf = tmp_path / 'sheet.dxf'
        ezdxf.new('R12', setup=True).saveas(str(dxf))
        renamed = tmp_path / 'sheet.dwg'
        renamed.write_bytes(dxf.read_bytes())
        with pytest.raises(DWGFormatError, match='DXF'):
            read_first_slice_dwg(renamed)


class TestCorruptWrapperIsRefused:
    def test_crc_mismatch(self, tmp_path):
        out = tmp_path / 'bad.kf1dwg'
        write_first_slice_dwg(_circle_doc(), out)
        raw = bytearray(out.read_bytes())
        raw[-1] ^= 0xFF
        out.write_bytes(raw)
        with pytest.raises(DWGFormatError, match='CRC'):
            read_first_slice_dwg(out)

    def test_truncated_header(self, tmp_path):
        out = tmp_path / 'short.kf1dwg'
        out.write_bytes(FIRST_SLICE_MAGIC)
        with pytest.raises(DWGFormatError, match='truncated'):
            read_first_slice_dwg(out)


class TestImportIsNotADrawingRoundTrip:
    """Entity read-back is not import. ``import_dwg`` always refuses."""

    def test_refuses_a_file_it_could_unwrap(self, tmp_path):
        out = tmp_path / 'sheet.kf1dwg'
        _sheet_drawing().export(out, backend='kf1dwg')
        read_first_slice_dwg(out)  # entity path works
        with pytest.raises(DWGRoundTripRefused, match='one-way'):
            import_dwg(out)

    def test_refuses_unknown_bytes(self, tmp_path):
        path = tmp_path / 'nope.dwg'
        path.write_bytes(b'not a dwg')
        with pytest.raises(DWGRoundTripRefused, match='not a recognised'):
            import_dwg(path)


# ── Public package export ────────────────────────────────────────────────────

def test_dwg_names_import_from_the_drawing_package():
    """The example's import line. Bound on the module, not __getattr__."""
    import kenforma.drawing as drawing

    for name in ('DWGFormatError', 'DWGRoundTripRefused',
                 'FIRST_SLICE_MAGIC', 'FIRST_SLICE_VERSION',
                 'entity_census', 'import_dwg',
                 'read_first_slice_dwg', 'write_first_slice_dwg'):
        assert name in drawing.__dict__, (
            f'{name} is not bound on kenforma.drawing; '
            f'from kenforma.drawing import {name} will ImportError')
        assert name in drawing.__all__, name


def test_the_submodule_is_still_reachable_after_the_package_import():
    """The laptop failure: Drawing imported first, then .dwg."""
    from kenforma.drawing import Drawing as _Drawing  # noqa: F401
    from kenforma.drawing.dwg import read_first_slice_dwg as _read
    assert _read is read_first_slice_dwg


# ── Example ──────────────────────────────────────────────────────────────────

class TestTheExample:
    def test_the_script_is_shipped(self):
        assert EXAMPLE.is_file()

    def test_the_script_imports_from_the_package_not_the_submodule(self):
        source = EXAMPLE.read_text(encoding='utf-8')
        assert 'from kenforma.drawing.dwg import' not in source
        assert 'from kenforma.drawing import' in source
        assert 'read_first_slice_dwg' in source

    def test_it_writes_reads_and_refuses_import(self, tmp_path):
        out = tmp_path / 'example.dwg'
        completed = subprocess.run(
            [sys.executable, str(EXAMPLE), str(out)],
            check=True, capture_output=True, text=True,
        )
        assert out.is_file()
        assert out.read_bytes().startswith(FIRST_SLICE_MAGIC)
        census = entity_census(read_first_slice_dwg(out))
        assert census.get('POLYLINE', 0) >= 1
        assert census.get('TEXT', 0) >= 1
        assert 'refused Drawing reconstruction' in completed.stdout
        with pytest.raises(DWGRoundTripRefused):
            import_dwg(out)


# ── Release gate (D6 Q3, now covering DWG) ───────────────────────────────────

class TestDwgReleaseGate:
    def test_a_sheet_with_no_curves_can_release_as_dwg(self, tmp_path):
        out = tmp_path / 'sheet.kf1dwg'
        written = _sheet_drawing().release(out, backend='kf1dwg')
        assert written == out.resolve()
        assert read_first_slice_dwg(written)

    def test_gdt_still_releases_only_through_latex(self, tmp_path):
        from kenforma.drawing.annotation.gdt import FeatureControlFrame

        drawing = _sheet_drawing()
        drawing.annotations.append(
            FeatureControlFrame.__new__(FeatureControlFrame))
        assert drawing.has_gdt()
        with pytest.raises(ReleaseRefused, match='GD&T'):
            drawing.release(tmp_path / 'gdt.kf1dwg', backend='kf1dwg')


def test_decision_9_warn_set_is_empty():
    """Boolean STEP export is no longer warn-and-write."""
    from kenforma.export.step import BOOLEAN_STEP_WARN_KINDS

    assert BOOLEAN_STEP_WARN_KINDS == frozenset()


# ── OCC: the DXF acceptance number, through DWG ──────────────────────────────

def _render_kendraw(name, tmp_path, backend='kf1dwg'):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.drawing._runner import draw_kendraw_file

    out = tmp_path / f'{name}.kf1dwg'
    result = draw_kendraw_file(DRAWINGS / f'{name}.kendraw', out=out,
                               backend=backend)
    assert result.success, result.errors
    return result, out


@pytest.mark.occ
class TestTheHoleIsACircleInDwg:
    """The design section's 0.02293 mm, going to zero, in the DWG."""

    def test_the_four_holes_are_circle_entities(self, tmp_path):
        _result, out = _render_kendraw('bracket', tmp_path)
        circles = [
            e for e in read_first_slice_dwg(out).modelspace()
            if e.dxftype() == 'CIRCLE'
        ]
        assert len(circles) == 4
        for circle in circles:
            assert circle.dxf.radius == pytest.approx(
                BRACKET_HOLE_RADIUS, abs=1e-9)

    def test_export_does_not_refuse_the_mugs_b_splines(self, tmp_path):
        """A draft is the thing you look at while deciding."""
        _result, out = _render_kendraw('coffee_mug', tmp_path)
        census = entity_census(read_first_slice_dwg(out))
        assert census.get('POLYLINE', 0) >= 1


class _Toleranced:
    def __init__(self, tolerance):
        self.tolerance = tolerance

    def uses_default_tolerance(self) -> bool:
        return False


def _coarse_polygon_drawing():
    """``bracket``'s 32-gon at ``bracket``'s ±0.025 — no OCC."""
    import math

    from kenforma.drawing import HiddenLineData, OrthographicView
    from kenforma.drawing.annotation.tolerance import BilateralTol
    from kenforma.drawing.view._hidden_line import ProjectedPolyline

    radius, sides = BRACKET_HOLE_RADIUS, 32
    polygon = ProjectedPolyline([
        (radius * math.cos(2 * math.pi * i / sides),
         radius * math.sin(2 * math.pi * i / sides))
        for i in range(sides + 1)])

    class _Part:
        name = 'coarse'

    view = OrthographicView(part=_Part(), projection='top', pos=(100.0, 100.0))
    data = HiddenLineData()
    data.visible_sharp.append(polygon)
    data.recompute_bbox()
    view._hidden_line_data = data

    drawing = Drawing(sheet=Sheet.B())
    drawing.views.append(view)
    drawing.annotations.append(_Toleranced(BilateralTol(0.025)))
    return drawing


def test_release_refuses_a_coarse_polygon_as_dwg(tmp_path):
    """D6 Q3 applies to KF1DWG: a 32-gon hole is not releasable."""
    with pytest.raises(ReleaseRefused, match='KF1DWG'):
        _coarse_polygon_drawing().release(
            tmp_path / 'coarse.kf1dwg', backend='kf1dwg')


def test_export_still_writes_the_coarse_polygon(tmp_path):
    """A draft is the thing you look at while deciding."""
    out = tmp_path / 'coarse.kf1dwg'
    _coarse_polygon_drawing().export(out, backend='kf1dwg')
    assert out.read_bytes().startswith(FIRST_SLICE_MAGIC)


# ── Check 26: rename, refusal, magic-on-.dwg ─────────────────────────────────

def test_backend_dwg_raises_and_writes_nothing(tmp_path):
    dest = tmp_path / 'nope.dwg'
    with pytest.raises(ValueError, match='kf1dwg') as raised:
        _sheet_drawing().export(dest, backend='dwg')
    message = str(raised.value)
    assert 'external converter' in message
    assert not dest.exists()


def test_kf1dwg_magic_on_a_dwg_suffix_still_reads(tmp_path):
    out = tmp_path / 'sheet.kf1dwg'
    _sheet_drawing().export(out, backend='kf1dwg')
    renamed = tmp_path / 'legacy.dwg'
    renamed.write_bytes(out.read_bytes())
    census = entity_census(read_first_slice_dwg(renamed))
    assert census.get('POLYLINE', 0) >= 1
    assert census.get('TEXT', 0) >= 1


def test_vendor_dwg_without_the_magic_is_not_kf1dwg(tmp_path):
    path = tmp_path / 'vendor.dwg'
    path.write_bytes(b'AC1032' + b'\x00' * 64)
    with pytest.raises(DWGFormatError):
        read_first_slice_dwg(path)


_FORBIDDEN_WRAPPER_NAMES = ('TrustedDWG', 'RealDWG', 'Autodesk')
_USER_FACING = (
    REPO / 'kenforma' / 'drawing' / 'backend' / '__init__.py',
    REPO / 'kenforma' / 'export' / 'dwg_converter.py',
    REPO / 'kenforma' / 'ui' / 'primary_chrome.py',
    REPO / 'examples' / 'dwg_first_slice.py',
)


def test_user_facing_strings_do_not_claim_vendor_dwg():
    for path in _USER_FACING:
        text = path.read_text(encoding='utf-8')
        for name in _FORBIDDEN_WRAPPER_NAMES:
            assert name not in text, f'{path.name} contains {name}'
    chrome = (REPO / 'kenforma' / 'ui' / 'primary_chrome.py').read_text(
        encoding='utf-8')
    assert 'Export DWG…' in chrome
    example = (REPO / 'examples' / 'dwg_first_slice.py').read_text(
        encoding='utf-8')
    assert "backend='kf1dwg'" in example
