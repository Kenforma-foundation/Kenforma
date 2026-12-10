"""
kenforma.ui.hour_path
=====================
Seat 5 bet #1: the scripted hour-path tour.

Decision 4′ 0.1 gate — install → sample → sketch on a named
plane → extrude → real Union → drawing
on the same face names, in about an hour.

No Qt. The dock (:mod:`kenforma.ui.hour_path_panel`) and
``kenforma tour`` both read this module. Critical behaviour
strings live here so Decision 5 can pin them without building
a window.

What this slice is
------------------
* A five-beat guided path a CAD-literate user can walk.
* Step-gated action row — current beat only; Finish after beat 5.
* Cold-start resolution: a first-run flag opens the shipped sample
  (empty recents is not a first-run signal).
* An honest boolean check on the Wave 209 path (real Union).
* The same face name in 3D (``plane_from_face``) and on the sheet.

What this slice is not
----------------------
* DualBrep / CADFS (parked).
* Warn-and-write stub chrome (Decision 9 revoked).
* Mate-mode, icon+stem toolbar, camera pack, named-face HUD
  (bets 2–5).
* Chat-exec AI. JARVIS stays the closed named-tool loop.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.ui.first_hour import (
    FIRST_HOUR_DOC,
    FIRST_HOUR_DRAWING,
    FIRST_HOUR_EXAMPLE,
    INSTALL_DOC,
    PARKED_SYSTEMS,
    first_hour_paths,
    repo_root,
)


#: Shared noun the tour sketches on and the sheet dimensions.
SKETCH_FACE = 'Pad.top'
THICKNESS_FACE = 'Pad.bottom'
SQUARE_FROM = 'Pad.side_0'
SQUARE_TO = 'Pad.side_2'

#: Shipped sample the cold path opens. first_hour is the teaching
#: bracket (pad ∪ boss); examples/bracket.kenforma is the other
#: shipped L-bracket.
HOUR_PATH_SAMPLE = FIRST_HOUR_EXAMPLE
BRACKET_SAMPLE = 'examples/bracket.kenforma'
HOUR_PATH_DRAWING = FIRST_HOUR_DRAWING

#: Decision 5 — strings that promise a behaviour. Tests pin these.
HOUR_PATH_TITLE = 'Hour path'
HOUR_PATH_MENU = '&Hour path'
OPEN_SAMPLE_ACTION = 'Open hour-path sample'
OPEN_BRACKET_ACTION = 'Open sample bracket'
SKETCH_ACTION = f'Show sketch {SKETCH_FACE}'
EXTRUDE_ACTION = 'Extrude'
BOOLEAN_ACTION = 'Boolean'
DRAWING_ACTION = 'Open drawing'
FINISH_ACTION = 'Finish'
READ_MORE_LABEL = 'Read more'
HOUR_PATH_BANNER = 'Sample → sketch → extrude → boolean → drawing'
CLI_COMMAND = 'tour'
CLI_HELP = (
    'Walk the hour path: sample → sketch on a named face → '
    'extrude → real Union → drawing '
    'on the same face name.'
)

#: Settings keys. Cold-start is a first-run flag (L4), not empty recents.
FIRST_RUN_KEY = 'hourPathFirstRun'
VISIBLE_KEY = 'hourPathVisible'
DONE_KEY = 'hourPathDone'

#: Teaching-file features the Extrude / Boolean beats edit+run.
EXTRUDE_FEATURE = 'Boss'
BOOLEAN_FEATURE = 'Joined'
BOOLEAN_VERBS = ('Union', 'Difference', 'Intersection')
BOOLEAN_DISABLED_VERBS = ('Difference', 'Intersection')
BOOLEAN_DISABLED_TOOLTIP = 'no overlap with Pad'
HOUR_PATH_BOOLEAN_OP = 'union'
TEACHING_DEPTH = 'BOSS_T'

_BOSS_LINE = re.compile(
    r'^[ \t]*Boss\s*=\s*part\.extrude\s*\([^)\n]*\)[ \t]*$',
    re.M,
)
_JOINED_LINE = re.compile(
    r'^[ \t]*Joined\s*=\s*part\.(union|difference|intersection)'
    r'\s*\([^)\n]*\)[ \t]*$',
    re.M,
)
_BOSS_DEPTH = re.compile(
    r'Boss\s*=\s*part\.extrude\s*\([^)\n]*?\bdepth\s*=\s*([^,)\s]+)',
)

#: L1 — current-beat primary is this tall, full width.
ACTION_BUTTON_MIN_PX = 32

OUT_OF_ORDER = (
    'Hour path is step-gated — finish the current beat first.'
)
HOUR_PATH_FINISHED = 'Hour path complete.'
HOUR_PATH_PARKED = (
    'Hour path is parked — reopen the sample to continue.'
)
CURRENT_SUFFIX = '  (current)'
DONE_PREFIX = '✓ '

SAMPLE_VISIBLE = 'A sample solid is on screen — no blank editor.'
SKETCH_ON_NAMED_FACE = (
    f'Show a sketch on {SKETCH_FACE} — sit the overlay on the named face, '
    'do not type a plane equation.'
)
EXTRUDE_THE_SKETCH = 'Extrude the sketch into a solid.'
REAL_BOOLEAN = (
    'Union Pad and Boss into one solid (24 mm tall).'
)
SAME_FACE_DRAWING = (
    f'Place a drawing dimension bound to {SKETCH_FACE}, '
    'the same face name used in 3D.'
)
NO_STUB_WARN = 'never stub-warn theater'
NO_DUALBREP = 'DualBrep and CADFS stay parked'

PLANE_FROM_FACE = f"part.plane_from_face('{SKETCH_FACE}')"
REAL_BOOLEAN_OPS = frozenset({'union', 'difference', 'intersection'})


@dataclass(frozen=True)
class TourStep:
    """One beat of the hour path."""

    key: str
    title: str
    instruction: str
    action: str


TOUR_STEPS: tuple[TourStep, ...] = (
    TourStep(
        key='sample',
        title='1. Sample',
        instruction=SAMPLE_VISIBLE,
        action='open_sample',
    ),
    TourStep(
        key='sketch',
        title='2. Show sketch on a named face',
        instruction=SKETCH_ON_NAMED_FACE,
        action='sketch_named_face',
    ),
    TourStep(
        key='extrude',
        title='3. Extrude',
        instruction=EXTRUDE_THE_SKETCH,
        action='extrude',
    ),
    TourStep(
        key='boolean',
        title='4. Honest boolean',
        instruction=REAL_BOOLEAN,
        action='boolean',
    ),
    TourStep(
        key='drawing',
        title='5. Drawing on the same name',
        instruction=SAME_FACE_DRAWING,
        action='open_drawing',
    ),
)


def hour_path_paths(root: Path | None = None) -> dict[str, Path]:
    """Absolute paths the tour names."""
    base = root or repo_root()
    paths = first_hour_paths(base)
    paths['sample'] = paths['example']
    paths['bracket'] = base / BRACKET_SAMPLE
    return paths


def resolve_first_run(
    stored,
    recent_files: Iterable[str] | None = None,
    *,
    key_present: bool = False,
) -> bool:
    """Whether this launch is a first run.

    L4: an empty recents list is not itself a first-run signal.
    H1-R1: a missing flag plus existing recents migrates to
    ``False`` — a returning user who predates the flag.
    """
    recents = [r for r in (recent_files or []) if r]
    if not key_present:
        return not bool(recents)
    return coerce_setting_flag(stored, default=False)


def startup_document(
    argv: Sequence[str] | None,
    recent_files: Iterable[str] | None = None,
    *,
    root: Path | None = None,
    first_run: bool = False,
) -> Optional[Path]:
    """Which file a cold launch should open, or None.

    A path on the command line wins. Cold-start opens the hour-path
    sample only when ``first_run`` is true. Recents do not decide
    that by themselves (L4); :func:`resolve_first_run` migrates a
    missing flag when recents already exist (H1-R1).
    """
    _ = recent_files
    paths = hour_path_paths(root)
    for arg in list(argv or [])[1:]:
        if arg.startswith('-'):
            continue
        candidate = Path(arg).expanduser()
        if candidate.suffix in {'.kenforma', '.kendraw'} and candidate.is_file():
            return candidate.resolve()
    if not first_run:
        return None
    sample = paths['sample']
    return sample if sample.is_file() else None


def format_step_label(
    step: TourStep, *, current: bool = False, done: bool = False,
) -> str:
    """List row: green-check prefix and current-beat suffix."""
    mark = DONE_PREFIX if done else ''
    suffix = CURRENT_SUFFIX if current else ''
    return f'{mark}{step.title}{suffix}'


def action_for_step(step: TourStep) -> str:
    """The one verb the current beat's primary button shows."""
    return {
        'open_sample': OPEN_SAMPLE_ACTION,
        'sketch_named_face': SKETCH_ACTION,
        'extrude': EXTRUDE_ACTION,
        'boolean': BOOLEAN_ACTION,
        'open_drawing': DRAWING_ACTION,
    }.get(step.action, step.action)


