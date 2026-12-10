"""
kenforma.ui.product_intersect_bodies
====================================
Ctrl+K Intersect… — spec, validation, emit.

No Qt. The dialog collects an :class:`IntersectBodiesSpec`: two or
more live body names from ``Part.named_bodies()`` (seeded from the
bodies the viewport picks lie on, in pick order) and an optional
feature name. This module runs the real ``Part.intersect`` on a copy
of the last-run part (its call-time check refuses an unknown body or
fewer than two), then writes one ``part.intersect`` line through the
existing editor undo path. An empty overlap is only known at evaluate:
the rebuild refuses it, the write rolls back, and the status bar shows
the kernel's sentence without its feature-name prefix. A name another
feature already holds is a warning, not a refusal: the kernel only
warns.
"""

from __future__ import annotations

import copy
import re
import warnings
from dataclasses import dataclass

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)


KEY_INTERSECT_BODIES = 'intersect_common'
TITLE_INTERSECT_BODIES = 'Intersect\u2026'
# No 'bod', 'sol' or 'overlap' substring anywhere in the key, title or
# keywords: every query main already answers keeps its top-1 (the
# l39_635 / l39_636 'bod' / 'body' sibling pins included). 'boolean'
# lets 'bool' / 'boolean' find it (#4636 UXC FU); it ties Hour path's
# keyword and sorts after it by title, so Hour path stays first.
INTERSECT_BODIES_KEYWORDS = ('keep common', 'common only', 'boolean')

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so its bodies are known.'
NEED_TWO_LIVE = (
    'Intersect needs two or more bodies. This part has {count}. '
    'Split it or add a separate body first.'
)
NEED_TWO = 'Tick at least two bodies to intersect.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
NO_PART = (
    'This file has no Part to intersect bodies in. '
    'Body intersects belong in the part file.'
)

FIELD_BODIES = 'bodies'
FIELD_NAME = 'name'

# The kernel prefixes refusals with the feature name ("'Keep': ...").
_KERNEL_PREFIX = re.compile(r"^'[^']*':\s*")
_EMPTY_RE = re.compile(
    r"^intersect of (.*) is empty\. The bodies do not overlap\.$")
NO_OVERLAP = ('{bodies} have no volume in common, so there is nothing '
              'to keep. Tick bodies that overlap.')


def _and_list(names) -> str:
    names = [str(n) for n in names]
    if len(names) < 2:
        return ''.join(names)
    return ', '.join(names[:-1]) + ' and ' + names[-1]


@dataclass(frozen=True)
class IntersectBodiesSpec:
    """What Intersect… will write."""

    bodies: tuple
    name: str = ''


# -- options and seed ------------------------------------------------------

def live_body_names(part) -> tuple:
    """``Part.named_bodies()`` in feature order (no OpenCASCADE)."""
    if part is None:
        return ()
    from kenforma.part.multibody import named_bodies
    try:
        return tuple(str(n) for n in named_bodies(part) if n)
    except Exception:
        return ()


def _body_for_ident(ident: str, names) -> str:
    """The listed body a picked face or edge identifier belongs to."""
    text = str(ident or '').strip()
    best = ''
    for name in names:
        if (text == name or text.startswith(name + '.')) \
                and len(name) > len(best):
            best = name
    return best


def seed_bodies(names, window) -> tuple:
    """Bodies the picks lie on, in pick order, no repeats.

    With no picked body and exactly two live bodies, both (the only
    intersect there is). Otherwise nothing is ticked.
    """
    from kenforma.ui.product_vent import selected_face_identifiers

    names = tuple(names)
    picked = []
    for ident in selected_face_identifiers(window):
        body = _body_for_ident(ident, names)
        if body and body not in picked:
            picked.append(body)
    if not picked and len(names) == 2:
        return names
    return tuple(picked)


def intersect_bodies_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return NEED_RUN
    names = live_body_names(part)
    if len(names) < 2:
        return NEED_TWO_LIVE.format(count=_count_words(len(names)))
    return ''


def _count_words(n: int) -> str:
    return 'no body' if n == 0 else 'one body' if n == 1 else f'{n} bodies'


def intersect_bodies_command_enabled(window) -> bool:
    return intersect_bodies_disabled_reason(window) == ''


# -- validation ------------------------------------------------------------

def validate_intersect_bodies_input(*, bodies=(), name: str = '',
                                    part=None) -> tuple:
    """``(spec, error, field)``. No OpenCASCADE.

    A duplicate name is a warning in ``error`` with a spec so OK stays
    enabled: ``Part.intersect`` only warns. ``field`` is empty then.
    """
    chosen = []
    for body in bodies or ():
        text = str(body or '').strip()
        if text and text not in chosen:
            chosen.append(text)
    if len(chosen) < 2:
        return None, NEED_TWO, FIELD_BODIES
    spec = IntersectBodiesSpec(bodies=tuple(chosen),
                               name=str(name or '').strip())
    return spec, duplicate_name_note(part, spec.name), ''


