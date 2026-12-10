#!/usr/bin/env python3
"""
scripts/render_sheets.py
========================
Rasterise every shipped ``.kendraw`` so somebody can look at it.

Why this exists
---------------
The suite can prove a sheet renders, that every annotation resolved, and
that each value matches the number the source states. It cannot prove
the sheet is *right*, because the defects that reach released drawings
are the ones no assertion is watching for. Four in this project's
history, every one found by rasterising a sheet and looking, none by a
test:

- every PDF arrowhead ever drawn was mirrored (round nine);
- the V- and bevel-groove weld symbols were drawn upside down (D5.9);
- datum A was identified on the same drawn line as datum C, because its
  face is on the far side of the plate in the only view the sheet had
  (PR #301);
- the weld and surface-texture leaders were emitted outside their
  stroked group, so three lines on two shipped sheets were in the file,
  at the right coordinates, and never drawn (PR #306);
- every string on every DXF sheet was wider than the cell budgeted for
  it, because the DXF backend reads the shared lettering nominal as a
  capital height where the other three read it as an em — the notes
  running over the title block rule, two of ``bracket``'s dimensions
  overlapping by 7.67 mm (PR #337, ``docs/phase-d6-dxf-design.md`` §8).

Each was obvious in a picture and invisible to a green suite. The
looking is the technique; this makes it one command instead of thirty
lines of throwaway script, which is the difference between doing it
every round and doing it when someone remembers.

Three of those five were **backend-specific**: mirrored arrowheads in
PDF only, unstroked leaders in SVG only, oversized lettering in DXF
only. A pass over one backend would have found one of them. So
``--backend`` renders any of the three raster-able formats, and
``--backend all`` renders each sheet through all three side by side,
which is how the fifth was found — the same title block, correct in
PDF and overrunning in DXF, in two files a directory listing apart.

Two things it deliberately does *not* do
----------------------------------------
**It does not parse anything itself.** Every format is rasterised by
its own renderer — `cairosvg` for SVG, `pypdfium2` for PDF, ezdxf's
`drawing` add-on for DXF — and never by code written here. Two of this
seat's own recipe notes record a hand-written parser drawing a
convincing wrong picture: arcs as their complement, then a whole sheet
as blank because the view geometry is ``<path d="M … L …">`` inside a
transformed ``<g>``. A picture you rendered yourself is a second
implementation that can be wrong on its own, and the whole point is to
trust what you are looking at.

**It does not compare against a baseline.** Not a screenshot test: no
expected images, nothing to bless, no failures to triage. The output is
for a person to look at, and a stored baseline would only tell you a
sheet changed — which the geometry hash already does, and which was
true of none of the four defects above.

Usage
-----
    python scripts/render_sheets.py                     # every sheet, SVG
    python scripts/render_sheets.py --only gusset_weldment
    python scripts/render_sheets.py --backend all       # SVG, PDF and DXF
    python scripts/render_sheets.py --backend dxf --width 5200 \
        --zoom 185,150,345,275                          # a detail crop

``--zoom`` takes sheet millimetres, ``x0,y0,x1,y1``, lower-left origin —
the same coordinates a ``.kendraw`` uses for ``pos=``, so a region can
be read straight off the source. Both the weld-arrow and the
surface-finish defects were invisible at full-sheet width and plain at
``--width 5200`` over a 160 mm crop.

It means the same thing in every backend, which is the one thing the
DXF path has to work for. `pypdfium2` renders a PDF page that *is* the
sheet, so millimetres map to pixels uniformly; matplotlib fits its axes
to the drawn content, which would silently make a crop mean something
different, so ``_rasterise_dxf`` pins the axes to the sheet box instead
of letting them fit. A crop of the same region in two backends is then
the same region.

Files are named ``<sheet>-<backend>.png``, and a crop
``<sheet>-<backend>-zoom.png``, so ``--backend all`` lands three
comparable images side by side in a listing.

Needs ``pythonocc-core`` (the sheets project real geometry) and, per
backend, ``cairosvg``, ``pypdfium2`` or ``matplotlib``. Says which is
missing, for the backends actually asked for, rather than failing
part-way.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DRAWINGS = REPO / 'drawings'

#: Wide enough that a title block is legible and a leader is a line
#: rather than a smudge. Detail work wants --width 5200 and a --zoom.
DEFAULT_WIDTH_PX = 1800

#: The backends that produce something a person can look at, and the
#: rasteriser each one needs. LaTeX is deliberately absent: it renders
#: through a TeX installation rather than a Python library, which is a
#: different kind of prerequisite and a different script.
BACKENDS = ('svg', 'pdf', 'dxf')

#: What to install for each, when it is missing.
_RASTERISER = {
    'svg': ('cairosvg', 'pip install cairosvg'),
    'pdf': ('pypdfium2', 'pip install pypdfium2'),
    'dxf': ('matplotlib', 'pip install matplotlib'),
}


def sheet_names() -> list:
    """Every shipped ``.kendraw``, in a stable order.

    ``Path.glob`` matches a leading dot. An Emacs lock
    (``.#x.kendraw``, often a dangling symlink) and a macOS
    AppleDouble (``._x.kendraw``) are not sheets.
    """
    return sorted(
        path.stem for path in DRAWINGS.glob('*.kendraw')
        if not path.name.startswith('.'))


def _rasterise_svg(path: Path, png_path: Path, width_px: int, sheet) -> None:
    """SVG through cairosvg, which honours the viewBox as the sheet."""
    import cairosvg

    cairosvg.svg2png(url=str(path), write_to=str(png_path),
                     output_width=width_px, background_color='white')


def _rasterise_pdf(path: Path, png_path: Path, width_px: int, sheet) -> None:
    """PDF through pypdfium2 — the page *is* the sheet, so the scale is
    just pixels over millimetres."""
    import pypdfium2 as pdfium

    page = pdfium.PdfDocument(str(path))[0]
    # render() scales the page's own points; the page is the sheet, so
    # asking for width_px across it is width_px / page-width in points.
    page.render(scale=width_px / page.get_width()).to_pil().save(png_path)


def _rasterise_dxf(path: Path, png_path: Path, width_px: int, sheet) -> None:
    """DXF through ezdxf's own drawing add-on.

    The axes are pinned to the sheet box rather than fitted to the
    drawn content. Left to fit, a DXF raster would be cropped to
    whatever ink happens to be on the sheet, ``--width`` would mean a
    different number of pixels per millimetre on every sheet, and
    ``--zoom`` would quietly select a different region than it does in
    SVG and PDF. Comparing two backends is the whole point, so they
    have to agree about where the paper is.
    """
    import matplotlib
    matplotlib.use('Agg')
    import ezdxf
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from ezdxf.addons.drawing.properties import LayoutProperties

    inches = 10.0                       # arbitrary; dpi carries --width
    doc = ezdxf.readfile(str(path))
    figure = plt.figure()
    axes = figure.add_axes([0, 0, 1, 1])
    context = RenderContext(doc)
    # White paper, black ink. Handed to draw_layout rather than set on
    # the context beforehand: draw_layout re-reads the layout's own
    # properties and discards anything set on the context first, so the
    # sheet comes out on ezdxf's dark modelspace background — a poor
    # thing to compare against two white ones. ezdxf derives the ink
    # colour from the background, so setting the one sets both.
    properties = LayoutProperties.from_layout(doc.modelspace())
    properties.set_colors('#FFFFFF')
    try:
        Frontend(context, MatplotlibBackend(axes)).draw_layout(
            doc.modelspace(), finalize=True, layout_properties=properties)
        # Everything after draw_layout has to happen after it, and each
        # for its own measured reason:
        #
        # * finalize() fits the axes to the ink and *resizes the
        #   figure*, so a limit or a figsize set beforehand is gone by
        #   the time savefig runs;
        # * the limits are what make the raster the sheet. Left fitted,
        #   bracket's ink lands at x[82,1717] of an 1800 px image
        #   instead of spanning it, and a --zoom of the same
        #   millimetres would select a different region than it does in
        #   SVG and PDF.
        axes.set_aspect('equal')
        axes.set_xlim(0.0, sheet.width_mm)
        axes.set_ylim(0.0, sheet.height_mm)
        axes.set_axis_off()
        figure.set_size_inches(
            inches, inches * sheet.height_mm / sheet.width_mm)
        figure.savefig(png_path, dpi=width_px / inches, facecolor='white')
    finally:
        plt.close(figure)


_RASTERISE = {'svg': _rasterise_svg, 'pdf': _rasterise_pdf,
              'dxf': _rasterise_dxf}


def render(name: str, out_dir: Path, *, width_px: int = DEFAULT_WIDTH_PX,
           zoom: tuple = None, backend: str = 'svg') -> Path:
    """Render one sheet through one backend to PNG; return the path.

    The picture is what most callers want. ``render_result`` is the
    same work and also hands back what the backend could not draw.

    ``zoom`` is ``(x0, y0, x1, y1)`` in sheet millimetres with a
    lower-left origin. The crop is done on the raster rather than by
    reducing the exported file, so ``--width`` means the same thing
    with and without it, and the same thing in every backend: the
    pixels across the *whole sheet*, of which the crop keeps a part.
    Asking for a 160 mm window at width 5200 gives about 1900 px across
    that window.
    """
    return render_result(name, out_dir, width_px=width_px, zoom=zoom,
                         backend=backend)[0]


def render_result(name: str, out_dir: Path, *,
                  width_px: int = DEFAULT_WIDTH_PX, zoom: tuple = None,
                  backend: str = 'svg') -> tuple:
    """``(png_path, skips)`` — the picture, and the holes in it.

    A skipped annotation is something the backend could not draw, which
    on a sheet you are about to *look at* is exactly the thing you would
    otherwise take for an absence in the design. The candidates are the
    Y14.5 glyphs a PDF or DXF font cannot carry. Zero on all five
    shipped sheets in all three backends today, which is worth knowing
    and worth being told when it stops being true.

    Exported once and rasterised once: asking for the skips separately
    would mean projecting every view a second time.
    """
    from PIL import Image

    from kenforma.drawing._runner import draw_kendraw_file

    out_dir.mkdir(parents=True, exist_ok=True)
    exported = out_dir / f'{name}.{backend}'
    result = draw_kendraw_file(DRAWINGS / f'{name}.kendraw', out=exported,
                               backend=backend)
    if not result.success:
        raise RuntimeError(f'{name} did not render to {backend}: '
                           f'{result.errors}')

    png_path = out_dir / f'{name}-{backend}.png'
    sheet = result.drawing.sheet
    skips = list(result.drawing.last_export_skips)
    _RASTERISE[backend](exported, png_path, width_px, sheet)
    if zoom is None:
        return png_path, skips

    with Image.open(png_path) as image:
        px_w, px_h = image.size
        sx, sy = px_w / sheet.width_mm, px_h / sheet.height_mm
        x0, y0, x1, y1 = zoom
        # Sheet y is up from the bottom; image y is down from the top.
        box = (int(x0 * sx), int(px_h - y1 * sy),
               int(x1 * sx), int(px_h - y0 * sy))
        cropped = out_dir / f'{name}-{backend}-zoom.png'
        image.crop(box).save(cropped)
    return cropped, skips


def _missing_dependency(backends=BACKENDS) -> str:
    """Which prerequisite is absent, or ''.

    Checked up front so a run over five sheets does not fail on the
    last one, and checked only for the backends actually asked for: a
    PDF pass should not need libcairo installed.
    """
    try:
        import OCC.Core  # noqa: F401
    except ImportError:
        return ('pythonocc-core is required — the sheets project real '
                'geometry.\n  conda install -c conda-forge pythonocc-core')
    import importlib

    for backend in backends:
        module, how = _RASTERISER[backend]
        try:
            importlib.import_module(module)
        except ImportError:
            return (f'{module} is required to rasterise {backend}.\n'
                    f'  {how}')
    try:
        import PIL  # noqa: F401
    except ImportError:
        return 'Pillow is required to crop.\n  pip install Pillow'
    return ''


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description='Rasterise the shipped .kendraw sheets so a person '
                    'can look at them.')
    parser.add_argument('--out', type=Path,
                        default=REPO / 'build' / 'sheets',
                        help='output directory (default: build/sheets)')
    parser.add_argument('--only', action='append', metavar='NAME',
                        help='render just this sheet; repeatable')
    parser.add_argument('--width', type=int, default=DEFAULT_WIDTH_PX,
                        metavar='PX', help='pixels across the whole sheet')
    parser.add_argument('--zoom', metavar='X0,Y0,X1,Y1',
                        help='also write a crop, in sheet mm, lower-left '
                             'origin')
    parser.add_argument('--backend', action='append', metavar='NAME',
                        help=f'one of {", ".join(BACKENDS)}, or "all"; '
                             'repeatable (default: svg)')
    args = parser.parse_args(argv)

    backends = args.backend or ['svg']
    if 'all' in backends:
        backends = list(BACKENDS)
    unknown_backends = [b for b in backends if b not in BACKENDS]
    if unknown_backends:
        print(f'no such backend: {", ".join(unknown_backends)}\n'
              f'have: {", ".join(BACKENDS)}, or "all"', file=sys.stderr)
        return 2

    missing = _missing_dependency(backends)
    if missing:
        print(missing, file=sys.stderr)
        return 2

    zoom = None
    if args.zoom:
        try:
            zoom = tuple(float(v) for v in args.zoom.split(','))
        except ValueError:
            zoom = ()
        if len(zoom) != 4:
            print(f'--zoom wants four numbers in sheet mm, '
                  f'x0,y0,x1,y1 — got {args.zoom!r}', file=sys.stderr)
            return 2

    available = sheet_names()
    wanted = args.only or available
    unknown = [n for n in wanted if n not in available]
    if unknown:
        print(f'no such sheet: {", ".join(unknown)}\n'
              f'have: {", ".join(available)}', file=sys.stderr)
        return 2

    for name in wanted:
        for backend in backends:
            written, skips = render_result(name, args.out,
                                           width_px=args.width, zoom=zoom,
                                           backend=backend)
            note = f'  ({len(skips)} annotation(s) skipped)' if skips else ''
            print(f'{written}{note}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
