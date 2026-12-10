# SPDX-License-Identifier: AGPL-3.0-only
"""Scene: parses P0 sheets with every data-role in the P0 contract and measures with DejaVu."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pytest.importorskip('shapely')
pytest.importorskip('fontTools')

from kenforma.pid.emit import p0
from kenforma.pid.layoutopt.scene import Scene
from kenforma.pid.layoutopt.scene import textmetrics

FX = Path(__file__).parent / 'pid_fixtures' / 'p0'
SHEETS = ('PID_sheet1.svg', 'PID_sheet2.svg', 'PID_sheetOV.svg', 'c17_dirty.svg', 'c24_cover.svg')


@pytest.mark.parametrize('name', SHEETS)
def test_fixture_roles_are_p0(name):
    root = ET.fromstring((FX / name).read_text(encoding='utf-8'))
    roles = {el.get('data-role') for el in root.iter() if el.get('data-role')}
    assert roles and roles <= set(p0.ROLES)


@pytest.mark.parametrize('name', SHEETS)
def test_scene_parses(name):
    sc = Scene((FX / name).read_text(encoding='utf-8'), sheet=name)
    assert (sc.page_w, sc.page_h) == (2448.0, 1584.0)
    assert sc.texts and sc.strokes
    for rec in sc.texts + sc.strokes + sc.shapes:
        assert rec['role'] == '' or rec['role'] in p0.ROLES


def test_scene_view_clip_and_flags():
    sc = Scene((FX / 'PID_sheet1.svg').read_text(encoding='utf-8'), sheet='1')
    assert set(sc.views) == {'1'}
    x0, y0, x1, y1 = sc.views['1'].bounds
    assert (x0, y0, x1, y1) == (100.0, 100.0, 1700.0, 1100.0)
    fl = sc.flags
    assert [f['letter'] for f in fl] == ['A']
    assert fl[0]['mate'] == '2' and fl[0]['end'] == 'a'
    tip = fl[0]['tip']
    assert abs(tip[0] - 1700.0) < 1e-6  # the tip sits on the view edge
    tb = [t for t in sc.texts if t['tb']]
    assert {t['text'] for t in tb} >= {'REV A'}


def test_scene_text_transform_and_owner():
    sc = Scene((FX / 'PID_sheet1.svg').read_text(encoding='utf-8'), sheet='1')
    v = [t for t in sc.texts if t['text'] == 'V-1101'][0]
    assert (v['px'], v['py']) == (380.0, 525.0)
    assert v['tag'] == 'V-1101' and v['role'] == 'tag'
    lab = [t for t in sc.texts if t['text'] == '2"-FW-1111'][0]
    assert lab['owner'] == '2"-FW-1111'
    assert sc.near('texts', v['shp'], 1.0)


def test_metrics_use_bundled_dejavu():
    assert textmetrics.FONT_DIR.is_dir()
    for bold in (False, True):
        p = textmetrics._font_path(bold)
        assert p.parent == textmetrics.FONT_DIR and p.name.startswith('DejaVuSans') and p.is_file()
    l, r = textmetrics.ink_box('AB', 100.0, 10.0)
    lb, rb = textmetrics.ink_box('AB', 100.0, 10.0, bold=True)
    assert 100.0 <= l < r and (rb - lb) > (r - l)
    lm, rm = textmetrics.ink_box('AB', 100.0, 10.0, anchor='middle')
    assert abs((lm + rm) / 2 - 100.0) < 1.0


def test_measure_override():
    svg = (FX / 'PID_sheet1.svg').read_text(encoding='utf-8')
    sc = Scene(svg, sheet='1', measure=lambda s, x, size, bold, anchor: (x, x + len(s) * size))
    v = [t for t in sc.texts if t['text'] == 'V-1101'][0]
    x0, _, x1, _ = v['shp'].bounds
    assert x1 - x0 == pytest.approx(60.0)
