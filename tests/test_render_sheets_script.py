"""
tests/test_render_sheets_script.py
===================================
A smoke test for ``scripts/render_sheets.py``.

The script's own value is that a person looks at what it produces, which
no test can check. What a test *can* check is that it still runs — the
failure mode for a script nobody imports is that it rots quietly against
an API change and is discovered by the next person who needs it, at the
moment they need it.

``cairosvg`` is not a project dependency and is deliberately not being
made one: it needs libcairo, and adding a system library to everyone's
dev install to support one script is a bad trade. The same goes for
``pypdfium2`` and ``matplotlib``, the PDF and DXF rasterisers. So these
skip where the one they need is absent, which is most places, and run
where somebody is actually doing the looking.

The DXF path is where the tests earn their keep, because both ways of
getting it wrong produce a *plausible* picture rather than an error.

**Wrong colours.** ezdxf's modelspace background is dark and it derives
the ink colour from the background, so a sheet drawn with the defaults
is white ink on navy. Set the colours on the render context and
``draw_layout`` discards them, because it re-reads the layout's own.
The page then looks like a deliberate dark theme next to two white
ones — and hiding the axes frame, which seems like tidying, removes the
only dark thing on it and leaves white ink on white paper.
``test_the_dxf_raster_is_not_blank`` measures the page's mean
luminance, which is 43 when this is wrong and 252 when it is right.

**Wrong extent.** matplotlib fits its axes to the ink. That is a
perfectly good picture of the drawing and the wrong picture of the
*sheet*: ``bracket``'s ink lands at x[82,1717] of an 1800 px image
rather than spanning it, so ``--zoom`` over the same millimetres
selects a different region than it does in SVG and PDF — which is the
one thing a backend comparison cannot survive.
``test_every_backend_renders_the_whole_sheet`` measures the ink extent,
not the image size: ``set_size_inches`` forces the size either way, so
comparing sizes would pass on the bug.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

SCRIPTS = Path(__file__).parent.parent / 'scripts'


#: What each backend needs on top of the project's own dependencies.
_RASTERISER = {'svg': 'cairosvg', 'pdf': 'pypdfium2', 'dxf': 'matplotlib'}


def _script(*backends):
    """Import the script by path — ``scripts/`` is not a package.

    ``backends`` names the ones a test actually drives, so a box with
    ``pypdfium2`` but no libcairo still runs the PDF tests.
    """
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    pytest.importorskip('PIL', reason='Pillow required to crop')
    for backend in backends or ('svg',):
        module = _RASTERISER[backend]
        pytest.importorskip(module,
                            reason=f'{module} required to rasterise {backend}')

    import importlib.util

    spec = importlib.util.spec_from_file_location(
        'render_sheets', SCRIPTS / 'render_sheets.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['render_sheets'] = module
    spec.loader.exec_module(module)
    return module


def test_it_finds_the_shipped_sheets():
    """Names, not a count: a count would pass with the wrong five."""
    names = _script().sheet_names()

    assert 'bracket_gdt' in names and 'gusset_weldment' in names
    assert all(not n.endswith('.kendraw') for n in names)


def _load():
    """Import the script. Naming sheets does not need a rasteriser."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        'render_sheets', SCRIPTS / 'render_sheets.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['render_sheets'] = module
    spec.loader.exec_module(module)
    return module


def test_sheet_names_skips_editor_and_appledouble_dotfiles(tmp_path, monkeypatch):
    """``*.kendraw`` matches both of these, and neither is a sheet.

    Emacs locks the buffer as ``.#x.kendraw``, a symlink whose target
    is gone when the editor is not holding it. macOS writes
    ``._x.kendraw`` beside the file. ``Path.glob`` returns both.
    """
    (tmp_path / 'x.kendraw').write_text('# sheet\n', encoding='utf-8')
    lock = tmp_path / '.#x.kendraw'
    try:
        lock.symlink_to('user@host.12345')
    except (OSError, NotImplementedError):
        pytest.skip('symlinks unavailable on this filesystem')
    assert lock.is_symlink() and not lock.exists()
    (tmp_path / '._x.kendraw').write_bytes(b'\x00\x05\x16\x07')

    script = _load()
    monkeypatch.setattr(script, 'DRAWINGS', tmp_path)

    assert script.sheet_names() == ['x']


def test_it_writes_a_png(tmp_path):
    script = _script()

    assert script.main(['--only', 'bracket', '--out', str(tmp_path)]) == 0
    assert (tmp_path / 'bracket-svg.png').stat().st_size > 0


