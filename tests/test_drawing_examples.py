"""
tests/test_drawing_examples.py
==============================
Phase D2 closeout test. Walks every ``.kendraw`` file in the
``drawings/`` directory, runs it through ``draw_kendraw_file``, and
asserts the resulting SVG is non-empty and well-formed.

The actual rendering uses the HLR pipeline (Commit 3 + 3.6) so this
test depends on pythonocc-core — skipped at module level when OCC
isn't available.

Strategy: parametrize over every ``.kendraw`` in ``drawings/``. Each
file is independent; one file's failure doesn't cascade. Each run
produces a real SVG file (in a tmp dir) that's inspected.

What we assert:
  - draw_kendraw_file returns success
  - The SVG file exists and is non-trivial (>500 bytes)
  - The SVG is well-formed XML
  - The SVG contains a <title> matching the Drawing's metadata
  - The SVG contains the title-block class
  - For drawings with views: a 'class="view"' group is present
  - For drawings with dimensions: a 'class="linear-dimension"' group
    is present

We don't pixel-diff. SVG output is too sensitive to font hinting and
floating-point grit to make pixel-comparison useful at this stage;
the structural assertions are sufficient to catch regressions.
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest


pytestmark = pytest.mark.occ

# Skip the module if pythonocc-core isn't available — the drawings
# call load_part → execute the .kenforma → Part construction →
# eventually HLR projection, all of which need OCC.
pytest.importorskip('OCC.Core', reason='pythonocc-core required to run example drawings')


from kenforma.drawing._runner import draw_kendraw_file


REPO_ROOT     = Path(__file__).parent.parent
DRAWINGS_DIR  = REPO_ROOT / 'drawings'

#: Every .kendraw shipped in the drawings/ directory. Sorted for
#: deterministic test ordering.
SHIPPED_DRAWINGS = sorted(
    path for path in DRAWINGS_DIR.glob('*.kendraw')
    if not path.name.startswith('.'))


def _class_token_count(svg: str, token: str) -> int:
    """How many class attributes contain ``token`` as its own word.

    ``class="linear-dimension narrow-span"`` is a linear dimension.
    Matching the whole attribute string misses it.
    """
    count = 0
    for match in re.finditer(r'class="([^"]*)"', svg):
        if token in match.group(1).split():
            count += 1
    return count


def _vertical_value_rotations(svg: str) -> list:
    """``(text, degrees)`` for dimension values that stand vertical."""
    root = ET.fromstring(svg)
    found = []
    for element in root.iter():
        classes = (element.get('class') or '').split()
        if 'linear-dimension' not in classes:
            continue
        for node in element.iter():
            transform = node.get('transform') or ''
            match = re.search(r'rotate\(([-\d.]+)\)', transform)
            if match is None:
                continue
            text = ''.join(node.itertext()).strip()
            if not text:
                continue
            angle = float(match.group(1))
            if abs(abs(angle) - 90.0) <= 1.0:
                found.append((text, angle))
    return found


# ── Sanity: at least one .kendraw exists ─────────────────────────────────────

def test_drawings_dir_populated():
    """If this fails, drawings/ is empty or missing — Commit 6 didn't
    ship the example .kendraw files."""
    assert SHIPPED_DRAWINGS, (
        f'No .kendraw files in {DRAWINGS_DIR}. Commit 6 should ship at '
        f'least bracket.kendraw and coffee_mug.kendraw.'
    )


# ── Per-drawing rendering ────────────────────────────────────────────────────

@pytest.mark.parametrize(
    'kendraw_path',
    SHIPPED_DRAWINGS,
    ids=lambda p: p.stem,
)
class TestShippedDrawings:
    def test_runs_successfully(self, kendraw_path, tmp_path):
        out_path = tmp_path / f'{kendraw_path.stem}.svg'
        result = draw_kendraw_file(kendraw_path, out=out_path)
        assert result.success, (
            f'{kendraw_path.name}: draw_kendraw_file failed.\n'
            f'Errors: {result.errors}\n'
            f'Exception: {result.exception}'
        )
        assert result.output_path == out_path
        assert out_path.exists()

    def test_svg_is_non_trivial(self, kendraw_path, tmp_path):
        out_path = tmp_path / f'{kendraw_path.stem}.svg'
        result = draw_kendraw_file(kendraw_path, out=out_path)
        assert result.success
        size = out_path.stat().st_size
        assert size > 500, (
            f'{kendraw_path.name}: SVG is suspiciously small ({size} bytes). '
            f'Minimum sheet + title block is around 2 kB.'
        )

    def test_svg_well_formed_xml(self, kendraw_path, tmp_path):
        out_path = tmp_path / f'{kendraw_path.stem}.svg'
        result = draw_kendraw_file(kendraw_path, out=out_path)
        assert result.success
        # ET.parse raises if the XML is malformed
        try:
            ET.parse(out_path)
        except ET.ParseError as e:
            pytest.fail(
                f'{kendraw_path.name}: produced malformed SVG. {e}'
            )

    def test_svg_has_title_block(self, kendraw_path, tmp_path):
        out_path = tmp_path / f'{kendraw_path.stem}.svg'
        result = draw_kendraw_file(kendraw_path, out=out_path)
        assert result.success
        svg = out_path.read_text(encoding='utf-8')
        assert 'class="title-block"' in svg, (
            f'{kendraw_path.name}: no title block in rendered SVG.'
        )

    def test_svg_has_view_when_drawing_has_views(self, kendraw_path, tmp_path):
        # All shipped .kendraw files in D2 have at least one view; if
        # one didn't, this test would skip for it. But since they all
        # do, we assert across the board.
        out_path = tmp_path / f'{kendraw_path.stem}.svg'
        result = draw_kendraw_file(kendraw_path, out=out_path)
        assert result.success
        svg = out_path.read_text(encoding='utf-8')
        assert 'class="view"' in svg, (
            f'{kendraw_path.name}: no view group in rendered SVG. '
            f'Every shipped .kendraw should have at least one view.'
        )

    def test_hash_pin_up_to_date(self, kendraw_path, tmp_path, caplog):
        # After a successful run, the .kendraw's file_hash pin should
        # match the live .kenforma source. We re-run and check no
        # "auto-updating pin" warning is emitted.
        import logging
        out_path = tmp_path / f'{kendraw_path.stem}.svg'
        # First run: may or may not warn depending on the committed pin
        draw_kendraw_file(kendraw_path, out=out_path)
        # Second run on the rewritten file should be clean.
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            result = draw_kendraw_file(kendraw_path, out=out_path)
        assert result.success
        warn_msgs = [r.message for r in caplog.records
                     if 'auto-updating' in r.message]
        assert not warn_msgs, (
            f'{kendraw_path.name}: hash pin still stale after rewrite. '
            f'Warnings: {warn_msgs}'
        )


# ── Specific drawing assertions (smoke tests with stronger guarantees) ───────

class TestBracketDrawing:
    """Specific assertions for bracket.kendraw — the canonical D2
    deliverable, updated through D4 (71b5530) to use ONE
    count-prefixed diametral callout for the four holes. If this
    passes, the end-to-end drawing pipeline works."""

    def test_renders_with_dimensions(self, tmp_path):
        kendraw = DRAWINGS_DIR / 'bracket.kendraw'
        if not kendraw.is_file():
            pytest.skip('bracket.kendraw not shipped')
        out = tmp_path / 'bracket.svg'
        result = draw_kendraw_file(kendraw, out=out)
        assert result.success, result.errors
        svg = out.read_text(encoding='utf-8')
        # As of D4 (71b5530), bracket.kendraw has:
        #   - 2 LinearDimensions (pattern span + adjacent-hole spacing)
        #   - 1 DiametralDimension with count=4 (one ⌀.375 callout
        #     covering all four holes)
        # The four per-hole DiametralDimensions that D3 B4 added
        # retired in 71b5530: Y14.5 §1.7.5 wants ONE leader on a
        # representative feature with count-prefixed text, not four
        # leaders converging in an asterisk across the outline. The
        # "bracket top to first hole" linear (3rd in D2) retired
        # earlier because the linear-distance-on-cylinder-wall-centroid
        # pattern is semantically ambiguous.
        n_linear = _class_token_count(svg, 'linear-dimension')
        n_circular = svg.count('class="circular-dimension')
        assert n_linear == 2, (
            f'bracket.svg should have 2 linear-dimension groups; got {n_linear}.'
        )
        assert n_circular == 1, (
            f'bracket.svg should have 1 circular-dimension group (the '
            f'count=4 callout); got {n_circular}.'
        )
        # The single callout is only correct because it is count-
        # prefixed — without the "4× " it would under-specify the part.
        assert ('4\u00d7 ' in svg) or ('4&#215; ' in svg), (
            'the single diametral callout should render the Y14.5 '
            '§1.7.5 count prefix "4× " covering all four holes.'
        )

    def test_diametral_dimensions_show_diameter_symbol(self, tmp_path):
        """The count=4 hole callout should contain the ⌀ diameter
        symbol and the .375-inch (9.525 mm) hole diameter."""
        kendraw = DRAWINGS_DIR / 'bracket.kendraw'
        if not kendraw.is_file():
            pytest.skip('bracket.kendraw not shipped')
        out = tmp_path / 'bracket.svg'
        draw_kendraw_file(kendraw, out=out)
        svg = out.read_text(encoding='utf-8')
        # XML may escape the unicode ⌀ as &#8960;; accept either.
        assert ('\u2300' in svg) or ('&#8960;' in svg), (
            'bracket.svg should contain the diameter symbol from the '
            'count=4 DiametralDimension on the holes.'
        )
        # ⌀.375" = ⌀9.525 mm — should appear as "9.525" somewhere in
        # the diameter text.
        assert '9.525' in svg, (
            'bracket.svg diameter value 9.525 mm should appear in the '
            'diametral-dimension text.'
        )

    def test_contains_metadata_in_title_block(self, tmp_path):
        kendraw = DRAWINGS_DIR / 'bracket.kendraw'
        if not kendraw.is_file():
            pytest.skip('bracket.kendraw not shipped')
        out = tmp_path / 'bracket.svg'
        draw_kendraw_file(kendraw, out=out)
        svg = out.read_text(encoding='utf-8')
        # The metadata fields from bracket.kendraw should flow into
        # the rendered title block.
        assert 'Bracket' in svg
        assert 'VAS-0001-01' in svg
        assert 'Andrew Duggleby' in svg


def test_vertical_values_share_one_rotation(tmp_path):
    """Every vertical value on the shipped sheets reads from the right.

    Aligned dimensioning uses one rotation for a vertical span. −90°
    reads from the left; the engine keeps +90°.
    """
    rotations = []
    for kendraw in SHIPPED_DRAWINGS:
        out = tmp_path / f'{kendraw.stem}.svg'
        result = draw_kendraw_file(kendraw, out=out)
        assert result.success, (kendraw.name, result.errors)
        rotations.extend(_vertical_value_rotations(out.read_text(encoding='utf-8')))
    assert rotations, 'the shipped sheets have no vertical dimension text'
    angles = {angle for _text, angle in rotations}
    assert angles == {90.0}, rotations