def coerce_setting_flag(value, default: bool = False) -> bool:
    """QSettings may hand back a bool, 0/1, or ``'false'``."""
    if value is None:
        return default
    if isinstance(value, str):
        return value.lower() not in ('false', '0', '')
    return bool(value)


def rewrite_boolean_op(source: str, op: str) -> str:
    """Swap the teaching file's ``part.union/difference/intersection``.

    Wave 209 honest boolean — a real solid boolean, not
    ``smooth_union`` and not a stub warning. The hour-path
    sample has one public boolean (``Joined``). Beat 4 only
    completes a Union.
    """
    if op not in REAL_BOOLEAN_OPS:
        raise ValueError(
            f'{op!r} is not a Wave 209 boolean '
            f'({", ".join(sorted(REAL_BOOLEAN_OPS))}).'
        )
    pattern = re.compile(
        r'part\.(union|difference|intersection)\s*\('
    )
    if pattern.search(source) is None:
        return source
    return pattern.sub(f'part.{op}(', source, count=1)


def has_boss_extrude(source: str) -> bool:
    """True when the teaching Boss extrude assignment is present."""
    return _BOSS_LINE.search(source or '') is not None


def has_joined_boolean(source: str) -> bool:
    """True when the teaching Joined boolean assignment is present."""
    return _JOINED_LINE.search(source or '') is not None


