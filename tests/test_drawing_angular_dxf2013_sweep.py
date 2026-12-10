"""
tests/test_drawing_angular_dxf2013_sweep.py
==========================================
#4210 (DXF R2013 part): ``add_angular_dim_3p`` always draws CCW from
p1 to p2 and ignores ``pos``. After #4211 the other backends draw the
sector that contains ``pos``; R2013 must swap p1/p2 when that sweep is
clockwise so the entity arc matches.

These pins read the ezdxf DIMENSION back (defpoints, the entity's own
measurement, and its text override). They fail on main by assertion
for the clockwise #4210 repro dims.

Also pins UXC F1 (30° text bbox clears the arc and arrowheads) and
Andrew's 2026-11-19 ruling (unset angular dims letter just the angle).
"""

from __future__ import annotations

import math
import shutil
from pathlib import Path

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.annotation import AngularDimension
from kenforma.drawing.annotation.tolerance import BilateralTol, LimitTol
from kenforma.drawing.backend import get_backend
from kenforma.drawing.backend._styles import (
    DIM_ARROWHEAD_HALF_WIDTH,
    DIM_ARROWHEAD_LENGTH,
    LINE_WIDTH_DIMENSION,
    lettering_em_size,
)
from kenforma.drawing.backend.svg import SVGBackend


pytest.importorskip('ezdxf', reason='ezdxf required for the R2013 backend')


VERTEX = (180.0, 140.0)
REPO = Path(__file__).resolve().parents[1]
_BUNDLED_DEJAVU = REPO / 'kenforma' / 'sketch' / 'fonts' / 'DejaVuSans.ttf'


class _P:
    """A view point resolving to a fixed sheet position."""

    def __init__(self, xy):
        self.xy = xy


@pytest.fixture
def resolved(monkeypatch):
    import kenforma.drawing.annotation.dimension as dim_mod
    monkeypatch.setattr(dim_mod, '_view_point_to_sheet', lambda p: p.xy)


def _polar(deg, radius, origin=VERTEX):
    a = math.radians(deg)
    return (origin[0] + radius * math.cos(a),
            origin[1] + radius * math.sin(a))


def _dim(from_deg, to_deg, radius, *, pos_deg=None, precision=0,
         origin=VERTEX, **kw):
    if pos_deg is None:
        pos_deg = from_deg + (to_deg - from_deg) / 2.0
    return AngularDimension(
        vertex=_P(origin),
        from_=_P(_polar(from_deg, 50.0, origin)),
        to_=_P(_polar(to_deg, 50.0, origin)),
        pos=_polar(pos_deg, radius, origin),
        precision=precision,
        **kw,
    )


def _drawing(*dims):
    d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(
        title='ANGULAR', drawing_number='4210'))
    for dim in dims:
        d.annotate(dim)
    return d


def _r2013_entity(dim, tmp_path, name='ang.dxf'):
    path = get_backend('dxf2013').render(
        _drawing(dim), tmp_path / name, strict=True)
    import ezdxf
    doc = ezdxf.readfile(str(path))
    entities = [e for e in doc.modelspace() if e.dxftype() == 'DIMENSION']
    assert len(entities) == 1, entities
    return entities[0]


def _xy(point):
    return (float(point.x), float(point.y))


# #4210 repro dims: clockwise −75/−15, CCW/CW 135, 270 reflex.
# pos_deg is the sector bisector that #4211's helper must pick.
_SWEEPS = {
    'cw_75': dict(from_deg=0.0, to_deg=-75.0, radius=22.0,
                  pos_deg=-37.5, expect=75.0),
    'cw_15': dict(from_deg=0.0, to_deg=-15.0, radius=32.0,
                  pos_deg=-7.5, expect=15.0),
    'ccw_135': dict(from_deg=225.0, to_deg=360.0, radius=30.0,
                    pos_deg=292.5, expect=135.0),
    'cw_135': dict(from_deg=0.0, to_deg=225.0, radius=30.0,
                   pos_deg=-67.5, expect=135.0),
    'reflex_270': dict(from_deg=0.0, to_deg=270.0, radius=55.0,
                       pos_deg=135.0, expect=270.0),
}