def duplicate_name_note(part, name: str) -> str:
    from kenforma.ui.product_name_warning import (
        duplicate_name_note as shared_note,
    )
    return shared_note(part, [name], noun='feature')


def plain_copy(exc) -> str:
    """Kernel message without the ``'<feature>': `` prefix or API names."""
    text = '' if exc is None else str(exc).strip()
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    if text == 'Part.intersect needs at least two bodies.':
        return NEED_TWO
    if text.startswith('Part.intersect: '):
        text = text[len('Part.intersect: '):]
    text = text.replace('Part.intersect', 'Intersect')
    empty = _EMPTY_RE.match(text)
    if empty:
        return NO_OVERLAP.format(bodies=_and_list(
            re.findall(r"'([^']*)'", empty.group(1))))
    return text[:1].upper() + text[1:]


def kept_bodies(names, spec) -> tuple:
    """Live bodies the intersect leaves alone."""
    used = set(spec.bodies) if spec is not None else set()
    return tuple(n for n in names if n not in used)


def preflight_intersect_bodies(part, spec) -> str:
    """Refusal from the real call on a copy, or ``''``."""
    if spec is None:
        return UNCHANGED
    if part is None:
        return NEED_RUN
    try:
        host = copy.deepcopy(part)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            host.intersect(*spec.bodies, name=spec.name or None)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED
    return overlap_refusal(host)


def overlap_refusal(host) -> str:
    """``''`` when the B-rep build of ``host`` lands, else plain copy.

    ``Part.intersect`` only checks names at call time; an empty overlap
    is found by the B-rep build. Without OCC, or when the build fails
    in a way that is not a feature refusal, this returns ``''`` and the
    window's rebuild rollback stays the backstop: this runs in a Qt slot
    on every tick, so it must not raise (#4636 QA2 FU).
    """
    try:
        from kenforma.export.step import (
            ExportUnavailableError,
            FeatureBuildError,
            FeatureEvaluator,
        )
    except ImportError:
        return ''
    try:
        FeatureEvaluator(host, posed=False).evaluate(use_cache=True)
    except ExportUnavailableError:
        return ''
    except FeatureBuildError as exc:
        return plain_copy(exc) or UNCHANGED
    except Exception:
        return ''
    return ''


# -- source ----------------------------------------------------------------

def format_intersect_bodies_call(owner: str,
                                 spec: IntersectBodiesSpec) -> str:
    args = [repr(b) for b in spec.bodies]
    if spec.name:
        args.append(f'name={spec.name!r}')
    return f'{owner}.intersect(' + ', '.join(args) + ')'


def apply_intersect_bodies(source: str, spec: IntersectBodiesSpec, *,
                           part=None, check: bool = True):
    """One intersect line after the last part statement, or a refusal."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        SourceEdit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        refusal = preflight_intersect_bodies(part, spec)
        if refusal:
            return Refusal(refusal, UNCHANGED)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART)
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)
    lines = source.splitlines()
    lines.insert(after, format_intersect_bodies_call(owner, spec))
    return SourceEdit(
        text=_join(source, lines),
        call_line=after + 1,
        summary='Intersect ' + ', '.join(spec.bodies),
        base=source,
    )


def apply_intersect_bodies_to_window(window, spec: IntersectBodiesSpec, *,
                                     check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_intersect_bodies(source, spec, part=part, check=check)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    if not callable(replace_fn) or not replace_fn(
            edit.text, label=edit.summary):
        refused = Refusal(UNCHANGED)
        _show_window_error(window, refused)
        return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        try:
            roll_back_edit(window, source, edit.text,
                           prior_dirty=prior_dirty, rebuild=True)
        except Exception:
            pass
        refused = Refusal(plain_copy(outcome.message) or UNCHANGED,
                          UNCHANGED)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_intersect_bodies(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_intersect_bodies_dialog import (
            open_intersect_bodies_dialog,
        )
        open_intersect_bodies_dialog(window)
    return _run


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL', 'FIELD_BODIES', 'FIELD_NAME',
    'INTERSECT_BODIES_KEYWORDS', 'IntersectBodiesSpec',
    'KEY_INTERSECT_BODIES', 'NEED_RUN', 'NEED_TWO', 'NEED_TWO_LIVE',
    'NO_PART', 'TITLE_INTERSECT_BODIES', 'UNCHANGED',
    'apply_intersect_bodies', 'apply_intersect_bodies_to_window',
    'bind_intersect_bodies', 'duplicate_name_note',
    'format_intersect_bodies_call', 'intersect_bodies_command_enabled',
    'intersect_bodies_disabled_reason', 'kept_bodies', 'live_body_names',
    'plain_copy', 'preflight_intersect_bodies', 'seed_bodies',
    'validate_intersect_bodies_input',
)