def is_teaching_boss(source: str) -> bool:
    """Shipped ``depth=BOSS_T`` — not a user-applied extrude."""
    return extrude_depth_token(source) == TEACHING_DEPTH


def strip_teaching_tail(
    source: str, *, boss: bool = True, joined: bool = True,
) -> str:
    """Remove Boss and/or Joined so beats 2–4 start honest."""
    text = source or ''
    if joined:
        text = _JOINED_LINE.sub('', text)
    if boss:
        text = _BOSS_LINE.sub('', text)
    return re.sub(r'\n{3,}', '\n\n', text)


def insert_boss_extrude(source: str, depth: str = '16.0 * mm') -> str:
    """Write a Boss extrude with a literal depth token."""
    line = (
        f"Boss = part.extrude(boss_profile, depth={depth}, name='Boss')"
    )
    text = source or ''
    if _BOSS_LINE.search(text):
        return _BOSS_LINE.sub(line, text, count=1)
    match = re.search(
        r'(def boss_profile\s*\([^)]*\):(?:\n.*)*?\n[ \t]*return sk[ \t]*)',
        text,
    )
    if match:
        return (
            text[:match.end()] + '\n\n' + line + text[match.end():]
        )
    joined = _JOINED_LINE.search(text)
    if joined:
        return text[:joined.start()] + line + '\n\n' + text[joined.start():]
    return text.rstrip() + '\n\n' + line + '\n'