def _r2013_mid(geom):
    """R2013 MTEXT is middle-centred: baseline ``text_pos`` lifted by
    half the Sheet B letter height (#4213 FU-C)."""
    from kenforma.drawing.backend._styles import dim_text_height_for
    h = dim_text_height_for(Sheet.B())
    return (geom.text_pos[0], geom.text_pos[1] + 0.5 * h)


def _ordered_rays(from_xy, to_xy, sweep):
    """p1/p2 handed to ezdxf after the clockwise swap."""
    if sweep < 0:
        return to_xy, from_xy
    return from_xy, to_xy


# ── R2013 entity sweep ───────────────────────────────────────────────────────

class TestR2013Sweep:
    """Read the DIMENSION entity, not just our value string."""

    @pytest.mark.parametrize('case', list(_SWEEPS))
    def test_measurement_and_defpoints_match_the_pos_sector(
            self, case, resolved, tmp_path):
        spec = _SWEEPS[case]
        dim = _dim(spec['from_deg'], spec['to_deg'], spec['radius'],
                   pos_deg=spec['pos_deg'], precision=0)
        geom, value_text = dim._compute(None, _drawing(dim))
        assert geom is not None
        assert abs(math.degrees(abs(geom.sweep)) - spec['expect']) < 0.05

        entity = _r2013_entity(dim, tmp_path, f'{case}.dxf')
        measured = float(entity.get_measurement())
        assert measured == pytest.approx(spec['expect'], abs=0.05), (
            f'{case}: entity measured {measured}, want {spec["expect"]}')

        encoded = value_text.replace('\u00b0', '%%d')
        text = entity.dxf.text if entity.dxf.hasattr('text') else ''
        assert text == encoded, (text, encoded)
        assert str(int(spec['expect'])) in text

        p1_want, p2_want = _ordered_rays(
            _polar(spec['from_deg'], 50.0),
            _polar(spec['to_deg'], 50.0),
            geom.sweep)
        assert _xy(entity.dxf.defpoint2) == pytest.approx(p1_want, abs=0.05)
        assert _xy(entity.dxf.defpoint3) == pytest.approx(p2_want, abs=0.05)
        assert _xy(entity.dxf.defpoint4) == pytest.approx(VERTEX, abs=0.05)
        assert _xy(entity.dxf.defpoint) == pytest.approx(
            _polar(spec['pos_deg'], spec['radius']), abs=0.05)
        if entity.dxf.hasattr('text_midpoint'):
            assert _xy(entity.dxf.text_midpoint) == pytest.approx(
                _r2013_mid(geom), abs=0.05)


class TestYFlippedSheet:
    """Andrew's #4210 clock-angle repro, the Y-flipped-sheet case."""

    def test_clock_dims_measure_75_15_45_not_the_complements(
            self, resolved, tmp_path):
        dims = [
            _dim(0.0, -75.0, 22.0, pos_deg=-37.5, precision=0),
            _dim(0.0, -15.0, 32.0, pos_deg=-7.5, precision=0),
            _dim(0.0, 45.0, 42.0, pos_deg=22.5, precision=0),
        ]
        path = get_backend('dxf2013').render(
            _drawing(*dims), tmp_path / 'clock.dxf', strict=True)
        import ezdxf
        doc = ezdxf.readfile(str(path))
        entities = [e for e in doc.modelspace() if e.dxftype() == 'DIMENSION']
        assert len(entities) == 3
        measured = sorted(float(e.get_measurement()) for e in entities)
        assert measured == pytest.approx([15.0, 45.0, 75.0], abs=0.05)
        for entity, expect in zip(
                sorted(entities, key=lambda e: float(e.get_measurement())),
                (15, 45, 75)):
            text = entity.dxf.text if entity.dxf.hasattr('text') else ''
            assert str(expect) in text
            assert '+0 / -0' not in text

    def test_y_negated_geometry_still_measures_the_minor_sector(
            self, resolved, tmp_path):
        src = _dim(0.0, -75.0, 22.0, pos_deg=-37.5, precision=0)
        flipped = AngularDimension(
            vertex=_P((src.vertex.xy[0], -src.vertex.xy[1])),
            from_=_P((src.from_.xy[0], -src.from_.xy[1])),
            to_=_P((src.to_.xy[0], -src.to_.xy[1])),
            pos=(src.pos[0], -src.pos[1]),
            precision=0,
        )
        entity = _r2013_entity(flipped, tmp_path, 'yflip.dxf')
        assert float(entity.get_measurement()) == pytest.approx(75.0, abs=0.05)
        text = entity.dxf.text if entity.dxf.hasattr('text') else ''
        assert '75' in text


