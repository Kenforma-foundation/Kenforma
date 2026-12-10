"""
kenforma.ui.mate_controller
===========================
Pick a face, pick another face, choose a kind — the state machine
behind U1 item 1, as plain Python.

No Qt import. The widget renders what :meth:`MateSession.palette`
returns and calls :meth:`MateSession.pick` and :meth:`MateSession.choose`;
every decision — which picks are accepted, which mate kinds are on
offer for the picks so far, and what is refused and why — lives here so
it can be tested offscreen against the stub picker, before the GPU
seat's face-level picking exists. See
``docs/phase-u1-direct-manipulation-outline.md``.

The eleven kinds
----------------
Andrew asked for all six of the original set, and those six still sit
in the first six slots so a ring direction the hand already learned
does not move. The kernel later grew ``mate_parallel`` and
``mate_perpendicular`` (two planar faces, orientation only, no
parameter), then this seat put ``mate_tangent`` on the same list,
then ``mate_midplane`` (same-axis opposite planes), then Inside
(two-arg ``mate_hinge``). They append rather than appearing on their
own — ``PALETTE`` is a fixed tuple, and a new ``MateType`` does not
walk onto the wheel. The first ten keep their slots.

``MateType`` today is FIXED, COINCIDENT, ALIGNED, CONCENTRIC, OFFSET
(spelled ``mate_distance`` since 2026-09), ANGLE, PARALLEL,
PERPENDICULAR, TANGENT, MIDPLANE, and HINGE (labelled Inside). Tangent
is plane **+** cylinder: one ``entity`` / ``wants`` pair cannot say
that, so ``MateKind`` carries a side each (``entity_b`` / ``wants_b``).
``_availability`` matches the pair, not both picks against one kind.
Eleven no longer fits a ring (``MAX_ITEMS`` is eight); the window
already falls back to the list when a menu is the wrong shape. Five
of the original six join two entities; **fixed anchors one instance**,
so it is offered as soon as one face has been picked and it ignores
the second pick rather than pretending to use it. Midplane is two
planar faces whose *world* normals are axis-aligned and exactly
antiparallel (``±X``, ``±Y`` or ``±Z``) — instance rotation is
applied, a near-axis tilt is not snapped — **and** both parts'
local axis letters match, because the kernel ``face('±A')`` is
part-local. Same-facing pairs and a rotated pair whose local
letters differ are refused. Inside is the two-arg ``mate_hinge``
flush nest; Ctrl+K Inside Mate… adds an authored clearance.

Which entity a kind takes is not a preference: ``mate_coincident``,
``mate_distance``, ``mate_angle``, ``mate_parallel`` and
``mate_perpendicular`` take ``FaceRef`` and so are written with
``instance.face(...)``; ``mate_aligned`` and ``mate_concentric`` take
``AxisRef`` and are written with ``instance.axis(...)``. Tangent takes
both: the planar pick is a face, the cylindrical pick is an axis, and
the click order does not decide that. The radius is neither of the two
parameters the palette used to know — it comes from the *cylinder the
user picked*, whose predicted radius the kernel already has, rather
than being typed.

What this module does not do
----------------------------
It does not write text. :class:`MateRequest` is the finished decision —
kind, entities, name, and the parameter's constant — and turning that
into source lines placed beside the existing mates is the next piece.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui._inside_facing import INSIDE_NEEDS_FACING, faces_facing
from kenforma.ui.named_face_model import UNKNOWN_KIND, FaceRow
from kenforma.ui.picking import (
    FacePick,
    FaceCandidate,
    Refusal,
    SurfacePick,
    as_face_pick,
    is_face_pick,
    is_surface_pick,
)

#: Palette keys. The widget dispatches on these, never on label text —
#: same rule as ``assembly_actions``.
KIND_COINCIDENT    = 'coincident'
KIND_DISTANCE      = 'distance'
KIND_ANGLE         = 'angle'
KIND_ALIGNED       = 'aligned'
KIND_CONCENTRIC    = 'concentric'
KIND_FIXED         = 'fixed'
KIND_PARALLEL      = 'parallel'
KIND_PERPENDICULAR = 'perpendicular'
KIND_TANGENT       = 'tangent'
KIND_MIDPLANE      = 'midplane'
KIND_HINGE         = 'hinge'

#: The first six ring directions, in the order the hand already knows.
#: Parallel and perpendicular append; they do not insert.
ORIGINAL_SIX = (
    KIND_COINCIDENT, KIND_DISTANCE, KIND_ANGLE,
    KIND_ALIGNED, KIND_CONCENTRIC, KIND_FIXED,
)

#: What ``face_kind`` in ``named_face_model`` calls a face we can mate.
PLANAR      = 'planar'
CYLINDRICAL = 'cylindrical'


@dataclass(frozen=True)
class MateKind:
    """One entry of the palette, before the current picks are considered.

    ``entity`` is what the emitted call needs from each pick:
    ``'face'`` writes ``instance.face(...)``, ``'axis'`` writes
    ``instance.axis(...)``, and ``'instance'`` (fixed only) writes the
    instance itself. ``wants`` is the face kind that yields that
    entity, and ``arity`` is how many picks the call consumes.

    Tangent is the mixed pair: ``entity`` / ``wants`` describe the
    planar side and ``entity_b`` / ``wants_b`` the cylindrical side.
    Empty ``wants_b`` means both picks must match ``wants``, which is
    every other two-pick kind.
    """

    key:       str
    label:     str
    method:    str
    entity:    str
    wants:     str
    arity:     int = 2
    parameter: str = ''          # '', 'distance', 'angle' or 'radius'
    unit:      str = ''          # source spelling of the default unit
    entity_b:  str = ''          # empty → same as entity
    wants_b:   str = ''          # empty → both picks match wants


#: In palette order: the original six keep their ring directions
#: (no-parameter face mates, then parameterised, then axis, then
#: fixed). Parallel, perpendicular and tangent append so the first
#: six do not move; midplane appends after tangent so the first nine
#: do not move; Inside (two-arg ``mate_hinge``) appends after
#: midplane so the first ten do not move. Eleven dumps the mate
#: palette onto a list — ``MAX_ITEMS`` is still eight. Ctrl+K
#: Inside Mate… is the path that types an authored clearance.
PALETTE: tuple[MateKind, ...] = (
    MateKind(KIND_COINCIDENT, 'Coincident', 'mate_coincident',
             entity='face', wants=PLANAR),
    MateKind(KIND_DISTANCE, 'Distance', 'mate_distance',
             entity='face', wants=PLANAR, parameter='distance', unit='inch'),
    MateKind(KIND_ANGLE, 'Angle', 'mate_angle',
             entity='face', wants=PLANAR, parameter='angle', unit='degree'),
    MateKind(KIND_ALIGNED, 'Aligned', 'mate_aligned',
             entity='axis', wants=CYLINDRICAL),
    MateKind(KIND_CONCENTRIC, 'Concentric', 'mate_concentric',
             entity='axis', wants=CYLINDRICAL),
    MateKind(KIND_FIXED, 'Fixed', 'mate_fixed',
             entity='instance', wants='', arity=1),
    MateKind(KIND_PARALLEL, 'Parallel', 'mate_parallel',
             entity='face', wants=PLANAR),
    MateKind(KIND_PERPENDICULAR, 'Perpendicular', 'mate_perpendicular',
             entity='face', wants=PLANAR),
    MateKind(KIND_TANGENT, 'Tangent', 'mate_tangent',
             entity='face', wants=PLANAR, entity_b='axis', wants_b=CYLINDRICAL,
             parameter='radius', unit='mm'),
    MateKind(KIND_MIDPLANE, 'Midplane', 'mate_midplane',
             entity='face', wants=PLANAR),
    MateKind(KIND_HINGE, 'Inside', 'mate_hinge',
             entity='face', wants=PLANAR),
)

#: Palette refusals (rule c). Disabled tooltips, not exceptions.
MIDPLANE_NEEDS_AXIS_PAIR = (
    'Midplane works on opposite faces that face along X, Y or Z.')
MIDPLANE_NEEDS_SAME_ORIENTATION = (
    'Midplane needs opposite faces on the same part axis on both parts '
    '(both X, both Y or both Z). Pick a matching pair, such as Top and Bottom.')
MIDPLANE_TOOLTIP = 'Centres the two parts on one axis.'

#: World normals count as axis-aligned or antiparallel only within this
#: absolute tolerance. A 5° tilt is not snapped onto an axis.
_ALIGN = 1e-6

#: Canonical face names ``PartInstance.face`` has always understood.
#: Midplane is only these, and only when both picks share an axis.
_CANONICAL_FACE_AXIS = {
    '+X': 'X', '-X': 'X',
    '+Y': 'Y', '-Y': 'Y',
    '+Z': 'Z', '-Z': 'Z',
}


def _axis_from_canonical_identifier(name: str) -> Optional[str]:
    """``'+X'`` → ``'X'``. None when the name is not a canonical face."""
    return _CANONICAL_FACE_AXIS.get(name)


def _signed_axis_from_identifier(name: str) -> Optional[tuple[str, str]]:
    """``'+X'`` → ``('+', 'X')``. None when the name is not canonical."""
    axis = _CANONICAL_FACE_AXIS.get(name)
    if axis is None:
        return None
    return name[0], axis


def _unit3(normal) -> Optional[tuple[float, float, float]]:
    """Unit vector, or None when *normal* has no direction."""
    if normal is None:
        return None
    try:
        x, y, z = float(normal[0]), float(normal[1]), float(normal[2])
    except (TypeError, ValueError, IndexError):
        return None
    mag = math.sqrt(x * x + y * y + z * z)
    if mag <= 0.0 or not math.isfinite(mag):
        return None
    return (x / mag, y / mag, z / mag)


def _dot3(a: tuple[float, float, float],
          b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _is_axis_aligned(normal: tuple[float, float, float]) -> bool:
    """True when *normal* is ``±e_i`` within :data:`_ALIGN`. No snap."""
    ax, ay, az = abs(normal[0]), abs(normal[1]), abs(normal[2])
    if abs(max(ax, ay, az) - 1.0) > _ALIGN:
        return False
    near_zero = (ax <= _ALIGN) + (ay <= _ALIGN) + (az <= _ALIGN)
    return near_zero == 2


def _signed_axis_from_normal(normal) -> Optional[tuple[str, str]]:
    """``('+', 'Z')`` when *normal* is already ``±e_i`` within 1e-6."""
    unit = _unit3(normal)
    if unit is None or not _is_axis_aligned(unit):
        return None
    axis, value = max(
        (('X', unit[0]), ('Y', unit[1]), ('Z', unit[2])),
        key=lambda item: abs(item[1]),
    )
    return ('+' if value > 0.0 else '-'), axis

_BY_KEY: dict[str, MateKind] = {k.key: k for k in PALETTE}


# ── What counts as a pick ─────────────────────────────────────────────────────
#
# Structural, not isinstance. ``kenforma.gpu.face_pick`` defines its own
# ``FacePick`` with these exact two fields — deliberately, because it was
# written before ``kenforma/ui/picking.py`` existed and its docstring says
# to become an import once that landed. It has landed, and until the swap
# happens the viewport emits a class that is not this module's, so an
# isinstance test refuses every real click with "FacePick is not a pick".
#
# Duck typing costs nothing here and survives the swap either way: the
# payload's shape is the contract, not its identity.

# Shape checks and the payload dispatch live in kenforma.ui.picking now:
# mate mode and the identifier inspector (U1 item 2) both take clicks,
# and two ideas of what a pick is would be the same class of bug the
# duplicated FacePick already cost this feature a day for. Kept as names
# here because that is where they were read from.
_is_face_pick = is_face_pick
_is_surface_pick = is_surface_pick


# ── One accepted pick ─────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Selection:
    """A face the user has clicked and the session has accepted."""

    instance_name: str
    identifier:    str
    row:           Optional[FaceRow] = None

    @property
    def kind(self) -> str:
        """``'planar'``, ``'cylindrical'``, another label, or ``—``."""
        return self.row.kind if self.row is not None else UNKNOWN_KIND

    @property
    def label(self) -> str:
        return f'{self.instance_name}.{self.identifier}'


@dataclass(frozen=True)
class PaletteEntry:
    """One mate kind as the palette should draw it *now*."""

    key:       str
    label:     str
    enabled:   bool
    tooltip:   str = ''
    parameter: str = ''


@dataclass(frozen=True)
class MateRequest:
    """The finished decision, ready to be written as source text.

    ``entity_b`` is None for a fixed mate. ``constant_name`` and
    ``constant_value`` are empty unless the kind takes a parameter, in
    which case the value goes into a named constant at the top of the
    file and the call site refers to it by name — never a literal at
    the call site, so the next edit is a number in one place.

    ``entity`` is what the first argument is written as. ``entity_b_kind``
    is what the second is written as when the two sides differ —
    Tangent writes ``.face(...)`` then ``.axis(...)``. Empty means both
    sides use ``entity``.
    """

    kind:           str
    method:         str
    entity:         str
    entity_a:       Selection
    entity_b:       Optional[Selection] = None
    name:           str = ''
    constant_name:  str = ''
    constant_value: str = ''
    entity_b_kind:  str = ''

    def entity_kind(self, which: str = 'a') -> str:
        """``'face'``, ``'axis'`` or ``'instance'`` for one side."""
        if which == 'b' and self.entity_b_kind:
            return self.entity_b_kind
        return self.entity


# ── Naming ────────────────────────────────────────────────────────────────────

def _identifier(text: str, fallback: str) -> str:
    """``text`` reduced to something usable as a Python identifier."""
    cleaned = re.sub(r'\W+', '_', str(text or '')).strip('_')
    if not cleaned or cleaned[0].isdigit():
        cleaned = f'{fallback}_{cleaned}'.strip('_')
    return cleaned or fallback


def default_mate_name(kind: str, a: Selection, b: Optional[Selection],
                      existing: Sequence[str] = ()) -> str:
    """A first suggestion for the mate's ``name=``, unique in ``existing``.

    Named after the instances it joins, because that is what the author
    reads in a solver diagnostic; the kind is already in the call.
    """
    if b is None or kind == KIND_FIXED:
        base = f'{_identifier(a.instance_name, "instance")}_fixed'
    else:
        base = (f'{_identifier(a.instance_name, "a")}_'
                f'{_identifier(b.instance_name, "b")}')
    return _unique(base, existing)


def default_constant_name(kind: str, existing: Sequence[str] = ()) -> str:
    """A first suggestion for the parameter's constant, unique in ``existing``."""
    if kind == KIND_ANGLE:
        base = 'MATE_ANGLE'
    elif kind == KIND_TANGENT:
        base = 'RADIUS'
    else:
        base = 'GAP'
    return _unique(base, existing)