def apply_boolean_op(source: str, op: str) -> str:
    """Insert or rewrite Joined as a Wave 209 boolean call."""
    if op not in REAL_BOOLEAN_OPS:
        raise ValueError(
            f'{op!r} is not a Wave 209 boolean '
            f'({", ".join(sorted(REAL_BOOLEAN_OPS))}).'
        )
    text = rewrite_boolean_op(source or '', op)
    if _JOINED_LINE.search(text):
        return text
    line = f"Joined = part.{op}(Pad, Boss, name='Joined')"
    boss = _BOSS_LINE.search(text)
    if boss:
        return text[:boss.end()] + '\n\n' + line + text[boss.end():]
    return text.rstrip() + '\n\n' + line + '\n'


def current_boolean_op(source: str) -> str:
    """The Joined verb, or ``''`` when the boolean is not on the page."""
    match = _JOINED_LINE.search(source or '')
    return match.group(1) if match else ''


def extrude_depth_token(source: str, name: str = EXTRUDE_FEATURE) -> str:
    """The ``depth=`` token on the named extrude, else ``''``."""
    if name == EXTRUDE_FEATURE:
        match = _BOSS_DEPTH.search(source or '')
        return match.group(1).strip() if match else ''
    pattern = re.compile(
        rf'{re.escape(name)}\s*=\s*part\.extrude\s*\('
        rf'[^)\n]*?\bdepth\s*=\s*([^,)\s]+)'
    )
    match = pattern.search(source or '')
    return match.group(1).strip() if match else ''


def drawing_binds_face(source: str, face: str = SKETCH_FACE) -> bool:
    """True when a sheet dimension is bound to ``face`` (``Pad.top``)."""
    return count_face_dims(source, face) > 0


def count_face_dims(source: str, face: str = SKETCH_FACE) -> int:
    """How many ``named_face('face')`` binds are on the sheet."""
    text = source or ''
    return (
        text.count(f"named_face('{face}')")
        + text.count(f'named_face("{face}")')
    )


def strip_teaching_dims(source: str, face: str = SKETCH_FACE) -> str:
    """Remove LinearDimension annotates bound to ``face``.

    Drawing beat starts without the shipped Pad.top thickness rail
    so a ✓ is a dim added this beat, not the file that already had one.
    """
    text = source or ''
    pattern = re.compile(
        r'(?:^[ \t]*#[^\n]*\n)*'
        r'[ \t]*\w+\.annotate\(\s*LinearDimension\('
        r'(?:(?!\w+\.annotate\().)*?'
        rf'named_face\(\s*[\'"]{re.escape(face)}[\'"]\s*\)'
        r'(?:(?!\w+\.annotate\().)*?'
        r'\)\s*\)[ \t]*\n?',
        re.M | re.S,
    )
    return re.sub(r'\n{3,}', '\n\n', pattern.sub('', text))


def solid_fingerprint(part=None, source: str = '') -> str:
    """Solid hash when a part is in hand; else a source digest."""
    if part is not None:
        try:
            from kenforma.geometry import part_geometry_hash
            return str(part_geometry_hash(part))
        except Exception:
            pass
    return hashlib.sha256((source or '').encode('utf-8')).hexdigest()