class TestPosOnARay:
    """FU5: pos exactly on a ray picks the CCW sector (#4211 epsilon)."""

    def test_pos_on_from_ray_is_the_ccw_sector(self, resolved, tmp_path):
        dim = AngularDimension(
            vertex=_P(VERTEX),
            from_=_P(_polar(0.0, 50.0)),
            to_=_P(_polar(90.0, 50.0)),
            pos=_polar(0.0, 30.0),
            precision=0,
        )
        geom, text = dim._compute(None, _drawing(dim))
        assert math.degrees(geom.sweep) == pytest.approx(90.0, abs=0.05)
        assert text.startswith('90')
        entity = _r2013_entity(dim, tmp_path, 'on_from.dxf')
        assert float(entity.get_measurement()) == pytest.approx(90.0, abs=0.05)
        assert '90' in entity.dxf.text

    def test_pos_on_to_ray_is_the_ccw_sector(self, resolved, tmp_path):
        dim = AngularDimension(
            vertex=_P(VERTEX),
            from_=_P(_polar(0.0, 50.0)),
            to_=_P(_polar(90.0, 50.0)),
            pos=_polar(90.0, 30.0),
            precision=0,
        )
        geom, text = dim._compute(None, _drawing(dim))
        assert math.degrees(geom.sweep) == pytest.approx(90.0, abs=0.05)
        entity = _r2013_entity(dim, tmp_path, 'on_to.dxf')
        assert float(entity.get_measurement()) == pytest.approx(90.0, abs=0.05)

    def test_helper_on_a_ray_selects_ccw(self):
        from kenforma.drawing.annotation.angular import (
            _signed_sweep_containing_pos,
        )
        sweep = _signed_sweep_containing_pos(0.0, math.pi / 2.0, 0.0)
        assert math.degrees(sweep) == pytest.approx(90.0)
        sweep = _signed_sweep_containing_pos(0.0, math.pi / 2.0, math.pi / 2.0)
        assert math.degrees(sweep) == pytest.approx(90.0)


# ── UXC F1: 30° text clears the arc and the arrowheads ───────────────────────

def _dejavu_in_tmp(tmp_path):
    """Copy bundled DejaVu into tmp_path and write an inline fontconfig.

    Never a /workspace path — the brief forbids those in font tests.
    """
    assert _BUNDLED_DEJAVU.is_file(), _BUNDLED_DEJAVU
    dest_dir = tmp_path / 'fonts'
    dest_dir.mkdir()
    dest = dest_dir / 'DejaVuSans.ttf'
    shutil.copy(_BUNDLED_DEJAVU, dest)
    conf = tmp_path / 'fonts.conf'
    conf.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n'
        '<fontconfig>\n'
        f'<dir>{dest_dir}</dir>\n'
        f'<cachedir>{tmp_path / "fc-cache"}</cachedir>\n'
        '</fontconfig>\n',
        encoding='utf-8',
    )
    return dest, conf


def _text_aabb_mm(text, em, ttf_path):
    """Axis-aligned sheet-mm box of horizontal SVG text at the baseline.

    SVG ``text-anchor="middle"`` with the nested ``scale(1,-1)`` puts
    the baseline at ``text_pos`` and the glyphs toward +Y (ascent) and
    −Y (descent) in sheet millimetres.
    """
    from fontTools.ttLib import TTFont

    font = TTFont(str(ttf_path))
    cmap = font.getBestCmap()
    metrics = font['hmtx'].metrics
    upem = float(font['head'].unitsPerEm)
    os2 = font['OS/2']
    width = 0.0
    for ch in text:
        glyph = cmap.get(ord(ch))
        if glyph is None:
            width += em
            continue
        width += metrics[glyph][0] / upem * em
    ascent = os2.usWinAscent / upem * em
    descent = os2.usWinDescent / upem * em
    return width, ascent, descent


def _min_dist_point_to_aabb(origin, xmin, ymin, xmax, ymax):
    ox, oy = origin
    cx = min(max(ox, xmin), xmax)
    cy = min(max(oy, ymin), ymax)
    return math.hypot(cx - ox, cy - oy)


