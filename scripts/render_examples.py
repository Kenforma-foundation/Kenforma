#!/usr/bin/env python3
"""Hero PNGs of shipped examples from the real Kenforma GL viewport.

A ``workflow_dispatch`` job on kf-runner-gpu2 runs this and uploads the
PNGs as the ``example-renders`` artifact. It is the grabFramebuffer path
the render benchmark uses, not matplotlib: shaded SDF, the product iso
camera, a studio gradient, and a 2× supersample because the viewport
format has no MSAA.

Showcase names live in the ``DEFAULT_*`` tuples below; append a stem
to add a model (machine vise, rebuilt impeller) without touching
discovery. Directory examples (``examples/<name>/<name>.kenforma``)
resolve the same way a file example does.

    python scripts/render_examples.py --list
    python scripts/render_examples.py --out /tmp/example-renders
    python scripts/render_examples.py --examples bracket --resolution 1920x1080
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EXAMPLES = REPO / 'examples'
DRAWINGS = REPO / 'drawings'

#: Append a stem to any of these tuples to grow the brag-deck set.
DEFAULT_EXAMPLES: tuple[str, ...] = (
    'bracket',
    'b165_flange',
    'lifting_eye',
    'turbopump_impeller',  # current tree, as-is
)
DEFAULT_SECTIONS: tuple[str, ...] = (
    'sae_manifold',
)
DEFAULT_DRAWINGS: tuple[str, ...] = (
    'bracket',
    'bracket_gdt',
)
#: A VisIt plot of fem/lifting_eye needs a MOOSE Exodus (gitignored)
#: and VisIt on PATH. gpu2 is not kf-fem; leave empty, or maybe_fem_png
#: will pick the plot up if both happen to be present.
DEFAULT_FEM_PLOTS: tuple[str, ...] = ()
DEFAULT_RESOLUTION = '1920x1080'
DEFAULT_SUPERSAMPLE = 2

#: World-space clip normal for a named section. Missing names use +X.
SECTION_NORMALS: dict[str, tuple[float, float, float]] = {
    'sae_manifold': (0.0, 1.0, 0.0),  # through the SAE-08 port axis
}

FEM_LIFTING_EYE_EXODUS = (
    REPO / 'fem' / 'lifting_eye' / 'lifting_eye_linear_static.e')

# Breathing room past load_part's fit so the model is not jammed in the frame.
CAMERA_DISTANCE_SCALE = 1.12

# Dark CAD edge over the shaded surface (theme edges_shaded is near-black).
EDGE_RGB = (10, 18, 34)
SILHOUETTE_ALPHA = 0.72
CREASE_ALPHA = 0.38
CREASE_PERCENTILE = 92.0
BACKGROUND_DELTA = 18.0


# ── discovery / CLI (no Qt, no GL) ───────────────────────────────────────────

def example_path(name: str) -> Path | None:
    """``examples/<name>.kenforma`` or ``examples/<name>/<name>.kenforma``."""
    stem = name.strip()
    if not stem or stem.startswith('.') or '/' in stem or '\\' in stem:
        return None
    file_path = EXAMPLES / f'{stem}.kenforma'
    if file_path.is_file():
        return file_path
    nested = EXAMPLES / stem / f'{stem}.kenforma'
    if nested.is_file():
        return nested
    folder = EXAMPLES / stem
    if folder.is_dir():
        hits = sorted(
            path for path in folder.glob('*.kenforma')
            if not path.name.startswith('.')
        )
        if len(hits) == 1:
            return hits[0]
    return None


def discover_examples() -> dict[str, Path]:
    """Name → path for every shipped example, files then directories."""
    found: dict[str, Path] = {}
    for path in sorted(EXAMPLES.glob('*.kenforma')):
        if path.name.startswith('.'):
            continue
        found[path.stem] = path
    for folder in sorted(p for p in EXAMPLES.iterdir() if p.is_dir()):
        if folder.name.startswith('.') or folder.name in found:
            continue
        path = example_path(folder.name)
        if path is not None:
            found[folder.name] = path
    return found


def parse_names(text: str) -> list[str]:
    """Comma-separated example names, blanks dropped, order kept."""
    seen: set[str] = set()
    names: list[str] = []
    for part in (text or '').split(','):
        name = part.strip()
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


def parse_resolution(text: str) -> tuple[int, int]:
    """``1920x1080`` (ASCII or ×). Both sides must be positive."""
    raw = (text or '').strip().lower().replace('×', 'x').replace(' ', '')
    width_s, sep, height_s = raw.partition('x')
    if not sep:
        raise ValueError(f'resolution {text!r} is not WxH')
    try:
        width, height = int(width_s), int(height_s)
    except ValueError as exc:
        raise ValueError(f'resolution {text!r} is not WxH') from exc
    if width < 16 or height < 16:
        raise ValueError(f'resolution {text!r} is too small')
    return width, height


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Render hero PNGs of Kenforma examples from the GL viewport.')
    parser.add_argument(
        '--examples', default='', metavar='NAMES',
        help='comma-separated names under examples/ '
             f'(default: {",".join(DEFAULT_EXAMPLES)})')
    parser.add_argument(
        '--resolution', default=DEFAULT_RESOLUTION, metavar='WxH',
        help=f'output size (default: {DEFAULT_RESOLUTION})')
    parser.add_argument(
        '--out', type=Path, default=REPO / 'build' / 'example-renders',
        help='output directory')
    parser.add_argument(
        '--supersample', type=int, default=DEFAULT_SUPERSAMPLE, metavar='N',
        help='render scale before downsample (default: 2; MSAA is off)')
    parser.add_argument(
        '--section', default='', metavar='NAMES',
        help='comma-separated examples to section with hatch '
             f'(default: {",".join(DEFAULT_SECTIONS)})')
    parser.add_argument(
        '--drawing', default='', metavar='NAMES',
        help='comma-separated .kendraw stems to rasterise '
             f'(default: {",".join(DEFAULT_DRAWINGS)})')
    parser.add_argument(
        '--no-section', action='store_true', help='skip section views')
    parser.add_argument(
        '--no-drawing', action='store_true', help='skip drawing sheets')
    parser.add_argument(
        '--no-fem', action='store_true',
        help='skip the lifting_eye FEM plot even if Exodus+VisIt exist')
    parser.add_argument(
        '--list', action='store_true',
        help='print discovered example names and exit')
    parser.add_argument(
        '--dry-run', action='store_true',
        help='print planned outputs without opening a GL context')
    return parser


def resolve_examples(text: str) -> list[tuple[str, Path]]:
    wanted = parse_names(text) or list(DEFAULT_EXAMPLES)
    resolved: list[tuple[str, Path]] = []
    missing: list[str] = []
    for name in wanted:
        path = example_path(name)
        if path is None:
            missing.append(name)
        else:
            resolved.append((name, path))
    if missing:
        have = ', '.join(sorted(discover_examples()))
        raise SystemExit(
            f'no such example: {", ".join(missing)}\nhave: {have}')
    return resolved


def resolve_sections(text: str) -> list[tuple[str, Path]]:
    wanted = parse_names(text) or list(DEFAULT_SECTIONS)
    return resolve_examples(','.join(wanted)) if wanted else []


def resolve_drawings(text: str) -> list[str]:
    wanted = parse_names(text) or list(DEFAULT_DRAWINGS)
    missing = [
        name for name in wanted
        if not (DRAWINGS / f'{name}.kendraw').is_file()
    ]
    if missing:
        have = ', '.join(
            path.stem for path in sorted(DRAWINGS.glob('*.kendraw'))
            if not path.name.startswith('.'))
        raise SystemExit(
            f'no such drawing: {", ".join(missing)}\nhave: {have}')
    return wanted


def fem_plot_available() -> bool:
    """True when a lifting_eye Exodus and VisIt are both on this machine."""
    import shutil
    if not FEM_LIFTING_EYE_EXODUS.is_file():
        return False
    return bool(shutil.which('visit') or shutil.which('visit-cli'))


def maybe_fem_png(out_dir: Path) -> Path | None:
    """VisIt von Mises plot if the Exodus and VisIt are already there.

    A MOOSE solve is not cheap and gpu2 is not a kf-fem runner, so this
    returns None unless both inputs already exist.
    """
    import subprocess
    if not fem_plot_available():
        return None
    dest = out_dir / 'lifting_eye_fem.png'
    dest.parent.mkdir(parents=True, exist_ok=True)
    smoke = REPO / 'scripts' / 'visit_exodus_smoke.py'
    result = subprocess.run(
        [sys.executable, str(smoke),
         '--exodus', str(FEM_LIFTING_EYE_EXODUS),
         '--var', 'vonmises_stress',
         '--out-png', str(dest)],
        check=False,
    )
    if result.returncode != 0 or not dest.is_file():
        return None
    return dest


def planned_outputs(args: argparse.Namespace) -> list[str]:
    """Output stems the run will write, for --dry-run and tests."""
    names = [name for name, _path in resolve_examples(args.examples)]
    outputs = list(names)
    if not args.no_section:
        outputs.extend(
            f'{name}_section' for name, _path in resolve_sections(args.section))
    if not args.no_drawing:
        outputs.extend(f'{name}_sheet' for name in resolve_drawings(args.drawing))
    if not args.no_fem and (DEFAULT_FEM_PLOTS or fem_plot_available()):
        outputs.append('lifting_eye_fem')
    return outputs


# ── GL hero / section ────────────────────────────────────────────────────────

def _qt_app():
    from kenforma.ui.gl import configure_opengl_for_application
    from PyQt6.QtWidgets import QApplication

    configure_opengl_for_application()
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    return app


def _load_part(path: Path):
    from kenforma.runner import KenformaRunner

    result = KenformaRunner().run(str(path))
    if result.part is None:
        raise SystemExit(
            f'{path.name} built no Part (errors: {result.errors})')
    return result.part


def _hide_chrome(view) -> None:
    overlay = getattr(view, '_overlay', None)
    if overlay is not None:
        overlay.hide()
    label = getattr(view, '_undrawn_label', None)
    if label is not None:
        label.hide()


def _studio_theme_uniforms(view, ul) -> None:
    """Sky gradient with the floor grid faded into the horizon.

    The shader always composites a ground grid. Matching both grid
    colours to the gradient bottom turns it into a studio cyc instead
    of graph paper. paintGL looks this up on the class
    (``KenformaGLViewport._set_theme_uniforms(self, ul)``), so a live
    product shot must patch the class method, not an instance attribute.
    """
    from OpenGL.GL import glUniform3f
    from kenforma.ui.theme import current_theme

    theme = current_theme()
    top = theme.rgb01('gradient_top')
    bottom = theme.rgb01('gradient_bottom')
    glUniform3f(ul('uSkyTop'), *top)
    glUniform3f(ul('uSkyBottom'), *bottom)
    glUniform3f(ul('uGridMinor'), *bottom)
    glUniform3f(ul('uGridMajor'), *bottom)


def _capped_widget_size(
        width: int, height: int, max_dims: tuple[int, int],
        dpr: float) -> tuple[int, int]:
    """Widget size that fits inside ``GL_MAX_VIEWPORT_DIMS`` at this dpr."""
    scale = float(dpr) if dpr else 1.0
    max_w, max_h = max_dims
    cap_w = max(1, int(max_w / scale))
    cap_h = max(1, int(max_h / scale))
    return min(int(width), cap_w), min(int(height), cap_h)


def _max_viewport_dims() -> tuple[int, int]:
    from OpenGL.GL import GL_MAX_VIEWPORT_DIMS, glGetIntegerv

    raw = glGetIntegerv(GL_MAX_VIEWPORT_DIMS)
    try:
        max_w, max_h = int(raw[0]), int(raw[1])
    except (TypeError, IndexError):
        max_w = max_h = int(raw)
    return max(1, max_w), max(1, max_h)


def _assert_grab_size(image, view, widget_w: int, widget_h: int) -> None:
    """Refuse a framebuffer the window manager (or a dpr mismatch) shrank."""
    dpr = float(view.devicePixelRatioF() or 1.0)
    want_w = int(round(widget_w * dpr))
    want_h = int(round(widget_h * dpr))
    got_w, got_h = int(image.width()), int(image.height())
    if (got_w, got_h) != (want_w, want_h):
        raise SystemExit(
            f'grabFramebuffer was {got_w}x{got_h}, expected {want_w}x{want_h} '
            f'({widget_w}x{widget_h} widget × dpr {dpr:g}). '
            f'The window manager clamped the viewport; refusing a soft image.')


def install_studio_theme(cls):
    """Point ``cls._set_theme_uniforms`` at the studio cyc. Returns the original."""
    original = cls._set_theme_uniforms
    cls._set_theme_uniforms = _studio_theme_uniforms
    return original


def install_default_studio_theme():
    """Patch the live viewport class. Returns ``(cls, original)``."""
    from kenforma.ui.gl.viewport import KenformaGLViewport
    return KenformaGLViewport, install_studio_theme(KenformaGLViewport)


def _open_view(part, width: int, height: int):
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.viewcube import home_angles

    app = _qt_app()
    view = KenformaGLViewport()
    view.resize(width, height)
    view.show()
    app.processEvents()
    view.makeCurrent()
    dpr = float(view.devicePixelRatioF() or 1.0)
    capped_w, capped_h = _capped_widget_size(
        width, height, _max_viewport_dims(), dpr)
    if (capped_w, capped_h) != (int(width), int(height)):
        view.resize(capped_w, capped_h)
        app.processEvents()
        view.makeCurrent()
    view._hero_widget_size = (capped_w, capped_h)
    if part is not None:
        view.load_part(part)
    _hide_chrome(view)
    azimuth, elevation = home_angles()
    view._camera.azimuth = float(azimuth)
    view._camera.elevation = float(elevation)
    view.fit_scene()
    view._camera.distance = float(view._camera.distance) * CAMERA_DISTANCE_SCALE
    app.processEvents()
    if getattr(view, '_program', None) is None:
        view.close()
        raise SystemExit(
            'no GL program — there is a Qt surface but no usable OpenGL '
            'context. Unset QT_QPA_PLATFORM=offscreen and run on a GPU '
            'runner with a real display or EGL.')
    # Two grabs: the first after a load absorbs the shader compile.
    warmup = view.grabFramebuffer()
    _assert_grab_size(warmup, view, capped_w, capped_h)
    app.processEvents()
    return app, view


def _qimage_rgb(image):
    import numpy as np

    width, height = image.width(), image.height()
    ptr = image.constBits()
    ptr.setsize(height * image.bytesPerLine())
    arr = np.frombuffer(ptr, np.uint8).reshape(height, image.bytesPerLine() // 4, 4)
    return arr[:, :width, :3].copy()


def _grab_rgb(view, app):
    view.update()
    app.processEvents()
    view.grabFramebuffer()
    app.processEvents()
    image = view.grabFramebuffer()
    widget_w, widget_h = getattr(
        view, '_hero_widget_size', (view.width(), view.height()))
    _assert_grab_size(image, view, widget_w, widget_h)
    return _qimage_rgb(image)


def _background_mask(rgb):
    """True on studio-gradient pixels, using a border-fitted vertical ramp."""
    import numpy as np

    height, _width, _ch = rgb.shape
    lum = rgb.astype(np.float32).mean(axis=2)
    top = np.median(lum[0:4], axis=0).mean()
    bottom = np.median(lum[-4:], axis=0).mean()
    ramp = np.linspace(top, bottom, height, dtype=np.float32)[:, None]
    return np.abs(lum - ramp) <= BACKGROUND_DELTA


def _add_cad_edges(rgb):
    """Silhouette plus crease lines on the shaded model."""
    import numpy as np
    from scipy import ndimage

    background = _background_mask(rgb)
    model = ~background
    if not np.any(model):
        return rgb
    gray = rgb.astype(np.float32).mean(axis=2)
    silhouette = model & ndimage.binary_dilation(background, iterations=2)
    gx = ndimage.sobel(gray, axis=1)
    gy = ndimage.sobel(gray, axis=0)
    mag = np.hypot(gx, gy)
    interior = ndimage.binary_erosion(model, iterations=2)
    if np.any(interior):
        floor = np.percentile(mag[interior], CREASE_PERCENTILE)
    else:
        floor = np.inf
    crease = interior & (mag >= floor)
    out = rgb.astype(np.float32)
    edge = np.array(EDGE_RGB, dtype=np.float32)
    if np.any(silhouette):
        a = SILHOUETTE_ALPHA
        out[silhouette] = (1.0 - a) * out[silhouette] + a * edge
    if np.any(crease):
        a = CREASE_ALPHA
        out[crease] = (1.0 - a) * out[crease] + a * edge
    return np.clip(out, 0, 255).astype(np.uint8)


def _downsample(rgb, width: int, height: int):
    try:
        from PIL import Image
        return np_from_pil(
            Image.fromarray(rgb).resize((width, height), Image.Resampling.LANCZOS))
    except ImportError:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QImage

        h, w, _ = rgb.shape
        image = QImage(rgb.tobytes(), w, h, 3 * w, QImage.Format.Format_RGB888)
        scaled = image.scaled(
            width, height,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        return _qimage_to_rgb(scaled)


def np_from_pil(image):
    import numpy as np
    return np.asarray(image.convert('RGB'))


def _qimage_to_rgb(image):
    import numpy as np
    from PyQt6.QtGui import QImage

    converted = image.convertToFormat(QImage.Format.Format_RGB888)
    w, h = converted.width(), converted.height()
    ptr = converted.constBits()
    ptr.setsize(h * converted.bytesPerLine())
    arr = np.frombuffer(ptr, np.uint8).reshape(h, converted.bytesPerLine())
    return arr[:, : w * 3].reshape(h, w, 3).copy()


def _save_png(rgb, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image
        Image.fromarray(rgb).save(path)
        return
    except ImportError:
        pass
    from PyQt6.QtGui import QImage
    h, w, _ = rgb.shape
    image = QImage(rgb.tobytes(), w, h, 3 * w, QImage.Format.Format_RGB888)
    if not image.save(str(path), 'PNG'):
        raise SystemExit(f'failed to write {path}')


def _section_plane(view, name: str = ''):
    """Cut through the scene centre so the cap hatch reads as a section."""
    bounds = view.scene_bounds()
    if bounds is None:
        return False
    lo, hi = bounds
    nx, ny, nz = SECTION_NORMALS.get(name, (1.0, 0.0, 0.0))
    offset = 0.5 * (
        nx * (float(lo[0]) + float(hi[0]))
        + ny * (float(lo[1]) + float(hi[1]))
        + nz * (float(lo[2]) + float(hi[2]))
    )
    return view.set_clip_plane((nx, ny, nz), offset)


def render_hero(path: Path, out_path: Path, width: int, height: int,
                supersample: int, *, section: bool = False) -> Path:
    from kenforma.ui.gl import _GL_AVAILABLE
    from kenforma.ui.gl.viewport import KenformaGLViewport

    if not _GL_AVAILABLE:
        raise SystemExit(
            'PyOpenGL / PyQt6 OpenGL is not importable. '
            "Install with: pip install 'kenforma[ui]'")

    part = _load_part(path)
    render_w = width * supersample
    render_h = height * supersample
    # paintGL calls KenformaGLViewport._set_theme_uniforms(self, ul) on
    # the class. Patch that method for this shot, then put the original
    # back so a later widget in the same process keeps the product grid.
    original_theme = install_studio_theme(KenformaGLViewport)
    try:
        app, view = _open_view(part, render_w, render_h)
        try:
            if section and not _section_plane(view, path.stem):
                raise SystemExit(
                    f'{path.stem}: could not set a section clip plane')
            rgb = _grab_rgb(view, app)
        finally:
            view.close()
            app.processEvents()
    finally:
        KenformaGLViewport._set_theme_uniforms = original_theme
    rgb = _add_cad_edges(rgb)
    if supersample > 1:
        rgb = _downsample(rgb, width, height)
    _save_png(rgb, out_path)
    return out_path


# ── drawing sheet ────────────────────────────────────────────────────────────

def render_drawing_sheet(name: str, out_path: Path, width: int) -> Path:
    """Project a shipped .kendraw through the drawing pipeline and rasterise."""
    from kenforma.drawing._runner import draw_kendraw_file

    kendraw = DRAWINGS / f'{name}.kendraw'
    if not kendraw.is_file():
        raise SystemExit(f'no such drawing: {kendraw}')
    out_path.parent.mkdir(parents=True, exist_ok=True)
    exported = out_path.with_suffix('.pdf')
    result = draw_kendraw_file(kendraw, out=exported, backend='pdf',
                               no_update_pins=True)
    if not result.success:
        errors = result.errors or result.warnings or ['unknown']
        raise SystemExit(f'{name} drawing failed: {"; ".join(map(str, errors))}')
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise SystemExit(
            'pypdfium2 is required to rasterise the drawing PDF') from exc
    page = pdfium.PdfDocument(str(exported))[0]
    page.render(scale=width / page.get_width()).to_pil().save(out_path)
    return out_path


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.list:
        for name in sorted(discover_examples()):
            print(name)
        return 0
    try:
        parse_resolution(args.resolution)
        if args.supersample < 1 or args.supersample > 8:
            raise ValueError(f'--supersample {args.supersample} is out of range')
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    width, height = parse_resolution(args.resolution)
    examples = resolve_examples(args.examples)
    outputs = planned_outputs(args)
    if args.dry_run:
        for stem in outputs:
            print(args.out / f'{stem}.png')
        return 0

    t0 = time.monotonic()
    args.out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, path in examples:
        dest = args.out / f'{name}.png'
        print(f'rendering {name} ({width}x{height}, {args.supersample}× SS)…',
              flush=True)
        written.append(render_hero(path, dest, width, height, args.supersample))
        print(dest)

    if not args.no_section:
        for section, section_path in resolve_sections(args.section):
            dest = args.out / f'{section}_section.png'
            print(f'rendering section {section}…', flush=True)
            written.append(render_hero(
                section_path, dest, width, height, args.supersample,
                section=True))
            print(dest)

    if not args.no_drawing:
        for drawing in resolve_drawings(args.drawing):
            dest = args.out / f'{drawing}_sheet.png'
            print(f'rendering drawing {drawing}…', flush=True)
            written.append(render_drawing_sheet(drawing, dest, width))
            print(dest)

    if not args.no_fem:
        fem = maybe_fem_png(args.out)
        if fem is not None:
            written.append(fem)
            print(fem)
        else:
            print('skipping lifting_eye FEM plot '
                  '(needs fem/lifting_eye/*.e and VisIt; not cheap on gpu2)')

    elapsed = time.monotonic() - t0
    print(f'wrote {len(written)} PNG(s) in {elapsed:.1f}s → {args.out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