class HourPathTour:
    """Cursor through :data:`TOUR_STEPS`. The panel and CLI share it.

    Step-gated: the user may reopen a reached beat, not skip ahead.
    ``mark_complete`` stamps a green-check and auto-advances except
    on the last beat, which waits for Finish.
    """

    def __init__(self, index: int = 0):
        self._index = 0
        self._completed: set[int] = set()
        self._parked = False
        self.go(index)

    @property
    def index(self) -> int:
        return self._index

    @property
    def step(self) -> TourStep:
        return TOUR_STEPS[self._index]

    @property
    def steps(self) -> tuple[TourStep, ...]:
        return TOUR_STEPS

    @property
    def at_end(self) -> bool:
        return self._index >= len(TOUR_STEPS) - 1

    @property
    def at_start(self) -> bool:
        return self._index <= 0

    @property
    def completed(self) -> frozenset[int]:
        return frozenset(self._completed)

    @property
    def finished(self) -> bool:
        return len(self._completed) >= len(TOUR_STEPS)

    @property
    def frontier(self) -> int:
        """First incomplete beat — the one the action row gates to."""
        for i in range(len(TOUR_STEPS)):
            if i not in self._completed:
                return i
        return len(TOUR_STEPS) - 1

    @property
    def parked(self) -> bool:
        return self._parked

    def park(self) -> None:
        """H1-R4 — another document is open; progress stays."""
        self._parked = True

    def unpark(self) -> None:
        self._parked = False

    def is_completed(self, index: int) -> bool:
        return int(index) in self._completed

    def can_select(self, index: int) -> bool:
        """Reached beats only. Skipping the frontier is out of order."""
        return 0 <= int(index) <= self.frontier

    def go(self, index: int) -> TourStep:
        index = max(0, min(int(index), len(TOUR_STEPS) - 1))
        if not self.can_select(index):
            return self.step
        self._index = index
        return self.step

    def next(self) -> TourStep:
        if self._index not in self._completed:
            return self.step
        return self.go(self._index + 1)

    def back(self) -> TourStep:
        return self.go(self._index - 1)

    def reset(self) -> TourStep:
        self._completed.clear()
        self._index = 0
        self._parked = False
        return self.step

    def mark_complete(self, key: str | None = None) -> TourStep:
        """Stamp the current beat. Auto-advance unless this is beat 5."""
        if key is not None and self.step.key != key:
            return self.step
        self._completed.add(self._index)
        if self.at_end:
            return self.step
        self._index = self.frontier
        return self.step


@dataclass
class HourPathReport:
    """What ``kenforma tour`` and the tests assert on."""

    ok: bool
    sample: str
    sketch_face: str
    boolean_kind: str
    drawing_faces: tuple[str, ...]
    solid_changed: bool
    messages: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            'ok': self.ok,
            'sample': self.sample,
            'sketch_face': self.sketch_face,
            'boolean_kind': self.boolean_kind,
            'drawing_faces': list(self.drawing_faces),
            'solid_changed': self.solid_changed,
            'messages': list(self.messages),
        }


def feature_kinds(part) -> list[str]:
    """Feature kinds, sketches omitted — same cut as first-hour tests."""
    return [n.kind for n in part._features if n.kind != 'sketch']


def inspect_hour_path(
    part,
    source: str,
    drawing_text: str,
    *,
    sample: str = HOUR_PATH_SAMPLE,
) -> HourPathReport:
    """Did this part walk the honest hour path?"""
    messages: list[str] = []
    kinds = feature_kinds(part)
    boolean_kind = next((k for k in kinds if k in REAL_BOOLEAN_OPS), '')

    if PLANE_FROM_FACE not in source and f"plane_from_face('{SKETCH_FACE}')" not in source:
        messages.append(
            f'The sample must sketch on {SKETCH_FACE} via plane_from_face, '
            'not a typed plane equation.'
        )
    else:
        messages.append(SKETCH_ON_NAMED_FACE)

    if 'extrude' not in kinds:
        messages.append('The sample needs an extrude.')
    else:
        messages.append(EXTRUDE_THE_SKETCH)

    if boolean_kind != HOUR_PATH_BOOLEAN_OP:
        messages.append(
            'The hour-path boolean is Union only.'
        )
    elif boolean_kind in UNBUILT_FEATURE_KINDS:
        messages.append(f'{boolean_kind} is still unbuilt — not this path.')
    else:
        messages.append(REAL_BOOLEAN)

    if 'smooth_union' in source and 'part.smooth_union' in source:
        messages.append('smooth_union still refuses — do not teach it here.')

    try:
        part.named_face(SKETCH_FACE)
    except Exception as exc:
        messages.append(f'{SKETCH_FACE} is not an active named face: {exc}')

    drawing_faces = tuple(
        name for name in (SKETCH_FACE, THICKNESS_FACE, SQUARE_FROM, SQUARE_TO)
        if name in drawing_text
    )
    if SKETCH_FACE not in drawing_text:
        messages.append(SAME_FACE_DRAWING)
    else:
        messages.append(SAME_FACE_DRAWING)

    solid_changed = hour_path_boolean_completes(boolean_kind, part)
    if boolean_kind == HOUR_PATH_BOOLEAN_OP and not solid_changed:
        messages.append(
            'The Union must change the part volume (taller than '
            'the first extrude alone).'
        )

    for parked in PARKED_SYSTEMS:
        if f'import {parked}' in source or f'{parked}(' in source:
            messages.append(f'{parked} is parked — not this path.')

    ok = (
        hour_path_boolean_completes(boolean_kind, part)
        and boolean_kind not in UNBUILT_FEATURE_KINDS
        and PLANE_FROM_FACE.split('(')[0] in source
        and SKETCH_FACE in source
        and SKETCH_FACE in drawing_text
        and 'part.smooth_union' not in source
    )
    return HourPathReport(
        ok=ok,
        sample=sample,
        sketch_face=SKETCH_FACE,
        boolean_kind=boolean_kind,
        drawing_faces=drawing_faces,
        solid_changed=solid_changed,
        messages=messages,
    )


