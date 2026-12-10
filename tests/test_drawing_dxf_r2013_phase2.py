"""
tests/test_drawing_dxf_r2013_phase2.py
=====================================
G16 phase 2: R2013+ entity coverage (ELLIPSE, SPLINE) and the
LibreDWG-only vendor DWG route.

Each test here is new against main: R2013 on main tessellates an
ellipse or spline, ``export_drawing_to_dwg`` is absent, and the
drawing verbs do not include ``export_dxf_r2013``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import pytest

pytest.importorskip('ezdxf', reason='ezdxf required for the R2013 backend')

from kenforma.drawing import (  # noqa: E402
    Drawing,
    DrawingMetadata,
    Sheet,
    OrthographicView,
    HiddenLineData,
)
from kenforma.drawing.view._hidden_line import ProjectedCurve  # noqa: E402


@dataclass(frozen=True)
class _Face:
    identifier: str = 'edge'


class _Part:
    name = 'r2013-ph2'


def _view(length=10.0, *, scale='1:1', pos=(80.0, 80.0)):
    view = OrthographicView(part=_Part(), projection='top', pos=pos, scale=scale)
    face = _Face()
    data = HiddenLineData()
    data.face_to_polylines[face] = [[(0.0, 0.0), (length, 0.0)]]
    data.visible_sharp.append([(0.0, 0.0), (length, 0.0)])
    data.recompute_bbox()
    view._hidden_line_data = data
    return view, face


class _Poly(list):
    def __init__(self, points, curve):
        super().__init__(points)
        self.curve = curve


def _drawing(view, *, annotations=()):
    drawing = Drawing(
        sheet=Sheet.B(scale='1:1'),
        metadata=DrawingMetadata(
            title='R2013 phase 2', drawing_number='G16', author='tests'),
    )
    drawing.views.append(view)
    drawing.annotations.extend(annotations)
    return drawing


def _export(drawing, tmp_path, name='sheet.dxf', *, backend='dxf2013'):
    out = tmp_path / name
    drawing.export(out, backend=backend)
    return out


def _read(path):
    import ezdxf
    return ezdxf.readfile(str(path))


def _types(doc):
    return {e.dxftype() for e in doc.modelspace()}


def _ellipse_curve():
    return ProjectedCurve(
        kind='ellipse',
        center=(0.0, 0.0),
        major_axis=(10.0, 0.0),
        ratio=0.5,
    )


def _spline_curve():
    return ProjectedCurve(
        kind='spline',
        control_points=((0.0, 0.0), (4.0, 6.0), (10.0, 0.0)),
        knots=(0.0, 0.0, 0.0, 1.0, 1.0, 1.0),
        degree=2,
        periodic=False,
    )


class TestR2013EllipseEntity:
    def test_header_is_ac1027(self, tmp_path):
        view, _face = _view()
        view._hidden_line_data.visible_sharp.append(
            _Poly([(10.0, 0.0), (0.0, 5.0), (-10.0, 0.0)], _ellipse_curve()))
        doc = _read(_export(_drawing(view), tmp_path, 'ellipse.dxf'))
        assert doc.header['$ACADVER'] == 'AC1027'

    def test_round_trip_centre_major_and_ratio(self, tmp_path):
        view, _face = _view()
        view._hidden_line_data.visible_sharp.append(
            _Poly([(10.0, 0.0), (0.0, 5.0), (-10.0, 0.0)], _ellipse_curve()))
        path = _export(_drawing(view), tmp_path, 'ellipse.dxf')
        doc = _read(path)
        assert doc.audit().has_errors is False
        ellipses = [e for e in doc.modelspace() if e.dxftype() == 'ELLIPSE']
        assert ellipses, 'R2013 must emit a true ELLIPSE, not a polyline'
        entity = ellipses[0]
        major = entity.dxf.major_axis
        assert (major.x, major.y) == pytest.approx((10.0, 0.0), abs=1e-4)
        assert float(entity.dxf.ratio) == pytest.approx(0.5, abs=1e-9)


class TestR2013SplineEntity:
    def test_header_is_ac1027(self, tmp_path):
        view, _face = _view()
        view._hidden_line_data.visible_sharp.append(
            _Poly([(0.0, 0.0), (4.0, 6.0), (10.0, 0.0)], _spline_curve()))
        doc = _read(_export(_drawing(view), tmp_path, 'spline.dxf'))
        assert doc.header['$ACADVER'] == 'AC1027'

    def test_round_trip_control_points_and_degree(self, tmp_path):
        view, _face = _view()
        view._hidden_line_data.visible_sharp.append(
            _Poly([(0.0, 0.0), (4.0, 6.0), (10.0, 0.0)], _spline_curve()))
        path = _export(_drawing(view), tmp_path, 'spline.dxf')
        doc = _read(path)
        assert doc.audit().has_errors is False
        splines = [e for e in doc.modelspace() if e.dxftype() == 'SPLINE']
        assert splines, 'R2013 must emit a true SPLINE, not a polyline'
        entity = splines[0]
        assert int(entity.dxf.degree) == 2
        poles = []
        for pole in entity.control_points:
            if hasattr(pole, 'x'):
                poles.append((pole.x, pole.y))
            else:
                poles.append((float(pole[0]), float(pole[1])))
        assert len(poles) == 3
        dx = poles[-1][0] - poles[0][0]
        dy = poles[-1][1] - poles[0][1]
        assert (dx, dy) == pytest.approx((10.0, 0.0), abs=1e-4)


class TestR12StaysPolyline:
    def test_r12_does_not_emit_ellipse_or_spline(self, tmp_path):
        view, _face = _view()
        view._hidden_line_data.visible_sharp.append(
            _Poly([(10.0, 0.0), (0.0, 5.0), (-10.0, 0.0)], _ellipse_curve()))
        view._hidden_line_data.visible_sharp.append(
            _Poly([(0.0, 0.0), (4.0, 6.0), (10.0, 0.0)], _spline_curve()))
        doc = _read(_export(_drawing(view), tmp_path, 'r12.dxf', backend='dxf'))
        kinds = _types(doc)
        assert 'ELLIPSE' not in kinds
        assert 'SPLINE' not in kinds
        assert doc.header['$ACADVER'] == 'AC1009'


class TestUnsupportedCurveRefusal:
    def test_hyperbola_is_not_rewritten_as_ellipse(self, tmp_path):
        from kenforma.drawing.view._hidden_line import R2013_EXACT_KINDS

        assert 'ellipse' in R2013_EXACT_KINDS
        assert 'spline' in R2013_EXACT_KINDS
        assert 'hyperbola' not in R2013_EXACT_KINDS
        assert 'parabola' not in R2013_EXACT_KINDS
        view, _face = _view()
        view._hidden_line_data.visible_sharp.append(
            _Poly(
                [(0.0, 0.0), (3.0, 4.0), (6.0, 1.0)],
                ProjectedCurve(kind='hyperbola'),
            ))
        doc = _read(_export(_drawing(view), tmp_path, 'hyp.dxf'))
        assert [e for e in doc.modelspace() if e.dxftype() == 'ELLIPSE'] == []
        assert [e for e in doc.modelspace() if e.dxftype() == 'SPLINE'] == []

    def test_backend_dwg_still_names_kf1dwg_and_converter(self, tmp_path):
        from kenforma.export import dwg_converter

        assert hasattr(dwg_converter, 'export_drawing_to_dwg')
        view, _face = _view()
        dest = tmp_path / 'nope.dwg'
        with pytest.raises(ValueError, match='kf1dwg') as raised:
            _drawing(view).export(dest, backend='dwg')
        assert 'external converter' in str(raised.value)
        assert not dest.exists()


class TestCuttingPlaneArrows:
    def test_arrows_key_emits_distinct_entities(self, tmp_path, monkeypatch):
        from kenforma.drawing.backend.dxf_r2013 import DXFR2013Backend
        from kenforma.drawing.layout.lead_rulings import cutting_plane_style_for
        from kenforma.drawing.layout.sheet_format import SheetFormat
        from kenforma.drawing.view import section as section_mod

        sheet = Sheet.B(sheet_format=SheetFormat(linear_unit='MM'))
        style = cutting_plane_style_for(sheet)
        geom = {
            'style': style,
            'segments': (((40.0, 80.0), (160.0, 80.0)),),
            'arrows': (
                ((40.0, 80.0), (40.0, 86.0)),
                ((40.0, 86.0), (38.5, 84.0)),
                ((40.0, 86.0), (41.5, 84.0)),
            ),
            'texts': ((40.0, 95.0, 'A'),),
            'letter': 'A',
        }

        class _Section:
            def label_draw_args(self):
                return (100.0, 40.0, 'SECTION A-A', 3.5)

        monkeypatch.setattr(
            section_mod, 'cutting_plane_geometry', lambda _view: geom)
        drawing = _drawing(_view()[0])
        drawing.sheet = sheet
        out = tmp_path / 'arrows.dxf'
        backend = DXFR2013Backend()
        backend.begin_drawing(drawing, out)
        backend._render_section_label(_Section())
        backend.finalize(out)
        doc = _read(out)
        arrows = [
            e for e in doc.modelspace()
            if e.dxftype() == 'LINE'
            and e.dxf.layer == 'CUTTING-PLANE'
            and e.dxf.linetype in ('Continuous', 'BYLAYER')
        ]
        chain = [
            e for e in doc.modelspace()
            if e.dxf.hasattr('linetype') and e.dxf.linetype == 'CUTTING-PLANE'
        ]
        assert chain
        assert len(arrows) >= 3
        assert any(e is not c for e in arrows for c in chain)


class TestVendorDwgRoute:
    def test_missing_converter_refuses_and_writes_nothing(
            self, tmp_path, monkeypatch):
        import shutil

        from kenforma.export.dwg_converter import (
            DwgConverterError,
            export_drawing_to_dwg,
            set_user_converter_path,
        )

        monkeypatch.setattr(shutil, 'which', lambda _name: None)
        set_user_converter_path(None)
        monkeypatch.delenv('KENFORMA_DWG_CONVERTER', raising=False)
        dest = tmp_path / 'part.dwg'
        with pytest.raises(DwgConverterError, match='LibreDWG'):
            export_drawing_to_dwg(_drawing(_view()[0]), dest)
        assert not dest.exists()

    def test_converter_path_writes_r2013_then_dwg(self, tmp_path, monkeypatch):
        import shutil
        import subprocess

        from kenforma.export.dwg_converter import (
            CONVERTER_TIMEOUT_S,
            export_drawing_to_dwg,
            set_user_converter_path,
        )

        monkeypatch.setattr(
            shutil, 'which',
            lambda name: '/usr/bin/dxf2dwg' if name == 'dxf2dwg' else None)
        set_user_converter_path(None)
        monkeypatch.delenv('KENFORMA_DWG_CONVERTER', raising=False)
        seen = {}

        def fake_run(argv, **kwargs):
            seen['argv'] = list(argv)
            seen['kwargs'] = kwargs
            Path(argv[argv.index('-o') + 1]).write_bytes(b'AC1027-DWG')
            return subprocess.CompletedProcess(argv, 0, '', '')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        dest = tmp_path / 'part.dwg'
        written = export_drawing_to_dwg(_drawing(_view()[0]), dest)
        assert written == [dest]
        assert dest.read_bytes() == b'AC1027-DWG'
        assert seen['argv'][0].endswith('dxf2dwg')
        assert seen['kwargs'].get('timeout') == CONVERTER_TIMEOUT_S
        dxf_arg = Path(seen['argv'][-1])
        assert dxf_arg.suffix == '.dxf'


class TestDrawingVerbs:
    def test_export_dxf_r2013_verb_writes_ac1027(self, tmp_path):
        from kenforma.drawing.commands import drawing_verbs

        verb = next(v for v in drawing_verbs() if v.id == 'export_dxf_r2013')
        assert verb.label == 'Export DXF (R2013)…'
        drawing = _drawing(_view()[0])
        result = verb.run(drawing, path=tmp_path / 'via-verb.dxf')
        assert result.refused is None
        doc = _read(result.path)
        assert doc.header['$ACADVER'] == 'AC1027'

    def test_export_dwg_verb_is_labelled_kf1dwg(self):
        from kenforma.drawing.commands import drawing_verbs

        labels = {v.id: v.label for v in drawing_verbs()}
        assert labels['export_dwg'] == 'Export Kenforma DWG (KF1)'
        assert labels['export_dwg_converter'] == 'Export DWG…'
        tooltips = {v.id: v.tooltip for v in drawing_verbs()}
        assert 'AutoCAD' in tooltips['export_dwg']
        assert 'LibreDWG' in tooltips['export_dwg_converter']
        assert 'ODA' not in tooltips['export_dwg_converter']
        assert labels['export_dwg_converter'].endswith('…')
        assert '…' not in labels['export_dwg']

    def test_export_dwg_converter_summary_lists_paths(
            self, tmp_path, monkeypatch):
        import shutil
        import subprocess

        from kenforma.drawing.commands import drawing_verbs
        from kenforma.export.dwg_converter import set_user_converter_path

        monkeypatch.setattr(
            shutil, 'which',
            lambda name: '/usr/bin/dxf2dwg' if name == 'dxf2dwg' else None)
        set_user_converter_path(None)
        monkeypatch.delenv('KENFORMA_DWG_CONVERTER', raising=False)

        def fake_run(argv, **kwargs):
            Path(argv[argv.index('-o') + 1]).write_bytes(b'DWG')
            return subprocess.CompletedProcess(argv, 0, '', '')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        verb = next(
            v for v in drawing_verbs() if v.id == 'export_dwg_converter')
        dest = tmp_path / 'via-verb.dwg'
        result = verb.run(_drawing(_view()[0]), path=dest)
        assert result.refused is None
        assert result.summary.startswith('Exported DWG (via converter)')
        assert str(dest) in result.summary
        assert result.path == [dest]


class TestVendorDwgMultiSheet:
    def test_returns_every_sheet_and_sets_last_export_paths(
            self, tmp_path, monkeypatch):
        import shutil
        import subprocess

        from kenforma.export.dwg_converter import (
            export_drawing_to_dwg,
            set_user_converter_path,
        )

        monkeypatch.setattr(
            shutil, 'which',
            lambda name: '/usr/bin/dxf2dwg' if name == 'dxf2dwg' else None)
        set_user_converter_path(None)
        monkeypatch.delenv('KENFORMA_DWG_CONVERTER', raising=False)

        def fake_run(argv, **kwargs):
            Path(argv[argv.index('-o') + 1]).write_bytes(b'DWG')
            return subprocess.CompletedProcess(argv, 0, '', '')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        drawing = _drawing(_view()[0])
        drawing.add_sheet()
        dest = tmp_path / 'multi.dwg'
        written = export_drawing_to_dwg(drawing, dest)
        assert len(written) == 2
        assert all(path.is_file() for path in written)
        assert drawing.last_export_paths == tuple(written)
        assert {path.name for path in written} == {
            'multi-sh1.dwg', 'multi-sh2.dwg',
        }

    def test_stale_last_export_paths_outside_tmp_are_ignored(
            self, tmp_path, monkeypatch):
        import shutil
        import subprocess

        from kenforma.export.dwg_converter import (
            export_drawing_to_dwg,
            set_user_converter_path,
        )

        monkeypatch.setattr(
            shutil, 'which',
            lambda name: '/usr/bin/dxf2dwg' if name == 'dxf2dwg' else None)
        set_user_converter_path(None)
        monkeypatch.delenv('KENFORMA_DWG_CONVERTER', raising=False)
        seen = []

        def fake_run(argv, **kwargs):
            dest = Path(argv[argv.index('-o') + 1])
            dest.write_bytes(b'DWG')
            seen.append(Path(argv[-1]))
            return subprocess.CompletedProcess(argv, 0, '', '')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        stale = tmp_path / 'stale.dxf'
        stale.write_text('0\nEOF\n', encoding='ascii')
        drawing = _drawing(_view()[0])
        drawing.last_export_paths = (stale,)
        dest = tmp_path / 'fresh.dwg'
        written = export_drawing_to_dwg(drawing, dest)
        assert written == [dest]
        assert all(stale not in path.parents and path != stale for path in seen)
        assert all('kenforma-dwg-export-' in str(path) for path in seen)

    def test_sheet_two_failure_names_sheet_and_deletes_earlier(
            self, tmp_path, monkeypatch):
        import shutil
        import subprocess

        from kenforma.export.dwg_converter import (
            DwgConverterError,
            export_drawing_to_dwg,
            set_user_converter_path,
        )

        monkeypatch.setattr(
            shutil, 'which',
            lambda name: '/usr/bin/dxf2dwg' if name == 'dxf2dwg' else None)
        set_user_converter_path(None)
        monkeypatch.delenv('KENFORMA_DWG_CONVERTER', raising=False)
        calls = {'n': 0}

        def fake_run(argv, **kwargs):
            calls['n'] += 1
            dest = Path(argv[argv.index('-o') + 1])
            if calls['n'] == 1:
                dest.write_bytes(b'DWG1')
                return subprocess.CompletedProcess(argv, 0, '', '')
            return subprocess.CompletedProcess(argv, 1, '', 'fail')

        monkeypatch.setattr(subprocess, 'run', fake_run)
        drawing = _drawing(_view()[0])
        drawing.add_sheet()
        dest = tmp_path / 'partial.dwg'
        with pytest.raises(DwgConverterError, match=r'sheet 2') as raised:
            export_drawing_to_dwg(drawing, dest)
        assert 'sh2' in str(raised.value) or 'sheet 2' in str(raised.value)
        leftovers = list(tmp_path.glob('*.dwg'))
        assert leftovers == []
        assert drawing.last_export_paths == ()


class TestR2013EllipseViewRotation:
    def test_major_axis_follows_to_sheet_linear_map(self, tmp_path):
        from kenforma.drawing.backend.dxf_r2013 import DXFR2013Backend

        class _MS:
            def __init__(self):
                self.added = None

            def add_ellipse(self, center, major, ratio, **kwargs):
                self.added = (center, major, ratio)

        backend = DXFR2013Backend()
        backend.modelspace = _MS()

        def rotate_to_sheet(point):
            x, y = point
            return (-y + 80.0, x + 40.0)

        curve = _ellipse_curve()
        assert backend._add_ellipse(curve, 1.0, rotate_to_sheet, {})
        center, major, ratio = backend.modelspace.added
        assert center == pytest.approx((80.0, 40.0), abs=1e-9)
        assert major == pytest.approx((0.0, 10.0), abs=1e-9)
        assert ratio == pytest.approx(0.5, abs=1e-9)


class _FakePnt:
    def __init__(self, x, y, z=0.0):
        self._x, self._y, self._z = float(x), float(y), float(z)

    def X(self):
        return self._x

    def Y(self):
        return self._y

    def Z(self):
        return self._z


class _FakeDir:
    def __init__(self, x, y, z):
        self._x, self._y, self._z = float(x), float(y), float(z)

    def X(self):
        return self._x

    def Y(self):
        return self._y

    def Z(self):
        return self._z


class _FakeAxis:
    def __init__(self, direction):
        self._direction = direction

    def Direction(self):
        return self._direction


class _FakeEllipse:
    """Indirect-axis quarter ellipse: z=-1, Y=(0,-1), a=10, b=5."""

    def Location(self):
        return _FakePnt(0.0, 0.0)

    def MajorRadius(self):
        return 10.0

    def MinorRadius(self):
        return 5.0

    def XAxis(self):
        return _FakeAxis(_FakeDir(1.0, 0.0, 0.0))

    def YAxis(self):
        return _FakeAxis(_FakeDir(0.0, -1.0, 0.0))

    def Position(self):
        return _FakeAxis(_FakeDir(0.0, 0.0, -1.0))


class _FakeEllipseAdaptor:
    def Ellipse(self):
        return _FakeEllipse()


class _FakeBSpline:
    """Parent cubic through (0,0)…(30,15). Segment moves poles to the trim."""

    def __init__(self, *, trimmed=False, periodic=False):
        self._trimmed = trimmed
        self._periodic = periodic
        self._circle = periodic
        if trimmed:
            self._poles = [(12.28, 4.27), (16.0, 8.0), (20.0, 5.0)]
            self._knots = [0.3, 0.3, 0.3, 0.6, 0.6, 0.6]
            self._degree = 2
            self._u0, self._u1 = 0.3, 0.6
        elif periodic:
            self._poles = [(20.0, 4.0), (12.0, 12.0), (4.0, 4.0)]
            self._knots = [0.0, 1.0]
            self._degree = 2
            self._u0, self._u1 = 0.0, 1.0
        else:
            self._poles = [(0.0, 0.0), (10.0, 20.0), (20.0, 5.0), (30.0, 15.0)]
            self._knots = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
            self._degree = 2
            self._u0, self._u1 = 0.0, 1.0

    def Copy(self):
        clone = _FakeBSpline(trimmed=self._trimmed, periodic=self._periodic)
        clone._poles = list(self._poles)
        clone._knots = list(self._knots)
        clone._degree = self._degree
        clone._u0, clone._u1 = self._u0, self._u1
        clone._circle = self._circle
        return clone

    def IsPeriodic(self):
        return self._periodic

    def SetNotPeriodic(self):
        self._periodic = False
        n = len(self._poles) + self._degree + 1
        if len(self._knots) == n:
            return
        lo, hi = self._u0, self._u1
        self._knots = [lo] * (self._degree + 1) + [hi] * (self._degree + 1)
        while len(self._knots) < n:
            self._knots.insert(self._degree + 1, lo)

    def Segment(self, u0, u1):
        self._u0, self._u1 = float(u0), float(u1)
        if self._periodic and abs(self._u1 - self._u0 - 1.0) < 1e-9:
            return
        self._trimmed = True
        start = self.Value(self._u0)
        self._poles = [(start.X(), start.Y()), (16.0, 8.0), (20.0, 5.0)]
        self._knots = [self._u0] * (self._degree + 1) + [self._u1] * (
            self._degree + 1)

    def FirstParameter(self):
        return self._u0

    def LastParameter(self):
        return self._u1

    def Value(self, u):
        if self._circle and not self._trimmed:
            t = float(u) % 1.0
            return _FakePnt(12.0 + 8.0 * math.cos(t * 2 * math.pi),
                            4.0 + 8.0 * math.sin(t * 2 * math.pi))
        if self._trimmed or (0.29 < float(u) < 0.61):
            t = (float(u) - 0.3) / 0.3
            x = 12.28 + t * (20.0 - 12.28)
            y = 4.27 + t * (5.0 - 4.27)
            return _FakePnt(x, y)
        t = float(u)
        return _FakePnt(30.0 * t, 15.0 * t)

    def NbPoles(self):
        return len(self._poles)

    def Pole(self, index):
        x, y = self._poles[index - 1]
        return _FakePnt(x, y)

    def NbKnots(self):
        unique = []
        last = None
        for value in self._knots:
            if value != last:
                unique.append(value)
                last = value
        return len(unique) or 1

    def Knot(self, index):
        unique = []
        last = None
        for value in self._knots:
            if value != last:
                unique.append(value)
                last = value
        return unique[index - 1]

    def Multiplicity(self, index):
        unique = []
        last = None
        counts = []
        for value in self._knots:
            if value != last:
                unique.append(value)
                counts.append(1)
                last = value
            else:
                counts[-1] += 1
        return counts[index - 1]

    def Degree(self):
        return self._degree

    def IsRational(self):
        return False


class _FakeSplineAdaptor:
    def __init__(self, bspline):
        self._bspline = bspline

    def BSpline(self):
        return self._bspline


class TestIdentityFakesWithoutOcc:
    """The D1/D2 contracts, so a revert of the identity functions fails here."""

    def test_d2_indirect_quarter_ellipse_matches_samples(self):
        from kenforma.drawing.view._hidden_line import (
            _CURVE_IDENTITY_TOLERANCE_MM,
            _ellipse_dxf_point,
            _ellipse_identity,
        )

        u0, u1 = 0.0, math.pi / 2.0
        pts = [
            (10.0 * math.cos(u0 + t * (u1 - u0)),
             -5.0 * math.sin(u0 + t * (u1 - u0)))
            for t in (i / 16 for i in range(17))
        ]
        curve = _ellipse_identity(_FakeEllipseAdaptor(), pts, u0, u1)
        assert curve is not None
        p0 = _ellipse_dxf_point(
            curve.center, curve.major_axis, curve.ratio, curve.start_param)
        p1 = _ellipse_dxf_point(
            curve.center, curve.major_axis, curve.ratio, curve.end_param)
        assert p0 == pytest.approx(pts[0], abs=_CURVE_IDENTITY_TOLERANCE_MM)
        assert p1 == pytest.approx(pts[-1], abs=_CURVE_IDENTITY_TOLERANCE_MM)
        assert pts[len(pts) // 2][1] < 0.0

    def test_d1_trimmed_spline_is_not_the_parent(self):
        from kenforma.drawing.view._hidden_line import _spline_identity

        parent = _FakeBSpline()
        u0, u1 = 0.3, 0.6
        pts = []
        for i in range(17):
            t = i / 16
            u = u0 + t * (u1 - u0)
            p = parent.Value(u)
            pts.append((p.X(), p.Y()))
        curve = _spline_identity(_FakeSplineAdaptor(parent), pts, u0, u1)
        assert curve is not None
        first = curve.control_points[0]
        assert first == pytest.approx((12.28, 4.27), abs=1e-3)
        assert math.hypot(first[0], first[1]) > 1.0
        assert len(curve.knots) == len(curve.control_points) + curve.degree + 1
        assert curve.knots[0] == pytest.approx(u0, abs=1e-6)
        assert curve.knots[-1] == pytest.approx(u1, abs=1e-6)

    def test_d1_periodic_spline_knot_count_is_poles_plus_degree_plus_one(self):
        from kenforma.drawing.view._hidden_line import _spline_identity

        periodic = _FakeBSpline(periodic=True)
        pts = []
        for i in range(17):
            p = periodic.Value(i / 16)
            pts.append((p.X(), p.Y()))
        curve = _spline_identity(_FakeSplineAdaptor(periodic), pts, 0.0, 1.0)
        assert curve is not None
        assert curve.periodic is False
        assert len(curve.knots) == len(curve.control_points) + curve.degree + 1