def _point_in_triangle(p, a, b, c, eps=1e-9):
    def _cross(u, v):
        return u[0] * v[1] - u[1] * v[0]

    ap = (p[0] - a[0], p[1] - a[1])
    bp = (p[0] - b[0], p[1] - b[1])
    cp = (p[0] - c[0], p[1] - c[1])
    ab = (b[0] - a[0], b[1] - a[1])
    bc = (c[0] - b[0], c[1] - b[1])
    ca = (a[0] - c[0], a[1] - c[1])
    s1 = _cross(ab, ap)
    s2 = _cross(bc, bp)
    s3 = _cross(ca, cp)
    return (s1 >= -eps and s2 >= -eps and s3 >= -eps) or (
        s1 <= eps and s2 <= eps and s3 <= eps)


def _aabb_intersects_triangle(xmin, ymin, xmax, ymax, tri):
    corners = ((xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax))
    if any(_point_in_triangle(c, *tri) for c in corners):
        return True
    if any(xmin <= p[0] <= xmax and ymin <= p[1] <= ymax for p in tri):
        return True
    return False


def _arrow_triangle(tip, u_inward, u_perp):
    tx, ty = tip
    ux, uy = u_inward
    nx, ny = u_perp
    bcx = tx + DIM_ARROWHEAD_LENGTH * ux
    bcy = ty + DIM_ARROWHEAD_LENGTH * uy
    return (
        (tx, ty),
        (bcx + DIM_ARROWHEAD_HALF_WIDTH * nx,
         bcy + DIM_ARROWHEAD_HALF_WIDTH * ny),
        (bcx - DIM_ARROWHEAD_HALF_WIDTH * nx,
         bcy - DIM_ARROWHEAD_HALF_WIDTH * ny),
    )


def _ink_box(value_text, text_pos, ttf):
    em = lettering_em_size(3.5)
    width, ascent, descent = _text_aabb_mm(value_text, em, ttf)
    tx, ty = text_pos
    return (tx - width / 2.0, ty - descent,
            tx + width / 2.0, ty + ascent)


def _assert_ink_clears_arc_and_arrows(geom, value_text, ttf):
    xmin, ymin, xmax, ymax = _ink_box(value_text, geom.text_pos, ttf)
    dist = _min_dist_point_to_aabb(geom.vertex, xmin, ymin, xmax, ymax)
    clearance = dist - geom.arc_radius - LINE_WIDTH_DIMENSION / 2.0
    assert clearance >= 0.0, (
        f'ink clearance {clearance:.3f} mm; dist={dist} r={geom.arc_radius}')
    for tip, inward, perp in (
            (geom.arc_a, geom.ta_inward, geom.ta_perp),
            (geom.arc_b, geom.tb_inward, geom.tb_perp)):
        tri = _arrow_triangle(tip, inward, perp)
        assert not _aabb_intersects_triangle(
            xmin, ymin, xmax, ymax, tri), (
            f'text bbox intersects an arrowhead at {tip}')
    return clearance


_INK_CASES = {
    'prec0_30': dict(from_deg=0.0, to_deg=30.0, radius=28.0,
                     pos_deg=15.0, precision=0),
    'prec1_30': dict(from_deg=0.0, to_deg=30.0, radius=28.0,
                     pos_deg=15.0, precision=1),
    'bilateral_30': dict(from_deg=0.0, to_deg=30.0, radius=28.0,
                         pos_deg=15.0, precision=1,
                         tolerance=BilateralTol(0.5)),
    'limit_90': dict(from_deg=0.0, to_deg=90.0, radius=40.0,
                     pos_deg=45.0, precision=1,
                     tolerance=LimitTol(plus=0.2, minus=0.1)),
    'reflex_270': dict(from_deg=0.0, to_deg=270.0, radius=55.0,
                       pos_deg=135.0, precision=0),
    'lower_diag': dict(from_deg=180.0, to_deg=270.0, radius=40.0,
                       pos_deg=225.0, precision=1),
}