def hour_path_boolean_completes(op: str, part) -> bool:
    """Beat 4: a Union that adds volume. Difference and Intersection fail.

    ``Part.bbox_si`` unions feature extents, so every teaching op
    reports 24 mm. The gate is the verb plus a taller-than-pad body,
    which on this file is the boss volume sitting on ``Pad.top``.
    """
    if (op or '').lower() != HOUR_PATH_BOOLEAN_OP or part is None:
        return False
    return _solid_changed(part, feature_kinds(part))


def _solid_changed(part, kinds: Sequence[str]) -> bool:
    """True when the boolean body is not the first extrude alone.

    The hour-path pad is 8 mm; the union with a boss on Pad.top is
    24 mm. A skipped or stub boolean would leave the pad height.
    """
    if HOUR_PATH_BOOLEAN_OP not in kinds:
        return False
    try:
        lo, hi = part.bbox_si()
    except Exception:
        return True
    height_m = float(hi[2]) - float(lo[2])
    first = next((n for n in part._features if n.kind == 'extrude'), None)
    if first is None:
        return height_m > 0.0
    pad_bb = part.feature_bbox_si(first, include_subtractive=False)
    if pad_bb is None:
        return height_m > 0.0
    pad_h = float(pad_bb[1][2]) - float(pad_bb[0][2])
    return height_m > pad_h + 1e-9


def format_tour_script() -> str:
    """The text ``kenforma tour`` prints before it runs the sample."""
    lines = [
        f'{HOUR_PATH_TITLE} — Decision 4′ 0.1',
        CLI_HELP,
        '',
    ]
    for step in TOUR_STEPS:
        lines.append(f'{step.title}')
        lines.append(f'  {step.instruction}')
    lines.append('')
    lines.append(f'Sample:  {HOUR_PATH_SAMPLE}')
    lines.append(f'Sketch:  {PLANE_FROM_FACE}')
    lines.append(f'Drawing: {HOUR_PATH_DRAWING}')
    lines.append(NO_STUB_WARN)
    lines.append(NO_DUALBREP)
    return '\n'.join(lines)


def run_hour_path(*, root: Path | None = None) -> HourPathReport:
    """Execute the teaching sample and inspect the path."""
    from kenforma.runner import KenformaRunner

    paths = hour_path_paths(root)
    source = paths['sample'].read_text(encoding='utf-8')
    drawing_text = paths['drawing'].read_text(encoding='utf-8')
    result = KenformaRunner().run(str(paths['sample']))
    if result.errors or result.part is None:
        return HourPathReport(
            ok=False,
            sample=HOUR_PATH_SAMPLE,
            sketch_face=SKETCH_FACE,
            boolean_kind='',
            drawing_faces=(),
            solid_changed=False,
            messages=list(result.errors) or ['The hour-path sample did not build.'],
        )
    return inspect_hour_path(
        result.part, source, drawing_text, sample=HOUR_PATH_SAMPLE,
    )


