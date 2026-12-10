"""Open an XZ extrude the viewport must not draw as a box.

A 40 mm square of lines plus two circle holes is not one outline.
``load_part`` shows the Not drawn notice and the empty field, not a box.
"""

from __future__ import annotations

import sys


def build():
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm

    part = Part(
        name='undrawn_profile',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        pts = [sk.point(x * mm, y * mm) for x, y in (
            (0, 0), (40, 0), (40, 40), (0, 40))]
        for i in range(4):
            sk.line(pts[i], pts[(i + 1) % 4])
        sk.circle(sk.point(12 * mm, 12 * mm, name='h1'), 5 * mm, name='hole_a')
        sk.circle(sk.point(28 * mm, 12 * mm, name='h2'), 3 * mm, name='hole_b')
        return sk

    part.extrude(profile, depth=10 * mm, direction='+Y', name='Pad')
    return part


def main() -> int:
    try:
        from PyQt6.QtWidgets import QApplication, QLabel
    except ImportError as exc:
        print(f'PyQt6 is not importable: {exc}', file=sys.stderr)
        return 1
    from kenforma.ui.gl import configure_opengl_for_application
    from kenforma.ui.gl.viewport import KenformaGLViewport

    configure_opengl_for_application()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    part = build()
    view = KenformaGLViewport()
    view.resize(960, 640)
    view.show()
    app.processEvents()
    view.load_part(part)
    app.processEvents()
    label = view.findChild(QLabel, 'undrawnNotice')
    text = label.text() if label is not None else ''
    print(text)
    if 'sdf_box(' in (view._sdf_glsl or ''):
        print('unexpected sdf_box in the undrawn profile', file=sys.stderr)
        return 1
    if label is None or not label.isVisible():
        print('undrawn notice is not visible', file=sys.stderr)
        return 1
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