class TestValueTextInkClearsArcAndArrows:
    """UXC F1: full-AABB placement, not a one-em mid-anchor offset."""

    @pytest.mark.parametrize('case', list(_INK_CASES))
    def test_svg_ink_clearance(self, case, resolved, tmp_path):
        ttf, _conf = _dejavu_in_tmp(tmp_path)
        spec = dict(_INK_CASES[case])
        precision = spec.pop('precision')
        tolerance = spec.pop('tolerance', None)
        dim = _dim(**spec, precision=precision, tolerance=tolerance)
        drawing = _drawing(dim)
        svg = get_backend('svg').render(
            drawing, tmp_path / f'{case}.svg', strict=True,
        ).read_text(encoding='utf-8')
        geom, value_text = dim._compute(get_backend('svg'), drawing)
        assert value_text in svg or value_text.replace('°', '&#176;') in svg
        _assert_ink_clears_arc_and_arrows(geom, value_text, ttf)

    @pytest.mark.parametrize('case', list(_INK_CASES))
    def test_pdf_ink_clearance(self, case, resolved, tmp_path):
        ttf, _conf = _dejavu_in_tmp(tmp_path)
        spec = dict(_INK_CASES[case])
        precision = spec.pop('precision')
        tolerance = spec.pop('tolerance', None)
        dim = _dim(**spec, precision=precision, tolerance=tolerance)
        drawing = _drawing(dim)
        geom, value_text = dim._compute(get_backend('pdf'), drawing)
        asked = []
        import kenforma.drawing.annotation._pdf_helpers as helpers
        original = helpers.pdf_draw_text

        def _spy(c, x, y, text, *a, **k):
            asked.append((float(x), float(y), str(text)))
            return original(c, x, y, text, *a, **k)

        helpers.pdf_draw_text = _spy
        try:
            get_backend('pdf').render(
                drawing, tmp_path / f'{case}.pdf', strict=True)
        finally:
            helpers.pdf_draw_text = original
        hits = [p for p in asked if value_text in p[2] or (
            '\u00b0' in p[2] and value_text.split('\u00b0')[0] in p[2])]
        assert hits, (value_text, asked)
        px, py, _ = hits[0]
        assert (px, py) == pytest.approx(geom.text_pos, abs=0.05)
        _assert_ink_clears_arc_and_arrows(geom, value_text, ttf)

    @pytest.mark.parametrize('case', list(_INK_CASES))
    def test_dxf_text_sits_at_the_same_point(self, case, resolved, tmp_path):
        spec = dict(_INK_CASES[case])
        precision = spec.pop('precision')
        tolerance = spec.pop('tolerance', None)
        dim = _dim(**spec, precision=precision, tolerance=tolerance)
        drawing = _drawing(dim)
        geom, value_text = dim._compute(None, drawing)

        import ezdxf
        r12 = ezdxf.readfile(str(get_backend('dxf').render(
            drawing, tmp_path / f'{case}.dxf', strict=True)))
        texts = [e for e in r12.modelspace() if e.dxftype() == 'TEXT']
        encoded = value_text.replace('\u00b0', '%%d').replace('\u00b1', '%%p')
        hits = [e for e in texts if encoded in e.dxf.text
                or value_text.split('\u00b0')[0] in e.dxf.text]
        assert hits, (encoded, [e.dxf.text for e in texts])
        insert = hits[0].dxf.insert
        assert (float(insert.x), float(insert.y)) == pytest.approx(
            geom.text_pos, abs=0.05)

        entity = _r2013_entity(dim, tmp_path, f'{case}.r2013.dxf')
        assert float(entity.get_measurement()) == pytest.approx(
            math.degrees(abs(geom.sweep)), abs=0.05)
        if entity.dxf.hasattr('text_midpoint'):
            assert _xy(entity.dxf.text_midpoint) == pytest.approx(
                _r2013_mid(geom), abs=0.05)


# ── Andrew 2026-11-19: unset angular has no +0/−0 ────────────────────────────

def _pdf_drawn_texts(drawing, tmp_path, name):
    """Strings passed to ``pdf_draw_text`` while rendering ``drawing``."""
    import kenforma.drawing.annotation._pdf_helpers as helpers

    asked = []
    original = helpers.pdf_draw_text

    def _spy(c, x, y, text, *a, **k):
        asked.append(str(text))
        return original(c, x, y, text, *a, **k)

    helpers.pdf_draw_text = _spy
    try:
        get_backend('pdf').render(
            drawing, tmp_path / name, strict=True)
    finally:
        helpers.pdf_draw_text = original
    return asked