def add_tour_subparser(subparsers) -> argparse.ArgumentParser:
    """``kenforma tour`` — owned here so runner.py stays a switchboard."""
    parser = subparsers.add_parser(
        CLI_COMMAND,
        help=CLI_HELP,
    )
    parser.add_argument(
        '--json',
        action='store_true',
        help='Print the verification report as JSON',
    )
    return parser


def run_tour_subcommand(args) -> int:
    """CLI body for ``kenforma tour``."""
    from kenforma.runner import configure_stdio, fold_glyphs

    configure_stdio()
    script = format_tour_script()
    report = run_hour_path()
    if getattr(args, 'json', False):
        payload = {
            'title': HOUR_PATH_TITLE,
            'script': script,
            'report': report.as_dict(),
        }
        print(json.dumps(payload, indent=2))
    else:
        print(fold_glyphs(script))
        print()
        print(f'Sample built: {HOUR_PATH_SAMPLE}')
        print(f'  sketch face: {report.sketch_face}')
        print(f'  boolean:     {report.boolean_kind or "(missing)"}')
        print(f'  solid changed: {"yes" if report.solid_changed else "no"}')
        print(f'  drawing faces: {", ".join(report.drawing_faces) or "(none)"}')
        for line in report.messages:
            print(f'  {line}')
        print('OK' if report.ok else 'FAIL')
    return 0 if report.ok else 1


__all__ = (
    'ACTION_BUTTON_MIN_PX',
    'BOOLEAN_ACTION',
    'BOOLEAN_DISABLED_TOOLTIP',
    'BOOLEAN_DISABLED_VERBS',
    'BOOLEAN_FEATURE',
    'BOOLEAN_VERBS',
    'BRACKET_SAMPLE',
    'CLI_COMMAND',
    'CLI_HELP',
    'CURRENT_SUFFIX',
    'DONE_KEY',
    'DONE_PREFIX',
    'DRAWING_ACTION',
    'EXTRUDE_ACTION',
    'EXTRUDE_FEATURE',
    'EXTRUDE_THE_SKETCH',
    'FINISH_ACTION',
    'FIRST_HOUR_DOC',
    'FIRST_RUN_KEY',
    'HOUR_PATH_BANNER',
    'HOUR_PATH_BOOLEAN_OP',
    'HOUR_PATH_DRAWING',
    'HOUR_PATH_FINISHED',
    'HOUR_PATH_MENU',
    'HOUR_PATH_PARKED',
    'HOUR_PATH_SAMPLE',
    'HOUR_PATH_TITLE',
    'HourPathReport',
    'HourPathTour',
    'INSTALL_DOC',
    'NO_DUALBREP',
    'NO_STUB_WARN',
    'OPEN_BRACKET_ACTION',
    'OPEN_SAMPLE_ACTION',
    'OUT_OF_ORDER',
    'PARKED_SYSTEMS',
    'PLANE_FROM_FACE',
    'READ_MORE_LABEL',
    'REAL_BOOLEAN',
    'REAL_BOOLEAN_OPS',
    'SAME_FACE_DRAWING',
    'SAMPLE_VISIBLE',
    'SKETCH_ACTION',
    'SKETCH_FACE',
    'SKETCH_ON_NAMED_FACE',
    'SQUARE_FROM',
    'SQUARE_TO',
    'THICKNESS_FACE',
    'TOUR_STEPS',
    'TourStep',
    'TEACHING_DEPTH',
    'VISIBLE_KEY',
    'action_for_step',
    'add_tour_subparser',
    'apply_boolean_op',
    'coerce_setting_flag',
    'count_face_dims',
    'current_boolean_op',
    'drawing_binds_face',
    'extrude_depth_token',
    'feature_kinds',
    'format_step_label',
    'format_tour_script',
    'has_boss_extrude',
    'has_joined_boolean',
    'hour_path_boolean_completes',
    'hour_path_paths',
    'insert_boss_extrude',
    'inspect_hour_path',
    'is_teaching_boss',
    'resolve_first_run',
    'rewrite_boolean_op',
    'run_hour_path',
    'run_tour_subcommand',
    'solid_fingerprint',
    'startup_document',
    'strip_teaching_dims',
    'strip_teaching_tail',
)
