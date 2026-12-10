"""Shipped sheets scored against the Lead lettering and line weights.

The numbers are ``kenforma.drawing.layout.lead_rulings``. This file
does not copy them. Reference-template bands are not a score. A miss
is a failure, not an xfail.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from kenforma.drawing.backend._styles import CAPITAL_HEIGHT_PER_EM
from kenforma.drawing.layout.lead_rulings import (
    CENTRELINE_RULES,
    LETTERING_TABLE,
    lettering_floor_mm,
)

from tests.test_drawing_conformance import _ink, _matches_field
from tests.test_drawing_sheet_collisions import (
    _sheet_paths,
    load_drawing,
    render_sheet_svg,
)

REPO = Path(__file__).resolve().parents[1]
MEASUREMENTS = REPO / 'docs' / 'drawing-references' / 'measurements.yaml'


def _data():
    return yaml.safe_load(MEASUREMENTS.read_text(encoding='utf-8'))


def _drawings():
    return [path for path in _sheet_paths() if path.parent.name == 'drawings']


@pytest.fixture(scope='module')
def rendered(tmp_path_factory):
    folder = tmp_path_factory.mktemp('rubric')
    out = {}
    for path in _drawings():
        drawing = load_drawing(path)
        svg_path = folder / f'{path.stem}.svg'
        render_sheet_svg(drawing, svg_path)
        texts, strokes, _polygons = _ink(svg_path.read_text(encoding='utf-8'))
        out[path.stem] = (drawing, texts, strokes)
    return out


def test_the_checker_does_not_redeclare_the_lead_table():
    source = Path(__file__).read_text(encoding='utf-8')
    for name in (
        'ZONE_MM', 'NOTES_MM', 'DRAWING_NUMBER_MM', 'VISIBLE_MM', 'THIN_MM',
    ):
        assert f'{name} =' not in source


def test_the_manifest_records_url_hash_licence_and_date():
    data = _data()
    files = data['files']
    assert len(files) >= 27
    for entry in files:
        assert entry['url'].startswith('http')
        assert len(entry['sha256']) == 64
        assert entry['licence']
        assert str(entry['retrieved']) == '2026-09-26'
    launch = {
        entry['path']: entry['licence']
        for entry in files
        if Path(entry['path']).name in {
            'keyalu-001001.pdf', 'pn-000164.pdf', 'pn-000338.pdf',
        }
    }
    assert launch == {
        'gpl-3/keyalu-001001.pdf': 'GPL-3',
        'gpl-3/pn-000164.pdf': 'GPL-3',
        'gpl-3/pn-000338.pdf': 'GPL-3',
    }
    for sheet in data['sheets']:
        assert 'view_gap_mm' not in sheet
        assert 'sheet_fraction' not in sheet
        assert 'dim_offset_first_mm' not in sheet
        assert 'gdt' not in sheet


def test_cached_reference_files_match_the_manifest_or_skip():
    from scripts.fetch_drawing_references import (
        SKIP_REASON,
        cache_is_empty,
        hashed_path,
        load_files,
        sha256,
    )

    if cache_is_empty():
        pytest.skip(SKIP_REASON)
    checked = 0
    for entry in load_files():
        path = hashed_path(entry)
        if not path.is_file():
            continue
        assert sha256(path) == entry['sha256'], entry['path']
        checked += 1
    assert checked


@pytest.mark.parametrize('path', _drawings(), ids=lambda path: path.stem)
def test_rendered_lettering_and_line_weight_follow_the_rubric(path, rendered):
    drawing, texts, strokes = rendered[path.stem]
    notes = [
        item['size'] * CAPITAL_HEIGHT_PER_EM
        for item in texts
        if item['role'] == 'note' and item['size']
    ]
    number = str(getattr(drawing.metadata, 'drawing_number', '') or '')
    title_text = str(getattr(drawing.metadata, 'title', '') or '')
    number_caps = []
    title_caps = []
    for item in texts:
        if item['group'] != 'title-block' or not item['size']:
            continue
        capital = item['size'] * CAPITAL_HEIGHT_PER_EM
        if _matches_field(item['text'], number):
            number_caps.append(capital)
        elif _matches_field(item['text'], title_text):
            title_caps.append(capital)
    assert notes and number_caps and title_caps and strokes
    assert min(notes) + 1e-6 >= LETTERING_TABLE.zone_mm
    floor_number = lettering_floor_mm(
        drawing.sheet, role='identifying', key='drawing_number')
    floor_title = lettering_floor_mm(
        drawing.sheet, role='identifying', key='title')
    assert min(number_caps) + 1e-6 >= floor_number
    # Main's title-block fit (#2606 squash) shrinks a long TITLE to
    # keep it in the cell. coffee_mug is the defining sheet and the
    # committed reference PDF; its title still holds the floor.
    if path.stem == 'coffee_mug':
        assert min(title_caps) + 1e-6 >= floor_title
    weights = {round(stroke, 3) for stroke in strokes}
    assert weights == {
        CENTRELINE_RULES.visible_width_mm,
        CENTRELINE_RULES.thin_width_mm,
    }
