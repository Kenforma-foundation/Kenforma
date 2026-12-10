"""
kenforma.ui.edit_debug
======================
DeCAD-style prefix report after a rebuild: where the tree first
diverged, and whether the change is silent.

No Qt. Given two Parts (or one Part and the snapshot from the last
run), this returns rows, a sentence, and the marks the feature tree
paints. The window only has to show what it is handed. See
``docs/decad-edit-debug-2026-09-13.md``.

Why this exists
---------------
A parametric edit can succeed and still be wrong. The first red
feature — when there is one — is often a downstream symptom. DeCAD
(Hähnlein / Bernstein / Schulz, UIST ’24) summarised the search with
a per-operation volume difference: *V*(after(*i*) − before(*i*)).

Kenforma cannot compute that boolean on the cloud tier. It already
has two cheaper signals that answer the same question — *which
feature is worth opening*:

* ``feature_geometry_hash`` — evaluated inputs, transitive through
  sketch references. A hole that grew inside a block moves this and
  not the part AABB.
* Prefix AABB volume — union of ``feature_bbox_si`` through *i*,
  the same approximation ``bbox_si()`` uses for framing. Subtractive
  features do not shrink it.

Together: hash moved + prefix volume unchanged is a **silent
interior** change, which is the breakage Ctrl+Z cannot point at.

What it does not claim
----------------------
This is not a volume. The AABB is an over-approximation and cuts do
not reduce it. A later OCC boolean can replace the scalar; the
report shape (first divergence, increasing rows, the notice) stays.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Sequence, Tuple

# Marks the feature tree paints. First divergence is DeCAD's "start
# looking here"; silent interior is the hash-moved / AABB-still case;
# failed is the first red feature a rebuild named — often a symptom.
MARK_FIRST_DIVERGENCE = 'first_divergence'
MARK_SILENT_INTERIOR = 'silent_interior'
MARK_BOTH = 'both'
MARK_FAILED = 'failed'

# FeatureBuildError and the runner wrap the name in single quotes:
# ``'Hole': the fillet radius is larger than the face``. A traceback
# also quotes paths; those fail the identifier check below.
_QUOTED_NAME = re.compile(r"'([A-Za-z_][\w.]*)'")

# mm³ per m³ — the notice is for an author, not for SI purity.
_MM3 = 1.0e9

# Prefix volumes that differ by less than this (m³) are the same box.
# A micron on a 100 mm edge is far larger; this only collapses last-bit
# noise from the same arithmetic in a different order.
_VOLUME_EPS_M3 = 1.0e-18


@dataclass(frozen=True)
class FeaturePrefix:
    """One feature, plus the solid-so-far AABB volume at its index."""

    name: str
    kind: str
    index: int
    hash: str
    bbox_volume_m3: float
    prefix_volume_m3: float
    suppressed: bool = False


@dataclass(frozen=True)
class TreeSnapshot:
    """A feature tree at one rebuild, in build order."""

    features: Tuple[FeaturePrefix, ...]
    part_hash: str
    part_volume_m3: float


@dataclass(frozen=True)
class FeatureDelta:
    """One feature compared across two rebuilds."""

    name: str
    kind: str
    index: int
    status: str          # 'unchanged' | 'changed' | 'added' | 'removed'
    hash_changed: bool
    bbox_changed: bool
    volume_delta_m3: float
    silent_interior: bool
    increasing: bool = False


@dataclass(frozen=True)
class EditDiffReport:
    """The DeCAD chart, without the widget."""

    before: TreeSnapshot
    after: TreeSnapshot
    deltas: Tuple[FeatureDelta, ...]
    first_divergence: Optional[FeatureDelta]
    first_silent_interior: Optional[FeatureDelta]


def _aabb_volume(lo, hi) -> float:
    if lo is None or hi is None:
        return 0.0
    dx = float(hi[0]) - float(lo[0])
    dy = float(hi[1]) - float(lo[1])
    dz = float(hi[2]) - float(lo[2])
    if dx <= 0.0 or dy <= 0.0 or dz <= 0.0:
        return 0.0
    return dx * dy * dz


def _union(lo, hi, box):
    if box is None:
        return lo, hi
    blo, bhi = box
    if lo is None:
        return (tuple(blo), tuple(bhi))
    return (
        (min(lo[0], blo[0]), min(lo[1], blo[1]), min(lo[2], blo[2])),
        (max(hi[0], bhi[0]), max(hi[1], bhi[1]), max(hi[2], bhi[2])),
    )


def _feature_hashes(part) -> dict:
    try:
        from kenforma.geometry import geometry_hash_components
        return dict(geometry_hash_components(part).get('features') or {})
    except Exception:
        # A stub in a test, or a parameter the hasher cannot serialize.
        # An empty map makes every hash '' — the bbox half still works,
        # and a later real Part will fill this in. Swallowing
        # GeometryHashError here is the same refusal the hasher already
        # made; inventing a digest would hide the change.
        return {}


def _part_hash(part) -> str:
    try:
        getter = getattr(part, 'geometry_hash', None)
        if callable(getter):
            return str(getter())
        if getter:
            return str(getter)
    except Exception:
        pass
    try:
        from kenforma.geometry import part_geometry_hash
        return part_geometry_hash(part)
    except Exception:
        return ''


def _bbox_of(part, node, *, include_subtractive: bool = False):
    method = getattr(part, 'feature_bbox_si', None)
    if method is None:
        return None
    try:
        return method(node, include_subtractive=include_subtractive)
    except TypeError:
        return method(node)
    except Exception:
        return None


def snapshot_tree(part) -> Optional[TreeSnapshot]:
    """Walk ``part`` once. None if there is no part to walk.

    ``part`` is a ``Part`` or anything with ``features`` (and, for the
    bbox half, ``feature_bbox_si``). None is not an error: the first
    run, and an assembly-only result, have nothing to snapshot.
    """
    if part is None:
        return None
    nodes = list(getattr(part, 'features', None) or
                 getattr(part, '_features', None) or ())
    hashes = _feature_hashes(part)

    prefixes = []
    lo = hi = None
    for index, node in enumerate(nodes):
        name = str(getattr(node, 'name', '') or f'feature_{index}')
        kind = str(getattr(node, 'kind', '') or '')
        box = _bbox_of(part, node)
        lo, hi = _union(lo, hi, box)
        prefixes.append(FeaturePrefix(
            name=name,
            kind=kind,
            index=index,
            hash=str(hashes.get(name, '')),
            bbox_volume_m3=_aabb_volume(*(box or (None, None))),
            prefix_volume_m3=_aabb_volume(lo, hi),
            suppressed=bool(getattr(node, 'suppressed', False)),
        ))

    features = tuple(prefixes)
    part_volume = features[-1].prefix_volume_m3 if features else 0.0
    return TreeSnapshot(
        features=features,
        part_hash=_part_hash(part),
        part_volume_m3=part_volume,
    )


def _volume_changed(a: float, b: float) -> bool:
    return abs(a - b) > _VOLUME_EPS_M3


def diff_trees(before: TreeSnapshot, after: TreeSnapshot) -> EditDiffReport:
    """Compare two snapshots in after-order, then list removals.

    Features match by **name**. A rename is a remove plus an add —
    Kenforma face identifiers derive from the feature name, so a
    rename really is a different tree. Walking after-order keeps the
    first divergence on the tree the author is looking at now.
    """
    before_by_name = {row.name: row for row in before.features}
    after_names = {row.name for row in after.features}

    deltas = []
    prev_abs = 0.0
    first_divergence = None
    first_silent = None

    for row in after.features:
        prior = before_by_name.get(row.name)
        if prior is None:
            delta = FeatureDelta(
                name=row.name,
                kind=row.kind,
                index=row.index,
                status='added',
                hash_changed=True,
                bbox_changed=True,
                volume_delta_m3=row.prefix_volume_m3,
                silent_interior=False,
            )
        else:
            hash_changed = row.hash != prior.hash
            bbox_changed = _volume_changed(
                row.prefix_volume_m3, prior.prefix_volume_m3)
            silent = hash_changed and not bbox_changed
            status = 'changed' if (hash_changed or bbox_changed) else 'unchanged'
            # A suppress toggle is a real edit even when the hasher
            # already folded it in; say so if the flag moved alone.
            if (status == 'unchanged'
                    and row.suppressed != prior.suppressed):
                status = 'changed'
                hash_changed = True
                silent = not bbox_changed
            delta = FeatureDelta(
                name=row.name,
                kind=row.kind,
                index=row.index,
                status=status,
                hash_changed=hash_changed,
                bbox_changed=bbox_changed,
                volume_delta_m3=row.prefix_volume_m3 - prior.prefix_volume_m3,
                silent_interior=silent,
            )

        abs_delta = abs(delta.volume_delta_m3)
        if delta.status != 'unchanged' and abs_delta > prev_abs + _VOLUME_EPS_M3:
            delta = FeatureDelta(**{**delta.__dict__, 'increasing': True})
        if delta.status != 'unchanged':
            prev_abs = max(prev_abs, abs_delta)
            if first_divergence is None:
                first_divergence = delta
            if silent_of(delta) and first_silent is None:
                first_silent = delta
        deltas.append(delta)

    for row in before.features:
        if row.name in after_names:
            continue
        deltas.append(FeatureDelta(
            name=row.name,
            kind=row.kind,
            index=row.index,
            status='removed',
            hash_changed=True,
            bbox_changed=True,
            volume_delta_m3=-row.prefix_volume_m3,
            silent_interior=False,
        ))
        if first_divergence is None:
            first_divergence = deltas[-1]

    return EditDiffReport(
        before=before,
        after=after,
        deltas=tuple(deltas),
        first_divergence=first_divergence,
        first_silent_interior=first_silent,
    )


def silent_of(delta: FeatureDelta) -> bool:
    return bool(delta.silent_interior)


def notice(report: Optional[EditDiffReport]) -> Optional[str]:
    """The sentence to show, or None when there is nothing to say.

    None rather than an empty string so a caller cannot put a blank
    line on the status bar by forgetting to check. Unchanged rebuilds
    (F5 with no edit) stay quiet.
    """
    if report is None or report.first_divergence is None:
        return None

    first = report.first_divergence
    changed = [d for d in report.deltas if d.status != 'unchanged']
    n = len(changed)
    features = 'feature' if n == 1 else 'features'

    if first.status == 'added':
        what = f'{first.name} ({first.kind}) was added'
    elif first.status == 'removed':
        what = f'{first.name} ({first.kind}) was removed'
    elif first.silent_interior:
        what = (f'{first.name} ({first.kind}) hash moved; '
                f'prefix bbox volume unchanged (silent interior change)')
    elif first.bbox_changed:
        after_row = next(
            (r for r in report.after.features if r.name == first.name),
            None)
        before_row = next(
            (r for r in report.before.features if r.name == first.name),
            None)
        if after_row is not None and before_row is not None:
            what = (
                f'{first.name} ({first.kind}) prefix bbox volume '
                f'{before_row.prefix_volume_m3 * _MM3:.4g} → '
                f'{after_row.prefix_volume_m3 * _MM3:.4g} mm³'
            )
        else:
            what = f'{first.name} ({first.kind}) bbox volume moved'
    else:
        what = f'{first.name} ({first.kind}) changed'

    extra = ''
    silent = report.first_silent_interior
    if (silent is not None
            and silent.name != first.name
            and first.status != 'removed'):
        extra = f'; first silent interior at {silent.name}'

    return f'Edit diverged at {what}. {n} {features} changed{extra}.'


def report_rebuild(
    previous: Optional[TreeSnapshot],
    part,
) -> Tuple[Optional[EditDiffReport], Optional[TreeSnapshot]]:
    """Snapshot ``part``, diff against ``previous``, return (report, after).

    The window keeps the returned snapshot for the next run and paints
    ``row_marks(report)`` onto the feature tree. ``part`` None clears
    the memory (an assembly run, or a document that just closed) so two
    files are never compared.
    """
    after = snapshot_tree(part)
    if after is None or previous is None:
        return None, after
    return diff_trees(previous, after), after


def compare_rebuild(
    previous: Optional[TreeSnapshot],
    part,
) -> Tuple[Optional[str], Optional[TreeSnapshot]]:
    """Snapshot ``part``, diff against ``previous``, return (notice, after).

    The window keeps the returned snapshot for the next run. ``part``
    None clears the memory (an assembly run, or a document that just
    closed) so two files are never compared.
    """
    report, after = report_rebuild(previous, part)
    return notice(report), after


def chart_rows(report: EditDiffReport) -> Sequence[FeatureDelta]:
    """The rows the feature-tree decoration paints, in after-tree order.

    Includes unchanged features so the list lines up with the tree.
    Removals sit at the end — they have no row on the after tree.
    """
    return report.deltas


def row_marks(report: Optional[EditDiffReport]) -> Dict[str, str]:
    """Feature name → mark kind for the rows the tree should paint.

    Only first-divergence and first-silent-interior get a mark. A row
    that is both (a hole that grew inside an unchanged AABB) is
    ``MARK_BOTH``. Removals have no after-tree row and are omitted.
    None / a quiet report is an empty map, not None, so a caller can
    pass the result straight to ``set_edit_marks``.
    """
    marks: Dict[str, str] = {}
    if report is None:
        return marks

    first = report.first_divergence
    if first is not None and first.status != 'removed':
        marks[first.name] = MARK_FIRST_DIVERGENCE

    silent = report.first_silent_interior
    if silent is not None and silent.status != 'removed':
        if silent.name in marks:
            marks[silent.name] = MARK_BOTH
        else:
            marks[silent.name] = MARK_SILENT_INTERIOR
    return marks


def jump_target(report: Optional[EditDiffReport]) -> Optional[str]:
    """The after-tree feature a click should land on.

    First divergence is DeCAD's "start looking here". A removal has no
    row on the tree the author is looking at, so a silent-interior
    sibling is the fallback. None when there is nowhere to jump.
    """
    if report is None:
        return None
    first = report.first_divergence
    if first is not None and first.status != 'removed':
        return first.name
    silent = report.first_silent_interior
    if silent is not None and silent.status != 'removed':
        return silent.name
    return None


def known_feature_names(part=None, snapshot: Optional[TreeSnapshot] = None
                        ) -> Tuple[str, ...]:
    """Feature names a failed-run parser may jump to, in tree order.

    ``part`` is the tree on screen (the last successful run, or a
    failed run that still built a Part). ``snapshot`` is the last
    prefix-report memory. A name that appears in neither is not a
    row the author can land on.
    """
    names: list[str] = []
    seen: set[str] = set()
    for src in (
        list(getattr(part, 'features', None) or ()),
        list(getattr(snapshot, 'features', None) or ()),
    ):
        for row in src:
            name = str(getattr(row, 'name', '') or '')
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return tuple(names)


def failed_feature_name(
    errors: Optional[Sequence[str]],
    exception: Optional[str] = None,
    *,
    names: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """The first feature a failed run named, or None.

    Kenforma's run errors already go to ``ErrorPanel``. This is the
    name those strings carry — ``FeatureBuildError`` quotes it —
    filtered to ``names`` so a traceback that mentions ``Part`` or
    ``extrude`` is not a jump target. Tree order wins when two known
    names appear: the first red feature is DeCAD's symptom.
    """
    chunks = [str(e) for e in (errors or ()) if e]
    if exception:
        chunks.append(str(exception))
    text = '\n'.join(chunks)
    if not text:
        return None

    quoted = _QUOTED_NAME.findall(text)
    if names:
        known = {n: i for i, n in enumerate(names) if n}
        hits = [q for q in quoted if q in known]
        if hits:
            return min(hits, key=lambda n: (known[n], quoted.index(n)))
        earliest = None
        earliest_at = None
        for name, index in known.items():
            match = re.search(rf'\b{re.escape(name)}\b', text)
            if match is None:
                continue
            at = match.start()
            if earliest is None or at < earliest_at or (
                    at == earliest_at and index < known[earliest]):
                earliest = name
                earliest_at = at
        return earliest

    for q in quoted:
        if q.isidentifier():
            return q
    return None


def failed_notice(
    failed: Optional[str],
    report: Optional[EditDiffReport] = None,
) -> Optional[str]:
    """The sentence for a failed run, or None when there is no name.

    The failed feature is the symptom. When the last prefix report
    named a different silent-interior row, that is the DeCAD cause
    and the notice points at it. None rather than an empty string so
    a caller cannot blank the status bar by forgetting to check.
    """
    if not failed:
        return None
    extra = ''
    silent = report.first_silent_interior if report is not None else None
    if (silent is not None
            and silent.name != failed
            and silent.status != 'removed'):
        extra = f'; first silent interior at {silent.name}'
    return f'Run failed at {failed}{extra}.'


def with_failed_mark(
    marks: Optional[Mapping[str, str]],
    failed: Optional[str],
) -> Dict[str, str]:
    """Overlay ``MARK_FAILED`` on the last prefix-report marks.

    A row that already carries first-divergence / silent-interior
    keeps those glyphs; the failed mark is prepended. Empty / None
    marks and a missing name stay an empty map, not None.
    """
    out = dict(marks or {})
    if not failed:
        return out
    existing = out.get(failed)
    if existing and existing != MARK_FAILED:
        if existing.startswith(f'{MARK_FAILED}+') or existing == MARK_FAILED:
            out[failed] = existing
        else:
            out[failed] = f'{MARK_FAILED}+{existing}'
    else:
        out[failed] = MARK_FAILED
    return out


def feature_frame_si(part, name: Optional[str]):
    """The AABB to frame for ``name``, or None.

    Uses ``feature_bbox_si(..., include_subtractive=True)`` so a cut
    that failed still has a volume to look at. Sketches, unresolved
    seeds, and a missing name return None — the tree jump still
    works; the camera stays put.
    """
    if part is None or not name:
        return None
    node = None
    for feature in getattr(part, 'features', None) or ():
        if getattr(feature, 'name', None) == name:
            node = feature
            break
    if node is None:
        return None
    box = _bbox_of(part, node, include_subtractive=True)
    if box is None:
        return None
    lo, hi = box
    if lo is None or hi is None:
        return None
    try:
        return (
            (float(lo[0]), float(lo[1]), float(lo[2])),
            (float(hi[0]), float(hi[1]), float(hi[2])),
        )
    except (TypeError, ValueError, IndexError):
        return None