@pytest.mark.parametrize('backend', ('svg', 'pdf', 'dxf'))
def test_each_backend_writes_its_own_png(backend, tmp_path):
    """The name carries the backend so ``--backend all`` lands three
    comparable files rather than overwriting one."""
    script = _script(backend)

    assert script.main(['--only', 'bracket', '--backend', backend,
                        '--out', str(tmp_path)]) == 0
    assert (tmp_path / f'bracket-{backend}.png').stat().st_size > 0


def _ink_extent(png_path):
    """``(mean luminance, (x0, x1, y0, y1))`` of the dark pixels."""
    import numpy as np
    from PIL import Image

    with Image.open(png_path) as image:
        grey = np.asarray(image.convert('RGB'), dtype=float).mean(axis=2)
    ink = grey < 128
    assert ink.any(), f'{png_path.name} has no ink at all'
    rows = np.where(ink.any(axis=1))[0]
    cols = np.where(ink.any(axis=0))[0]
    return grey.mean(), (cols[0], cols[-1], rows[0], rows[-1]), grey.shape


def test_the_dxf_raster_is_not_blank(tmp_path):
    """White paper, black ink — and the failure is not an exception.

    Drawn with ezdxf's defaults the sheet is white ink on its dark
    modelspace background, which reads as a theme rather than a bug;
    hide the axes frame to tidy that up and the page goes white on
    white. Mean luminance separates them cleanly: 43 wrong, 252 right.
    """
    script = _script('dxf')
    script.main(['--only', 'bracket', '--backend', 'dxf',
                 '--out', str(tmp_path)])

    mean, _, _ = _ink_extent(tmp_path / 'bracket-dxf.png')
    assert mean > 200, f'the sheet should be white paper; mean was {mean:.1f}'


@pytest.mark.parametrize('backend', ('svg', 'pdf', 'dxf'))
def test_every_backend_renders_the_whole_sheet(backend, tmp_path):
    """The raster is the sheet, so ``--zoom`` means one thing.

    Measured on the ink rather than the image size: the DXF path forces
    the size with ``set_size_inches`` whether or not its axes are
    pinned to the sheet, so a size comparison passes on the bug. With
    the axes left to fit, ``bracket``'s ink spans x[82,1717] of 1800.
    """
    script = _script(backend)
    script.main(['--only', 'bracket', '--backend', backend,
                 '--width', '1800', '--out', str(tmp_path)])

    _, (x0, x1, y0, y1), (height, width) = _ink_extent(
        tmp_path / f'bracket-{backend}.png')
    margin = width // 50          # 2% of the sheet
    assert x0 <= margin and x1 >= width - 1 - margin, (x0, x1, width)
    assert y0 <= margin and y1 >= height - 1 - margin, (y0, y1, height)


def test_all_renders_every_backend(tmp_path):
    script = _script('svg', 'pdf', 'dxf')

    assert script.main(['--only', 'coffee_mug', '--backend', 'all',
                        '--out', str(tmp_path)]) == 0
    written = {p.name for p in tmp_path.glob('*.png')}
    assert written == {'coffee_mug-svg.png', 'coffee_mug-pdf.png',
                       'coffee_mug-dxf.png'}


def test_a_zoom_writes_a_second_smaller_image(tmp_path):
    """The crop is the half that matters. Both defects this script was
    written after were invisible at full-sheet width."""
    from PIL import Image

    script = _script()
    script.main(['--only', 'gusset_weldment', '--out', str(tmp_path),
                 '--width', '2400', '--zoom', '185,150,345,275'])

    with Image.open(tmp_path / 'gusset_weldment-svg.png') as full, \
            Image.open(tmp_path / 'gusset_weldment-svg-zoom.png') as crop:
        assert crop.size[0] < full.size[0]
        assert crop.size[1] < full.size[1]


def test_the_crop_is_read_in_sheet_millimetres(tmp_path):
    """``--zoom`` takes the coordinates a ``.kendraw`` uses for ``pos=``,
    so a region can be read straight off the source rather than
    converted. A 160 mm window of a 431.8 mm sheet is about 37% of it."""
    from PIL import Image

    script = _script()
    script.main(['--only', 'bracket', '--out', str(tmp_path),
                 '--width', '2000', '--zoom', '0,0,160,100'])

    with Image.open(tmp_path / 'bracket-svg-zoom.png') as crop:
        assert crop.size[0] == pytest.approx(2000 * 160 / 431.8, abs=2)


@pytest.mark.parametrize('argv', [
    ['--only', 'no_such_sheet'],
    ['--zoom', '1,2'],
    ['--zoom', 'a,b,c,d'],
    ['--backend', 'latex'],
    ['--backend', 'step'],
])
def test_bad_input_is_refused_before_anything_is_rendered(argv, tmp_path):
    script = _script()

    assert script.main(argv + ['--out', str(tmp_path)]) == 2
    assert list(tmp_path.iterdir()) == []
