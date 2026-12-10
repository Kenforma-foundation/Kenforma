"""
kenforma.ui.mate_chrome
=======================
Mate-mode as kinesthetic state — chrome contract, no Qt.

Seat 5 UX bet #2. Sellen / Kurtenbach / Buxton: user-maintained
(hold) feedback beats a quiet visual-only mode. A silent tint is
not enough; mate must be sticky in the hand *and* loud in chrome
so Solid / Sketch / Mate cannot be confused.

No Qt. The window paints what :func:`chrome_for` returns. Decision 5
pins the behaviour strings here so tests do not need a display.

What this slice is
------------------
* Hard latch (Ctrl+M / menu / radial) and hold-M (viewport-aimed).
* Distinct cursor + persistent mode indicator + tint.
* Named exits: Esc, Done, release hold. Leaving restores prior chrome.
* Gap scrubber along axis / face corridors (world pointer mapping,
  live gap, ghost of the moving face). Chrome does not claim
  remaining DOF — that needs the solve path.
* The existing pick-two / quick-mates / tangent mixed-pair loop —
  this module invents no solver.

What this slice is not
----------------------
* A new mate solver.
* Icon+stem toolbar, Ctrl+K / viewport S, safe camera, named-face HUD (bets 3–5).
* DualBrep / CADFS / Sync clone / sheet-metal ribbons / chat-exec AI.
"""

from __future__ import annotations

from dataclasses import dataclass

# ── Modes the user can tell apart without guessing ───────────────────────────

MODE_SOLID = 'Solid'
MODE_SKETCH = 'Sketch'
MODE_MATE = 'Mate'

INDICATOR_SOLID = 'SOLID'
INDICATOR_SKETCH = 'SKETCH'
INDICATOR_MATE = 'MATE'
#: The Drawing tab is a document view, not a third authoring mode.
#: The chip reads this while that tab is current.
INDICATOR_DRAWING = 'DRAWING'

#: Stylesheet box for the viewport mode chip. ``_paint_authoring_chrome``
#: builds the QSS from these same numbers so min-width is not a second
#: magic pad. Horizontal box = 8+8 padding + 6+6 margin + 1+1 border = 30.
CHIP_FONT_PX = 11
CHIP_PAD_V = 2
CHIP_PAD_H = 8
CHIP_MARGIN_V = 2
CHIP_MARGIN_H = 6
CHIP_BORDER_PX = 1
CHIP_RADIUS_PX = 3
#: Last-resort floor. Live metrics of DRAWING plus the box are almost
#: always larger; keep 64 so a degenerate 0-advance font still has a
#: tap target (the #3081 fixed width).
CHIP_MIN_WIDTH_FLOOR = 64

# ── How mate stays on ────────────────────────────────────────────────────────

LATCH_OFF = 'off'
LATCH_HARD = 'latch'     # Ctrl+M / menu / radial — stays until Esc / Done
LATCH_HOLD = 'hold'      # user-maintained: release the key to leave

# ── Cursor names the viewport maps onto Qt shapes ────────────────────────────
# Distinct per mode: arrow / crosshair / pointing-hand. Tint alone is
# the quiet indicator Buxton found insufficient.

CURSOR_SOLID = 'arrow'
CURSOR_SKETCH = 'cross'
CURSOR_MATE = 'pointing'

# ── Viewport frame tints (Catppuccin Mocha) ──────────────────────────────────

TINT_NONE = ''
TINT_SKETCH = '#89b4fa'     # blue — sketch-on-plane
TINT_MATE = '#cba6f7'       # mauve — mate; not the sketch blue

# ── Decision 5 — strings that promise a behaviour ────────────────────────────

STARTED = ('Mate mode: click a face on one part, then a face on another. '
           'Then scrub the gap along the corridors. Esc or Done to leave.')
HOLD_STARTED = ('Mate mode (hold): click two faces, then scrub the gap. '
                'Release the key to leave.')
STOPPED = 'Mate mode off.'
DONE_LABEL = 'Done'
#: Sketch chrome uses the same exit name as the menu and the ring.
SKETCH_DONE_LABEL = 'Exit Sketch'
COMMIT_LABEL = 'Commit'
HOLD_KEY = 'M'
HOLD_HINT = 'Hold M over the 3D view to mate; release to leave.'
LATCH_HINT = 'Ctrl+M latches mate mode. Esc or Done leaves.'
EXIT_ESC = 'Esc'
EXIT_DONE = 'Done'
EXIT_RELEASE = 'Release hold'
FOCUS_HINT = 'click the 3D view'
MATE_AGAIN = 'Mate again — Esc or Done to leave.'
MODE_HELP = (
    'Mate mode: hold M or latch with Ctrl+M, then pick two faces. '
    'A gap scrubber rides the axis and face corridors. '
    'The viewport chip reads MATE (not SKETCH, not SOLID), the cursor '
    'changes, and a mauve tint stays up until Esc, Done, or release.'
)

#: Fitts (L2): Done is a real target while latched, not a 11px caption.
DONE_MIN_PX = 32
CLUSTER_LEFT_PX = 8

