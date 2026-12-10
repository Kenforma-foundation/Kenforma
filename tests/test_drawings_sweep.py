"""
tests/test_drawings_sweep.py
============================
Every shipped .kendraw must render — to every backend — with none of its
annotations silently dropped.

The parallel to tests/test_examples_sweep.py: examples/ has had a sweep
since PR #6, drawings/ has not. drawings/*.kendraw was covered only by
the per-file tests inside tests/test_drawing_examples.py, which check
that a render succeeds and that the SVG is well-formed, non-trivial and
carries a title block. A drawing can satisfy every one of those and still
have lost half its dimensions.

The silent failure this closes
------------------------------
``Backend.render`` catches UnboundFaceError and UnknownEndpointError
per annotation, logs

    Annotation skipped — <AnnotationClass>: <why>

records the skip, and carries on. That is the right behaviour for a
renderer — one unresolvable anchor should not cost you the sheet — but
the file on disk is then missing a dimension. The drawings seat hit
this in PR #16: four autodim intents on the bracket anchor on faces
that are edge-on in the view, so they resolve to nothing, and the
renderer skipped them without the run failing.

``result.success`` used to stay True through that. It no longer does:
a skipped annotation lands in ``result.warnings`` and makes the run
unsuccessful, because a drawing missing a dimension is not a drawing.
``--strict`` / ``strict=True`` turns the skip into a raised error for
callers that want to fail at the first one. This sweep is what made
the case for both.

Nothing was watching for it. bracket.kendraw is the exception, and only
by accident: test_drawing_examples.py::TestBracketDrawing asserts the
exact number of ``linear-dimension`` and ``circular-dimension`` groups in
the SVG, so a skip there shows up as a count mismatch. coffee_mug.kendraw
had no such assertion, and neither would any .kendraw added tomorrow.

So this sweep watches both channels, for every drawing and every backend:
the log record, and the placeholder in the SVG.

What it found on its first run, and what came of it
---------------------------------------------------
coffee_mug.kendraw had been shipping a drawing with its only dimension
missing. Its LinearDimension anchored on Handle.top / Handle.bottom
centroids in a front view, and::

    UnboundFaceError: "No projected polylines for face 'Handle.bottom'
    in this view (projection='front'). Either the face is hidden from
    this camera angle, or named-face binding didn't resolve
    (see docs/phase-d2-drawings-design.md R1)."

Same class of bug as the four bracket autodim intents PR #16 could not
anchor — a face that goes edge-on in its view projects to no polylines,
so there is nothing to hang a dimension off. Worse in the mug's case:
Handle.bottom is the handle extrude's inner cap, which the union with
the mug body consumed, so it is not in the B-rep at all and no view
could ever resolve it. The drawing now measures the handle's length
(66.04 mm) between Handle.side_0 and Handle.side_2, anchored on a
bounding edge of each the way the autodim span rules do.

Both backends, because the failure modes used to differ — and
coffee_mug proved it. The PDF path did not catch those exceptions, so
the same unresolvable anchor that SVG turned into a silent skip made
the PDF render fail outright: one drawing, one root cause, two
symptoms depending on which backend you asked for. The per-annotation
catch now lives in ``Backend.render``, so both behave identically.

Marked ``occ``: rendering a .kendraw runs the part build and the HLR
pipeline, both of which need pythonocc-core.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

#: Every test here renders a real part through OCC.
pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required to render drawings')

from kenforma.drawing._runner import draw_kendraw_file     # noqa: E402


DRAWINGS_DIR = Path(__file__).parent.parent / 'drawings'

# Collected at import time so a missing or renamed drawings directory is a
# collection-time failure rather than a silently empty sweep — the same
# guard tests/test_examples_sweep.py uses.
DRAWING_FILES = sorted(
    path for path in DRAWINGS_DIR.glob('*.kendraw')
    if not path.name.startswith('.'))

#: The count at the time of writing. The sweep asserts "no fewer than
#: this", so shipping a drawing is fine and deleting one is deliberate.
#: Bumped to 3 by D5.8 (bracket_gdt.kendraw) — shipping without
#: bumping would have left the guard one drawing behind and made
#: deleting the new one silent, which is the opposite of the point.
#: Bumped to 4 by D6 (starfighter_wing.kendraw), the first two-view
#: sheet, which could not be drawn until the view frame was fixed.
#: Bumped to 5 by gusset_weldment.kendraw, the first sheet carrying a
#: weld symbol — which needed a welded part to point at, since putting
#: one on the bracket or the mug would have been a false instruction on
#: a real drawing.
#:
#: Bumped to 7 on 2026-09-09, catching up one the guard had missed:
#: `sae_manifold.kendraw` shipped without bumping it, so the sweep spent
#: a day one drawing behind and deleting the newest would have been
#: silent — the exact thing the "no fewer than this" rule is for. That
#: one and `sae_manifold_section.kendraw`, the first sheet to carry a
#: SectionView, make seven.
#:
#: Bumped to 9 by `hole_plate.kendraw` (VAS-0006-01), the first sheet
#: whose hole callouts read Part.hole wizard metadata. The eighth
#: (`starfighter_wing_detail`) had already shipped without a bump —
#: same miss this guard exists to catch.
SHIPPED_DRAWING_COUNT = 9

#: Rendered through each of these. Matches kenforma.drawing.backend._BACKENDS,
#: and tests/test_drawing_backend_registry.py fails if a backend is
#: registered without being added here.
#:
#: 'latex' joined in D5.7. It renders a .tex rather than an image, so
#: the placeholder channel below is a TeX comment rather than an XML
#: one — SKIP_MARKER_BY_BACKEND has both.
#:
#: 'dxf' joined in D6. Like PDF it is not a text format anyone greps, so
#: it is absent from SKIP_MARKER_BY_BACKEND for the same reason PDF is:
#: its skip channel is a notice drawn on the sheet, covered by
#: tests/test_drawing_backend_dxf.py.
#:
#: 'dwg' joined with the first-slice KF1DWG writer. Same skip channel
#: as DXF (drawn notice inside the wrapped entity stream), covered by
#: tests/test_drawing_backend_dwg.py.
BACKENDS = ['svg', 'pdf', 'latex', 'dxf', 'dxf2013', 'kf1dwg']

#: What svg.py logs when it drops an annotation it could not anchor.
SKIP_LOG_PREFIX = 'Annotation skipped'

#: What each *text* backend leaves in the output for the same reason.
#: SVG writes an XML comment and LaTeX a TeX one, which is the direct
#: analogue and the reason design doc D5-9 asked for it — so the third
#: backend is watched through this channel with no new machinery.
#:
#: PDF is absent on purpose rather than by omission: its marker is a
#: notice *drawn on the sheet*, which is not greppable. It is covered
#: by tests/test_drawing_backend_pdf.py::TestTheSkipNotice.
#:
#: Was `SKIP_MARKER_IN_SVG`, a bare string, when SVG was the only text
#: backend.
SKIP_MARKER_BY_BACKEND = {
    'svg':   '<!-- skipped ',
    'latex': '% skipped ',
}


# ── Known failures ────────────────────────────────────────────────────────────
#
# xfail(strict=True), used the same way tests/test_repr_coverage.py did: a
# known bug with a named owner, not a quarantine. When the anchor
# resolves these XPASS and turn into failures, and whoever fixes it has
# to come here and delete the entry. Nothing else in this repo may use
# xfail on any other basis.

# (empty at the moment — coffee_mug's entries were removed when its
# anchor was fixed. Keep the machinery: the next known-broken drawing
# gets registered here with a named cause, not quarantined.)

#: (drawing stem, backend) whose render fails outright.
KNOWN_RENDER_FAILURES: dict = {}

#: (drawing stem, backend) whose render "succeeds" with an annotation
#: silently dropped. This is the failure mode the sweep exists to catch.
KNOWN_DROPPED: dict = {}


def _params(known: dict):
    """One param per (drawing, backend), xfailed where known broken."""
    out = []
    for path in DRAWING_FILES:
        for backend in BACKENDS:
            key   = (path.stem, backend)
            marks = ([pytest.mark.xfail(strict=True, reason=known[key])]
                     if key in known else [])
            out.append(pytest.param(path, backend, marks=marks,
                                    id=f'{path.stem}-{backend}'))
    return out


def _text_backend_params(known: dict):
    """One param per (drawing, text backend) for the placeholder check.

    Was SVG-only; D5.7 added the LaTeX backend, whose ``% skipped``
    comment is the direct analogue of SVG's ``<!-- skipped -->``. PDF
    has a marker too, but it is drawn on the sheet rather than written
    as text, so it is not greppable and lives in its own test.
    """
    out = []
    for path in DRAWING_FILES:
        for backend in sorted(SKIP_MARKER_BY_BACKEND):
            key   = (path.stem, backend)
            marks = ([pytest.mark.xfail(strict=True, reason=known[key])]
                     if key in known else [])
            out.append(pytest.param(path, backend, marks=marks,
                                    id=f'{path.stem}-{backend}'))
    return out


def _render(path: Path, backend: str, tmp_path: Path, caplog):
    """Render one drawing, returning (result, output path, skip records)."""
    out = tmp_path / f'{path.stem}.{backend}'
    # propagate=True so records reach caplog's handler even if a module
    # further up has opinions about its own logger.
    with caplog.at_level(logging.WARNING, logger='kenforma'):
        result = draw_kendraw_file(path, out=out, backend=backend)
    skipped = [
        r for r in caplog.records
        if SKIP_LOG_PREFIX in r.getMessage()
    ]
    return result, out, skipped


def test_drawings_directory_is_populated():
    """Guard against a sweep that passes because it found nothing."""
    assert DRAWINGS_DIR.is_dir(), f'drawings dir missing: {DRAWINGS_DIR}'
    assert len(DRAWING_FILES) >= SHIPPED_DRAWING_COUNT, (
        f'expected at least {SHIPPED_DRAWING_COUNT} .kendraw files in '
        f'{DRAWINGS_DIR}, found {len(DRAWING_FILES)}'
    )


class TestEveryDrawingRenders:
    """Parametrized per test rather than on the class: the two checks
    fail on different (drawing, backend) pairs, so they cannot share a
    mark list."""

    @pytest.mark.parametrize('path,backend', _params(KNOWN_RENDER_FAILURES))
    def test_render_succeeds(self, path, backend, tmp_path, caplog):
        result, out, _ = _render(path, backend, tmp_path, caplog)
        assert result.success, (
            f'{path.name} → {backend} failed:\n'
            f'  errors: {result.errors}\n'
            f'  exception: {result.exception}'
        )
        assert result.errors == [], f'{path.name} → {backend}: {result.errors}'
        # success now means "rendered AND nothing skipped", so a clean
        # run carries no warnings either. Asserting both keeps the
        # check honest if the two ever drift apart.
        assert result.warnings == [], (
            f'{path.name} → {backend} rendered with warnings:\n  '
            + '\n  '.join(result.warnings)
        )
        assert out.exists(), f'{path.name} → {backend}: no output written'
        assert out.stat().st_size > 0, (
            f'{path.name} → {backend}: output is empty'
        )

    @pytest.mark.parametrize('path,backend', _params(KNOWN_DROPPED))
    def test_no_annotation_was_skipped(self, path, backend, tmp_path, caplog):
        """The point of this file.

        A skipped annotation does not fail the render, so success tells
        you nothing about whether the drawing is complete. The renderer
        says so in the log; this asserts it stayed quiet.
        """
        _, _, skipped = _render(path, backend, tmp_path, caplog)
        assert not skipped, (
            f'{path.name} → {backend} rendered "successfully" but dropped '
            f'{len(skipped)} annotation(s):\n  '
            + '\n  '.join(r.getMessage() for r in skipped)
            + '\n\nThe output on disk is missing those dimensions. Either '
              'the anchor cannot resolve (a rules/view-layer bug) or the '
              '.kendraw references a face that is edge-on in its view.'
        )


@pytest.mark.parametrize('path,backend', _text_backend_params(KNOWN_DROPPED))
def test_the_output_carries_no_skip_placeholder(path, backend, tmp_path,
                                                caplog):
    """Second channel: the marker the backend leaves in the file itself.

    Belt and braces on the log assertion — logging can be reconfigured
    out from under a test, the output on disk cannot.

    Both text backends, since D5.7: SVG writes an XML comment and LaTeX
    a TeX one, which is the direct analogue and the reason D5-9 asked
    for it. PDF is absent because its marker is drawn on the sheet
    rather than written as text; it is covered by
    tests/test_drawing_backend_pdf.py::TestTheSkipNotice.
    """
    _, out, _ = _render(path, backend, tmp_path, caplog)
    marker = SKIP_MARKER_BY_BACKEND[backend]
    text = out.read_text(encoding='utf-8')
    assert marker not in text, (
        f'{out.name} contains a skipped-annotation placeholder:\n  '
        + '\n  '.join(
            line.strip() for line in text.splitlines() if marker in line
        )
    )