class TestUnsetAngularHasNoDefaultTolerance:
    def _dim(self, **kw):
        return _dim(0.0, 30.0, 40.0, pos_deg=15.0, **kw)

    def test_svg_pdf_latex_r12_r2013(self, resolved, tmp_path):
        unset = self._dim(precision=0)
        explicit = self._dim(precision=1, tolerance=BilateralTol(0.5))
        drawing_u = _drawing(unset)
        drawing_e = _drawing(explicit)

        svg_u = get_backend('svg').render(
            drawing_u, tmp_path / 'u.svg', strict=True,
        ).read_text(encoding='utf-8')
        svg_e = get_backend('svg').render(
            drawing_e, tmp_path / 'e.svg', strict=True,
        ).read_text(encoding='utf-8')
        assert '30°' in svg_u
        assert '+0 / -0' not in svg_u
        assert '±0.5' in svg_e or '&#177;0.5' in svg_e

        pdf_u = _pdf_drawn_texts(drawing_u, tmp_path, 'u.pdf')
        pdf_e = _pdf_drawn_texts(drawing_e, tmp_path, 'e.pdf')
        assert any('30' in t and '\u00b0' in t for t in pdf_u)
        assert all('+0 / -0' not in t for t in pdf_u)
        assert any('0.5' in t for t in pdf_e)

        tex_u = get_backend('latex').render(
            drawing_u, tmp_path / 'u.tex', strict=True,
        ).read_text(encoding='utf-8')
        tex_e = get_backend('latex').render(
            drawing_e, tmp_path / 'e.tex', strict=True,
        ).read_text(encoding='utf-8')
        assert '30' in tex_u
        assert '+0 / -0' not in tex_u
        assert '0.5' in tex_e

        import ezdxf
        r12_u = ezdxf.readfile(str(get_backend('dxf').render(
            drawing_u, tmp_path / 'u.dxf', strict=True)))
        r12_e = ezdxf.readfile(str(get_backend('dxf').render(
            drawing_e, tmp_path / 'e.dxf', strict=True)))
        texts_u = [e.dxf.text for e in r12_u.modelspace()
                   if e.dxftype() == 'TEXT']
        texts_e = [e.dxf.text for e in r12_e.modelspace()
                   if e.dxftype() == 'TEXT']
        assert any('30' in t and '%%d' in t for t in texts_u)
        assert all('+0 / -0' not in t for t in texts_u)
        assert any('0.5' in t for t in texts_e)

        ent_u = _r2013_entity(unset, tmp_path, 'u2013.dxf')
        ent_e = _r2013_entity(explicit, tmp_path, 'e2013.dxf')
        assert '30' in ent_u.dxf.text
        assert '+0 / -0' not in ent_u.dxf.text
        assert '0.5' in ent_e.dxf.text
        assert float(ent_u.get_measurement()) == pytest.approx(30.0, abs=0.05)


class TestOrientationFromTransform:
    def test_reads_the_emitted_scale_not_a_hardcoded_minus_one(self):
        from kenforma.drawing.annotation.angular import (
            _sheet_output_orientation,
        )
        backend = SVGBackend()
        backend._lines = [
            '  <g transform="translate(0,279.400) scale(1,-1)">']
        assert _sheet_output_orientation(backend) == -1.0
        backend._lines = [
            '  <g transform="translate(0,279.400) scale(1,1)">']
        assert _sheet_output_orientation(backend) == 1.0
        backend._lines = []
        assert _sheet_output_orientation(backend) == -1.0

    def test_a_title_with_scale_does_not_fool_the_probe(self):
        from kenforma.drawing.annotation.angular import (
            _sheet_output_orientation,
        )
        backend = SVGBackend()
        backend._lines = [
            '  <title>PLATE scale(1,1)</title>',
            '  <desc>fixture scale(2,2)</desc>',
            '  <g transform="translate(0,279.400) scale(1,-1)">',
        ]
        assert _sheet_output_orientation(backend) == -1.0
        backend._lines = [
            '  <title>PLATE scale(1,1)</title>',
        ]
        assert _sheet_output_orientation(backend) == -1.0