# Shortcut-sheet phrases. The sheet is HTML in mainwindow; tests pin
# these words so a quiet-mode regression cannot drop the exits.
SHEET_LATCH = 'Ctrl+M'
SHEET_HOLD = 'Hold M'
#: What Ctrl+? and INSTALL.md say. The hold latches only when the
#: pointer is over the 3D view, or that view has focus. Otherwise the
#: status line says :data:`FOCUS_HINT` and mate mode stays off.
SHEET_HOLD_ACTION = (
    'Hold-to-mate while the pointer is over the 3D view, or the 3D view '
    'has focus; release leaves. Otherwise click the 3D view'
)
SHEET_EXITS = 'Esc or Done'
SHEET_MODES = 'Mate vs Sketch vs Solid'
SHEET_SNAP = 'Gap scrubber'
SHEET_CORRIDORS = 'axis and face corridors'
SHEET_COMMIT = 'Enter or Commit'


@dataclass(frozen=True)
class AuthoringChrome:
    """What the viewport should show for the current authoring mode.

    Derived, not stored: start / stop / hold / sketch-sit all call
    :func:`chrome_for` again. That is how exit cannot leave a stuck
    tint or cursor — there is no leftover snapshot to forget.
    """

    mode: str
    indicator: str
    latch: str
    cursor: str
    tint: str
    banner: str
    done_visible: bool
    hold: bool
    done_min_px: int = 0
    cluster_left: bool = False
    commit_visible: bool = False
    commit_min_px: int = 0

    @property
    def mate_active(self) -> bool:
        return self.mode == MODE_MATE


def viewport_indicator(chrome, *, drawing_tab: bool = False) -> str:
    """Chip word. The Drawing tab reads DRAWING; otherwise the mode."""
    if drawing_tab:
        return INDICATOR_DRAWING
    return chrome.indicator


def chrome_for(*, mate_latch: str = LATCH_OFF,
               sketch: bool = False,
               snapping: bool = False) -> AuthoringChrome:
    """Mate wins, then sketch, then solid.

    Mate owns the click while it is on (``_sync_sketch_draw_mode``
    already turns drawing off). The chip must agree: a sitting
    sketch plane under an active mate still reads MATE.
    """
    if mate_latch in (LATCH_HARD, LATCH_HOLD):
        hold = mate_latch == LATCH_HOLD
        return AuthoringChrome(
            mode=MODE_MATE,
            indicator=INDICATOR_MATE,
            latch=mate_latch,
            cursor=CURSOR_MATE,
            tint=TINT_MATE,
            banner=HOLD_STARTED if hold else STARTED,
            done_visible=True,
            hold=hold,
            done_min_px=DONE_MIN_PX,
            cluster_left=True,
            commit_visible=bool(snapping),
            commit_min_px=DONE_MIN_PX if snapping else 0,
        )
    if sketch:
        return AuthoringChrome(
            mode=MODE_SKETCH,
            indicator=INDICATOR_SKETCH,
            latch=LATCH_OFF,
            cursor=CURSOR_SKETCH,
            tint=TINT_SKETCH,
            banner='',
            done_visible=True,
            hold=False,
        )
    return AuthoringChrome(
        mode=MODE_SOLID,
        indicator=INDICATOR_SOLID,
        latch=LATCH_OFF,
        cursor=CURSOR_SOLID,
        tint=TINT_NONE,
        banner='',
        done_visible=False,
        hold=False,
    )


def mode_chip_labels() -> tuple[str, ...]:
    """Every word :func:`viewport_indicator` can paint on the chip."""
    samples = (
        chrome_for(),
        chrome_for(sketch=True),
        chrome_for(mate_latch=LATCH_HARD),
    )
    words: list[str] = []
    for chrome in samples:
        for drawing_tab in (False, True):
            word = viewport_indicator(chrome, drawing_tab=drawing_tab)
            if word not in words:
                words.append(word)
    return tuple(words)


def mode_chip_horizontal_box() -> int:
    """CSS-px padding + margin + border on both sides of the chip."""
    return 2 * (CHIP_PAD_H + CHIP_MARGIN_H + CHIP_BORDER_PX)


def mode_chip_min_width(max_advance: int) -> int:
    """Minimum chip width for a live ``horizontalAdvance`` of the longest label."""
    return max(CHIP_MIN_WIDTH_FLOOR, int(max_advance) + mode_chip_horizontal_box())


def mode_chip_stylesheet(fg: str, bg: str, border: str) -> str:
    """QSS for the mode chip; box numbers match :func:`mode_chip_horizontal_box`."""
    return (
        f'QLabel#authoringModeChip {{'
        f' color: {fg}; background-color: {bg};'
        f' border: {CHIP_BORDER_PX}px solid {border};'
        f' border-radius: {CHIP_RADIUS_PX}px;'
        f' font-size: {CHIP_FONT_PX}px; font-weight: bold;'
        f" font-family: 'JetBrains Mono', monospace;"
        f' padding: {CHIP_PAD_V}px {CHIP_PAD_H}px;'
        f' margin: {CHIP_MARGIN_V}px {CHIP_MARGIN_H}px; }}'
    )