#: Millimetres in one named length unit. Used only to spell the
#: cylinder's predicted radius the way the assembly file already talks.
_MM_PER_UNIT = {
    'mm': 1.0,
    'cm': 10.0,
    'm': 1000.0,
    'inch': 25.4,
    'in': 25.4,
}


def _length_literal(radius_mm: float, unit: str) -> str:
    """``0.25 * inch`` from a predicted radius in millimetres."""
    from kenforma.ui.dimension_drag import format_magnitude
    per = _MM_PER_UNIT.get(unit, 1.0)
    return f'{format_magnitude(float(radius_mm) / per)} * {unit}'


def _unique(base: str, existing: Sequence[str]) -> str:
    taken = set(existing or ())
    if base not in taken:
        return base
    n = 2
    while f'{base}_{n}' in taken:
        n += 1
    return f'{base}_{n}'


# ── The session ───────────────────────────────────────────────────────────────

class MateSession:
    """Two clicks and a palette choice, with the refusals in between.

    ``face_lookup(instance_name, identifier) -> FaceRow | None`` is how
    the session checks a pick against the running assembly: a face that
    is not there, or is there but not ACTIVE, is refused with the
    reason rather than accepted and emitted as a call that will not
    build. Without a lookup the session accepts any named identifier
    and the palette says the kind is unknown — that is the stub-picker
    path, not a production one.
    """

    def __init__(self, *, face_lookup=None,
                 candidates: Sequence[FaceCandidate] = ()):
        self._lookup = face_lookup
        self._candidates: list[FaceCandidate] = list(candidates)
        self._picks: list[Selection] = []

    # ── State ─────────────────────────────────────────────────────────────────

    @property
    def picks(self) -> list[Selection]:
        return list(self._picks)

    @property
    def state(self) -> str:
        """``'empty'``, ``'one'`` or ``'ready'``."""
        return ('empty', 'one', 'ready')[min(len(self._picks), 2)]

    def reset(self) -> None:
        """Forget the picks. The candidate list and lookup survive."""
        self._picks = []

    def set_candidates(self, candidates: Sequence[FaceCandidate]) -> None:
        """Replace the faces a :class:`SurfacePick` resolves against.

        The widget calls this after every run: the candidates are built
        from the assembly that is loaded, and a stale list would resolve
        a click to a face the current model no longer has.
        """
        self._candidates = list(candidates)

    def prompt(self) -> str:
        """One line telling the user what the next click does."""
        if not self._picks:
            return 'Click the first face to mate.'
        if len(self._picks) == 1:
            return (f'{self._picks[0].label} selected — click the second '
                    f'face, or choose Fixed to anchor it.')
        return (f'{self._picks[0].label} and {self._picks[1].label} '
                f'selected — choose a mate kind.')

    # ── Picking ───────────────────────────────────────────────────────────────

    def pick(self, payload) -> Optional[Refusal]:
        """Accept one click. Returns None on success, else why not.

        A refusal never changes the session: the picks already made
        stay, so a mis-click costs one message and not the selection.
        """
        from kenforma.ui.named_face_hud import MATE_UNNAMED_BECAUSE

        payload = as_face_pick(
            payload, self._candidates,
            unnamed_because=MATE_UNNAMED_BECAUSE)
        if isinstance(payload, Refusal):
            return payload

        row = self._row_for(payload)
        if isinstance(row, Refusal):
            return row

        selection = Selection(payload.instance_name,
                              payload.face_identifier, row)

        # A third click starts a new pair rather than rolling the old
        # one forward: the pair on screen is then always the pair the
        # last two clicks made, which is the behaviour that needs no
        # explaining. Flagged for Andrew as the simplest choice.
        if len(self._picks) >= 2:
            self._picks = []

        if self._picks:
            first = self._picks[0]
            if first.instance_name == selection.instance_name:
                return Refusal(
                    f'Both faces are on {first.instance_name}.',
                    'A mate joins two instances; click a face on a '
                    'different one.')

        self._picks.append(selection)
        return None

    def _row_for(self, pick: FacePick):
        """The ``FaceRow`` for a pick, or a Refusal, or None when unchecked."""
        if self._lookup is None:
            return None
        try:
            row = self._lookup(pick.instance_name, pick.face_identifier)
        except Exception as exc:                  # pragma: no cover - defensive
            return Refusal(
                f'Could not look up {pick.face_identifier} on '
                f'{pick.instance_name}: {exc}',
                'Run again (F5) and try the click once more.')

        if row is None:
            if _axis_from_canonical_identifier(pick.face_identifier) is not None:
                return FaceRow(pick.face_identifier, kind=PLANAR)
            return Refusal(
                f'{pick.instance_name} has no named face '
                f'{pick.face_identifier}.',
                'The Named faces panel lists the identifiers this part '
                'has now.')

        if not row.is_active:
            return Refusal(
                f'{pick.face_identifier} is {row.status}, not active.',
                'A later feature changed that face, so a mate to it would '
                'not build. Name a face on the finished shape instead.')

        return row

    # ── The palette ───────────────────────────────────────────────────────────

    def palette(self) -> list[PaletteEntry]:
        """Every kind, in a fixed order, with why the dead ones are dead.

        All eleven are always listed. A kind that does not fit the
        current picks is disabled with a tooltip saying what it wants,
        rather than vanishing and leaving the user hunting for it.
        """
        return [self._entry(kind) for kind in PALETTE]

    def _entry(self, kind: MateKind) -> PaletteEntry:
        enabled, tooltip = self._availability(kind)
        return PaletteEntry(key=kind.key, label=kind.label, enabled=enabled,
                            tooltip=tooltip, parameter=kind.parameter)

    def _availability(self, kind: MateKind) -> tuple[bool, str]:
        if kind.arity == 1:
            if not self._picks:
                return False, 'Click a face on the instance to anchor.'
            return True, (f'Anchor {self._picks[0].instance_name} at the '
                          f'assembly origin. Uses the first pick only.')

        if len(self._picks) < 2:
            return False, 'Needs two faces, on two different instances.'

        if kind.key == KIND_MIDPLANE:
            return self._midplane_availability()

        if kind.wants_b:
            return self._mixed_availability(kind)

        wrong = [p for p in self._picks
                 if p.kind not in (kind.wants, UNKNOWN_KIND)]
        if wrong:
            names = ', '.join(f'{p.label} is {p.kind}' for p in wrong)
            return False, f'Needs two {kind.wants} faces — {names}.'

        unknown = [p for p in self._picks if p.kind == UNKNOWN_KIND]
        if unknown:
            names = ', '.join(p.label for p in unknown)
            return True, (f'The kernel could not predict the surface kind '
                          f'of {names}, so this may be rejected when the '
                          f'file runs.')

        if kind.key == KIND_HINGE:
            n0 = self._world_unit_normal(self._picks[0])
            n1 = self._world_unit_normal(self._picks[1])
            if n0 is not None and n1 is not None and not faces_facing(n0, n1):
                return False, INSIDE_NEEDS_FACING

        if kind.parameter:
            return True, f'Writes the {kind.parameter} as a named constant.'
        return True, ''

    def _mixed_availability(self, kind: MateKind) -> tuple[bool, str]:
        """Plane+cylinder (Tangent): one of each, click order free."""
        wanted = (kind.wants, kind.wants_b)
        known = [p for p in self._picks if p.kind != UNKNOWN_KIND]
        unknown = [p for p in self._picks if p.kind == UNKNOWN_KIND]
        if any(p.kind not in (*wanted, UNKNOWN_KIND) for p in self._picks):
            names = ', '.join(f'{p.label} is {p.kind}' for p in self._picks)
            return False, (f'Needs one {kind.wants} face and one '
                           f'{kind.wants_b} face — {names}.')
        if len(known) == 2 and known[0].kind == known[1].kind:
            names = ', '.join(f'{p.label} is {p.kind}' for p in known)
            return False, (f'Needs one {kind.wants} face and one '
                           f'{kind.wants_b} face — {names}.')
        if unknown:
            names = ', '.join(p.label for p in unknown)
            return True, (f'The kernel could not predict the surface kind '
                          f'of {names}, so this may be rejected when the '
                          f'file runs.')
        return True, 'Writes the radius from the cylinder as a named constant.'

    def _world_unit_normal(self, pick: Selection
                           ) -> Optional[tuple[float, float, float]]:
        """World outward unit normal of *pick*. No axis snap.

        A ``FaceRow.normal`` is already world (instance rotation applied
        at lookup). Canonical identifiers without a row stand in as
        identity-frame ``±e_i`` so stub picks still work.
        """
        row = pick.row
        normal = getattr(row, 'normal', None) if row is not None else None
        if normal is not None:
            return _unit3(normal)
        signed = _signed_axis_from_identifier(pick.identifier)
        if signed is None:
            return None
        sign, axis = signed
        value = 1.0 if sign == '+' else -1.0
        return {
            'X': (value, 0.0, 0.0),
            'Y': (0.0, value, 0.0),
            'Z': (0.0, 0.0, value),
        }[axis]

    def _local_unit_normal(self, pick: Selection
                           ) -> Optional[tuple[float, float, float]]:
        """Part-local outward unit normal of *pick*.

        ``FaceRow.normal_local`` is ``Rᵀ · world``. Canonical
        identifiers without a local normal stand in as identity-frame
        ``±e_i``. Stub rows that only carry a world normal are treated
        as unrotated (local = world).
        """
        row = pick.row
        local = getattr(row, 'normal_local', None) if row is not None else None
        if local is not None:
            return _unit3(local)
        signed = _signed_axis_from_identifier(pick.identifier)
        if signed is not None:
            sign, axis = signed
            value = 1.0 if sign == '+' else -1.0
            return {
                'X': (value, 0.0, 0.0),
                'Y': (0.0, value, 0.0),
                'Z': (0.0, 0.0, value),
            }[axis]
        return self._world_unit_normal(pick)

    def _canonical_face_name(self, pick: Selection) -> Optional[str]:
        """``'+Z'`` from the pick's *local* normal. Kernel ``face`` is local."""
        signed = _signed_axis_from_normal(self._local_unit_normal(pick))
        if signed is None:
            return None
        return f'{signed[0]}{signed[1]}'

    def _as_canonical_selection(self, pick: Selection) -> Optional[Selection]:
        """Name the kernel's part-local canonical face of this pick."""
        name = self._canonical_face_name(pick)
        if name is None:
            return None
        return Selection(pick.instance_name, name, FaceRow(name, kind=PLANAR))

    def _midplane_availability(self) -> tuple[bool, str]:
        """World antiparallel ±e_i, and both parts share a local axis letter."""
        if len(self._picks) < 2:
            return False, MIDPLANE_NEEDS_AXIS_PAIR
        n0 = self._world_unit_normal(self._picks[0])
        n1 = self._world_unit_normal(self._picks[1])
        if not (n0 is not None and n1 is not None
                and _is_axis_aligned(n0) and _is_axis_aligned(n1)
                and abs(_dot3(n0, n1) + 1.0) <= _ALIGN):
            return False, MIDPLANE_NEEDS_AXIS_PAIR
        s0 = _signed_axis_from_normal(self._local_unit_normal(self._picks[0]))
        s1 = _signed_axis_from_normal(self._local_unit_normal(self._picks[1]))
        if s0 is None or s1 is None or s0[1] != s1[1]:
            return False, MIDPLANE_NEEDS_SAME_ORIENTATION
        return True, MIDPLANE_TOOLTIP

    def _sides_for(self, kind: MateKind) -> tuple[Selection, Optional[Selection]]:
        """Assign picks to the call's arguments.

        Same-kind mates keep click order. Tangent puts the planar pick
        in ``face`` and the cylindrical pick in ``axis`` regardless of
        which was clicked first. Two unknown kinds keep click order —
        first is the face, second the axis — because there is nothing
        else to go on.
        """
        a = self._picks[0]
        if kind.arity == 1:
            return a, None
        b = self._picks[1]
        if not kind.wants_b:
            return a, b
        if a.kind == UNKNOWN_KIND and b.kind == UNKNOWN_KIND:
            return a, b
        if a.kind == kind.wants_b or b.kind == kind.wants:
            return b, a
        return a, b

    def _cylinder_radius_mm(self) -> Optional[float]:
        """Predicted radius of the cylindrical pick, or None."""
        for pick in self._picks:
            if pick.kind != CYLINDRICAL:
                continue
            row = pick.row
            if row is None:
                continue
            radius = getattr(row, 'radius_mm', None)
            if radius is not None and float(radius) > 0.0:
                return float(radius)
        return None

    # ── Choosing ──────────────────────────────────────────────────────────────

    def choose(self, key: str, *, name: str = '', value: str = '',
               constant_name: str = '',
               existing_names: Sequence[str] = (),
               existing_constants: Sequence[str] = (),
               length_unit: str = '') -> MateRequest | Refusal:
        """Turn the picks plus a palette key into a :class:`MateRequest`.

        ``value`` is the parameter's source spelling — ``'0.25 * inch'``,
        ``'90 * degree'`` — for the kinds that take one. It becomes
        the named constant's value; nothing is parsed here, because the
        file is the source of truth and the runner is what evaluates it.

        Tangent fills ``value`` from the picked cylinder when the
        caller leaves it empty. ``length_unit`` is the assembly file's
        length unit so the constant is spelled the way the file already
        talks; it does not invent a unit the file has not imported.
        """
        kind = _BY_KEY.get(key)
        if kind is None:
            return Refusal(f'{key!r} is not a mate kind.',
                           f'Expected one of: {", ".join(_BY_KEY)}.')

        enabled, tooltip = self._availability(kind)
        if not enabled:
            return Refusal(f'{kind.label} is not available yet.', tooltip)

        a, b = self._sides_for(kind)
        if kind.key == KIND_MIDPLANE and b is not None:
            a = self._as_canonical_selection(a)
            b = self._as_canonical_selection(b)
            if a is None or b is None:
                return Refusal(f'{kind.label} is not available yet.',
                               MIDPLANE_NEEDS_SAME_ORIENTATION)

        const_name = const_value = ''
        if kind.parameter:
            const_value = str(value).strip()
            if not const_value and kind.key == KIND_TANGENT:
                radius_mm = self._cylinder_radius_mm()
                if radius_mm is not None:
                    unit = length_unit or kind.unit or 'mm'
                    const_value = _length_literal(radius_mm, unit)
            if not const_value:
                if kind.key == KIND_TANGENT:
                    return Refusal(
                        'A tangent mate needs the cylinder\'s radius.',
                        'The kernel could not predict it from the picked '
                        'wall. Name a circular face, or type one — for '
                        f'example 5 * {kind.unit}.')
                return Refusal(
                    f'A {kind.label.lower()} mate needs a {kind.parameter}.',
                    f'Type one — for example 0.25 * {kind.unit}.')
            const_name = (_identifier(constant_name, 'GAP') if constant_name
                          else default_constant_name(kind.key,
                                                     existing_constants))

        return MateRequest(
            kind           = kind.key,
            method         = kind.method,
            entity         = kind.entity,
            entity_a       = a,
            entity_b       = b,
            name           = (_identifier(name, 'mate') if name
                              else default_mate_name(kind.key, a, b,
                                                     existing_names)),
            constant_name  = const_name,
            constant_value = const_value,
            entity_b_kind  = kind.entity_b,
        )