class TestDeclaredAngularBandIsLettered:
    """#4213 B1: part-declared ANGULAR ± is lettered; the gate agrees."""

    def _plate(self, *, plus_minus=None):
        from kenforma.color import ColorRegistry
        from kenforma.geometry.dimension import DimensionKind
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(40.0 * mm, 0.0 * mm)
            C = sk.point(40.0 * mm, 40.0 * mm)
            D = sk.point(0.0 * mm, 40.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1), sk.horizontal(L3),
                sk.vertical(L2), sk.vertical(L4),
                sk.length(L1) == 40.0 * mm,
                sk.length(L2) == 40.0 * mm,
            )
            return sk

        part.extrude(base, depth=5.0 * mm, name='Boss1')
        kwargs = {}
        if plus_minus is not None:
            kwargs['plus_minus'] = plus_minus
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.bottom', **kwargs)
        return part

    def _stub(self, monkeypatch, part):
        from kenforma.drawing.document import PartRef
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _Face:
            def __init__(self, ident):
                self.identifier = ident

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=part, projection='front',
                         pos=(100, 100), scale=1.0)
        vertex = ViewPoint(view=view, geom_ref=_Face('Boss1.top'),
                           at='centroid')
        from_pt = ViewPoint(view=view, geom_ref=_Face('Boss1.top'),
                            at='centroid')
        to_pt = ViewPoint(view=view, geom_ref=_Face('Boss1.bottom'),
                          at='centroid')
        mapping = {
            id(vertex): (100.0, 100.0),
            id(from_pt): (100.0, 140.0),
            id(to_pt): (140.0, 100.0),
        }

        def _sheet(vp):
            return mapping[id(vp)]

        import kenforma.drawing.annotation.dimension as dimension_mod
        monkeypatch.setattr(dimension_mod, '_view_point_to_sheet', _sheet)
        dim = AngularDimension(
            vertex=vertex, from_=from_pt, to_=to_pt, pos=(130, 130),
        )
        drawing = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='DECLARED', drawing_number='4213'),
        )
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        drawing.annotate(dim)
        return drawing, dim

    def test_declared_band_is_lettered_and_the_gate_agrees(
            self, monkeypatch, tmp_path):
        drawing, dim = self._stub(monkeypatch, self._plate(plus_minus=0.5))
        assert dim.lettered_tolerance(drawing) is not None
        assert drawing.tightest_tolerance_band() == pytest.approx(0.5)

        svg = get_backend('svg').render(
            drawing, tmp_path / 'decl.svg', strict=True,
        ).read_text(encoding='utf-8')
        assert '90.0°' in svg
        assert '±0.5' in svg or '&#177;0.5' in svg

        pdf_texts = _pdf_drawn_texts(drawing, tmp_path, 'decl.pdf')
        assert any('0.5' in t for t in pdf_texts)

        tex = get_backend('latex').render(
            drawing, tmp_path / 'decl.tex', strict=True,
        ).read_text(encoding='utf-8')
        assert '0.5' in tex

        import ezdxf
        r12 = ezdxf.readfile(str(get_backend('dxf').render(
            drawing, tmp_path / 'decl.dxf', strict=True)))
        texts = [e.dxf.text for e in r12.modelspace()
                 if e.dxftype() == 'TEXT']
        assert any('0.5' in t for t in texts)

        path = get_backend('dxf2013').render(
            drawing, tmp_path / 'decl.r2013.dxf', strict=True)
        doc = ezdxf.readfile(str(path))
        entities = [e for e in doc.modelspace() if e.dxftype() == 'DIMENSION']
        assert entities
        assert any('0.5' in (
            e.dxf.text if e.dxf.hasattr('text') else '') for e in entities)

    def test_unset_without_a_declared_band_is_not_counted(
            self, resolved, tmp_path):
        dim = _dim(0.0, 90.0, 40.0, pos_deg=45.0, precision=1)
        drawing = _drawing(dim)
        assert dim.lettered_tolerance(drawing) is None
        assert drawing.tightest_tolerance_band() == pytest.approx(
            drawing.default_tolerance.width() / 2.0)
        svg = get_backend('svg').render(
            drawing, tmp_path / 'unset.svg', strict=True,
        ).read_text(encoding='utf-8')
        assert '90.0°' in svg
        assert '±' not in svg
        assert '+0' not in svg
