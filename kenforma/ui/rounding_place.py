"""
kenforma.ui.rounding_place
==========================
What a Place-fillet / Place-chamfer gesture asked for, as a plain
record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.rounding_emit` turns it into a ``part.fillet`` /
``part.chamfer`` insertion. The viewport is an editor for the file,
so this is the payload, not a second model.

#802 wrote the named-edge path. The leftover after that: a face
right-click could Place hole, and the kernel already builds a
whole-face fillet from the face handle, but the menu had no row
that wrote that call. ``edge`` on this record is the selector —
a ``<face>.edge_<N>`` or a named face — because that is the
first positional argument ``Part.fillet`` / ``Part.chamfer``
already accept.

Private ``variant`` discriminators (full_round / faces / vertex)
stay on this UI record. They are not a public Part API and they
are not written into the save format: emit calls the shipped
``fillet_full_round`` / ``fillet_faces`` / ``chamfer_vertex``
factories with their existing positional arguments.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass

from kenforma.geometry.rounding_select import is_edge_identifier
from kenforma.geometry.vertex import is_vertex_identifier


ROUNDING_KINDS = ('fillet', 'chamfer')

#: Ordinary edge / whole-face fillet or chamfer. Empty on records
#: constructed before the Type selector existed.
VARIANT_EDGE = ''
VARIANT_FULL_ROUND = 'full_round'
VARIANT_FACES = 'faces'
VARIANT_VERTEX = 'vertex'
ROUNDING_VARIANTS = (
    VARIANT_EDGE, VARIANT_FULL_ROUND, VARIANT_FACES, VARIANT_VERTEX,
)

STALE_SOURCE = 'The file changed while this dialog was open.'
STALE_SOURCE_FIX = 'Cancel and place the fillet or chamfer again.'
STALE_DOCUMENT = 'The document this dialog opened on is no longer current.'
STALE_DOCUMENT_FIX = 'Cancel and place the fillet or chamfer again.'
STALE_SELECTION = (
    'The selection this dialog opened on is no longer current.')
STALE_SELECTION_FIX = 'Cancel and pick a named face or edge again.'

FULL_ROUND_NEEDS_FACES = (
    'Full Round needs Side 1, Center, and Side 2 as three different '
    'named faces.')
FACE_FILLET_NEEDS_SETS = (
    'Face Fillet needs two named-face sets and a positive radius.')
VERTEX_NEEDS_SELECTOR = (
    'Vertex Chamfer needs a named vertex (<face>.vertex_N) or XYZ '
    'coordinates.')
VERTEX_NEEDS_DISTANCES = (
    'Vertex Chamfer needs three positive distances.')
ROLE_NOT_A_FACE = 'That slot needs a named face, not an edge or vertex.'
ROLE_NOT_A_VERTEX = (
    'Vertex Chamfer needs a <face>.vertex_N identifier, or XYZ.')
DUPLICATE_ROLES = 'The same named face cannot fill two different roles.'
NONFINITE_MAGNITUDE = 'NaN and infinity are not valid magnitudes.'
FULL_ROUND_EXTRA_TOKEN = (
    'Each Full Round slot takes one named face; extra tokens are not written.')
MIXED_INVALID_FACES = (
    'Face Fillet needs every token to be a named face; mixed selections '
    'are not written.')
UNITS_UNRESOLVED = (
    "This file's length unit is ambiguous, so nothing was written.")
UNITS_UNRESOLVED_FIX = (
    'Use one length unit the same way the rest of the file does, then '
    'place again.')
UNITS_UNBOUND = (
    'This file does not bind a length unit the call can use.')
UNITS_UNBOUND_FIX = (
    'Import mm, inch, or meter the same way the rest of the file does, '
    'then place again.')
MAGNITUDE_NOT_WRITABLE = (
    'That magnitude is not a finite positive value the file can round-trip.')
MAGNITUDE_NOT_WRITABLE_FIX = (
    'Enter a finite value greater than zero.')

FULL_ROUND_EDIT_NOTE = (
    'This feature is a Full Round (part.fillet_full_round). '
    'This slice cannot rewrite it as an ordinary edge fillet. '
    'Close the dialog and edit the call in the file.')
FACE_FILLET_EDIT_NOTE = (
    'This feature is a Face Fillet (part.fillet_faces). '
    'This slice cannot rewrite it as an ordinary edge fillet. '
    'Close the dialog and edit the call in the file.')
VERTEX_CHAMFER_EDIT_NOTE = (
    'This feature is a Vertex Chamfer (part.chamfer_vertex). '
    'This slice cannot rewrite it as an ordinary edge chamfer. '
    'Close the dialog and edit the call in the file.')

_ADVANCED_ATTRS = (
    'fillet_full_round', 'fillet_faces', 'chamfer_vertex',
)


def _named_face_token(text) -> str:
    """A named-face identifier, or '' if the token is not one."""
    token = str(text or '').strip()
    if not token or '.' not in token:
        return ''
    if any(ch.isspace() for ch in token):
        return ''
    if is_edge_identifier(token) or is_vertex_identifier(token):
        return ''
    parts = token.split('.')
    if not parts or not all(part.isidentifier() for part in parts):
        return ''
    return token


def extra_full_round_tokens(text) -> bool:
    """True when a Full Round slot holds more than one token."""
    token = str(text or '').strip()
    if not token:
        return False
    if ',' in token:
        return True
    return len(token.split()) > 1


def _face_token_list(text) -> list[str]:
    if isinstance(text, (list, tuple)):
        tokens = []
        for item in text:
            tokens.extend(str(item or '').split(','))
        return tokens
    return str(text or '').split(',')


def parse_named_faces(text) -> tuple[str, ...]:
    """Comma-separated named faces, dropping blanks. Order is kept.

    A mix of valid faces and other tokens raises rather than silently
    dropping the rest — Face Fillet would otherwise write a truncated
    selector.
    """
    faces = []
    seen = set()
    invalid = []
    for raw in _face_token_list(text):
        token = raw.strip()
        if not token:
            continue
        face = _named_face_token(token)
        if not face:
            invalid.append(token)
            continue
        if face not in seen:
            seen.add(face)
            faces.append(face)
    if faces and invalid:
        raise ValueError(MIXED_INVALID_FACES)
    return tuple(faces)


def snapshot_host_source(parent) -> str:
    """Editor buffer on a place/edit host, or ''."""
    editor = getattr(parent, '_editor', None)
    if editor is None:
        return ''
    text = getattr(editor, 'text', None)
    if callable(text):
        return text() or ''
    return str(text or '')


def snapshot_host_token(parent):
    """Optional document generation the host stamps, or None."""
    if parent is None:
        return None
    for name in ('_document_token', '_source_generation', '_document_id'):
        value = getattr(parent, name, None)
        if value is not None:
            return value
    return None


def host_is_stale(parent, *, source_snapshot: str = '',
                  document_token=None, selection_snapshot: str = ''
                  ) -> str:
    """A readable stale-source/document/selection sentence, or ''."""
    if parent is None:
        return ''
    current = snapshot_host_source(parent)
    if source_snapshot and current != source_snapshot:
        return STALE_SOURCE
    token = snapshot_host_token(parent)
    if document_token is not None and token != document_token:
        return STALE_DOCUMENT
    ident = str(selection_snapshot or '').strip()
    if ident:
        current_sel = str(
            getattr(parent, '_selected_edge_identifier', '')
            or getattr(parent, '_selected_face_identifier', '')
            or ''
        ).strip()
        if current_sel and current_sel != ident:
            return STALE_SELECTION
    return ''


def advanced_rounding_call(source: str, feature_name: str) -> str | None:
    """Module-scope advanced factory attr that made ``feature_name``."""
    name = str(feature_name or '').strip()
    if not source or not name:
        return None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in tree.body:
        call = None
        assigned = ''
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            call = node.value
            if (len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                assigned = node.targets[0].id
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
        if call is None or not isinstance(call.func, ast.Attribute):
            continue
        attr = call.func.attr
        if attr not in _ADVANCED_ATTRS:
            continue
        named = ''
        for keyword in call.keywords:
            if keyword.arg != 'name':
                continue
            value = keyword.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                named = value.value
        if named == name or assigned == name:
            return attr
    return None


def advanced_call_from_feature(feature) -> str | None:
    """``fillet_kind`` / ``chamfer_kind`` stamp, when the node has one."""
    params = getattr(feature, 'params', None) or {}
    kind = params.get('fillet_kind')
    if kind == 'full_round':
        return 'fillet_full_round'
    if kind == 'faces':
        return 'fillet_faces'
    if params.get('chamfer_kind') == 'vertex':
        return 'chamfer_vertex'
    return None


def advanced_edit_note(attr: str) -> str:
    if attr in ('fillet_full_round', 'full_round'):
        return FULL_ROUND_EDIT_NOTE
    if attr in ('fillet_faces', 'faces'):
        return FACE_FILLET_EDIT_NOTE
    if attr in ('chamfer_vertex', 'vertex'):
        return VERTEX_CHAMFER_EDIT_NOTE
    return ''


def detect_advanced_edit(parent, edit) -> str:
    """Read-only explanation when Edit would rewrite an advanced call."""
    name = getattr(edit, 'name', '') or ''
    source = snapshot_host_source(parent)
    attr = advanced_rounding_call(source, name)
    if not attr:
        part = getattr(parent, '_last_part', None) if parent is not None else None
        feature = None
        if part is not None and name:
            getter = getattr(part, 'get_feature', None)
            if callable(getter):
                try:
                    feature = getter(name)
                except Exception:
                    feature = None
            if feature is None:
                for node in getattr(part, 'features', ()) or ():
                    if getattr(node, 'name', None) == name:
                        feature = node
                        break
        attr = advanced_call_from_feature(feature)
    return advanced_edit_note(attr or '')


@dataclass(frozen=True)
class RoundingPlacement:
    """A fillet or chamfer the user asked to write on a named
    face (whole-face) or a named edge.

    ``variant`` is a private UI discriminator. Ordinary Place
    Fillet / Chamfer leave it blank so the returned record matches
    the pre-Type-selector payload. Full Round, Face Fillet, and
    Vertex Chamfer set it; emit then writes the matching shipped
    factory rather than ``part.fillet`` / ``part.chamfer``.
    """

    kind: str
    edge: str
    magnitude: float | None = None
    name: str = ''          # blank → kernel auto-name
    tangent_chain: bool | None = None
    distance2: float | None = None
    angle: float | None = None
    flip: bool = False
    sets: tuple = ()
    radius_end: float | None = None
    variant: str = VARIANT_EDGE
    side1: str = ''
    center: str = ''
    side2: str = ''
    set1: tuple = ()
    set2: tuple = ()
    vertex: str = ''
    vertex_xyz: tuple | None = None
    distance3: float | None = None

    def __post_init__(self) -> None:
        kind = (self.kind or '').strip().lower()
        if kind not in ROUNDING_KINDS:
            raise ValueError(
                f"Unknown rounding kind {kind!r}. Use "
                f"{', '.join(ROUNDING_KINDS)}."
            )
        object.__setattr__(self, 'kind', kind)
        variant = (self.variant or '').strip().lower()
        if variant in ('edge', 'ordinary'):
            variant = VARIANT_EDGE
        if variant not in ROUNDING_VARIANTS:
            raise ValueError(
                f"Unknown rounding variant {variant!r}."
            )
        object.__setattr__(self, 'variant', variant)

        if variant == VARIANT_FULL_ROUND:
            self._init_full_round()
            return
        if variant == VARIANT_FACES:
            self._init_faces()
            return
        if variant == VARIANT_VERTEX:
            self._init_vertex()
            return
        self._init_ordinary()

    def _init_ordinary(self) -> None:
        edge = (self.edge or '').strip()
        if not edge:
            raise ValueError(
                'Place fillet / chamfer needs a named face or a '
                '<face>.edge_<N> identifier.')
        object.__setattr__(self, 'edge', edge)
        try:
            magnitude = float(self.magnitude)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Fillet / chamfer needs a positive magnitude.'
            ) from exc
        if not math.isfinite(magnitude) or magnitude <= 0.0:
            raise ValueError(
                'Fillet / chamfer needs a positive magnitude.')
        object.__setattr__(self, 'magnitude', magnitude)
        end = getattr(self, 'radius_end', None)
        if end is not None:
            try:
                end = float(end)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    'Fillet end radius needs a positive magnitude.'
                ) from exc
            if not math.isfinite(end) or end <= 0.0:
                raise ValueError(
                    'Fillet end radius needs a positive magnitude.')
            object.__setattr__(self, 'radius_end', end)

    def _init_full_round(self) -> None:
        for raw in (self.side1, self.center or self.edge, self.side2):
            if extra_full_round_tokens(raw):
                raise ValueError(FULL_ROUND_EXTRA_TOKEN)
        side1 = _named_face_token(self.side1)
        center = _named_face_token(self.center) or _named_face_token(self.edge)
        side2 = _named_face_token(self.side2)
        if not side1 or not center or not side2:
            raise ValueError(FULL_ROUND_NEEDS_FACES)
        if len({side1, center, side2}) != 3:
            raise ValueError(DUPLICATE_ROLES)
        object.__setattr__(self, 'side1', side1)
        object.__setattr__(self, 'center', center)
        object.__setattr__(self, 'side2', side2)
        object.__setattr__(self, 'edge', center)
        object.__setattr__(self, 'magnitude', None)

    def _init_faces(self) -> None:
        set1 = parse_named_faces(self.set1)
        set2 = parse_named_faces(self.set2)
        if not set1 or not set2:
            raise ValueError(FACE_FILLET_NEEDS_SETS)
        if set(set1) & set(set2):
            raise ValueError(DUPLICATE_ROLES)
        try:
            magnitude = float(self.magnitude)
        except (TypeError, ValueError) as exc:
            raise ValueError(FACE_FILLET_NEEDS_SETS) from exc
        if not math.isfinite(magnitude) or magnitude <= 0.0:
            raise ValueError(FACE_FILLET_NEEDS_SETS)
        object.__setattr__(self, 'set1', set1)
        object.__setattr__(self, 'set2', set2)
        object.__setattr__(self, 'magnitude', magnitude)
        object.__setattr__(self, 'edge', set1[0])

    def _init_vertex(self) -> None:
        vertex = str(self.vertex or '').strip()
        if vertex and not is_vertex_identifier(vertex):
            raise ValueError(ROLE_NOT_A_VERTEX)
        point = self.vertex_xyz
        if point is not None:
            try:
                coords = tuple(float(part) for part in point)
            except (TypeError, ValueError) as exc:
                raise ValueError(VERTEX_NEEDS_SELECTOR) from exc
            if len(coords) != 3 or any(
                    not math.isfinite(part) for part in coords):
                raise ValueError(VERTEX_NEEDS_SELECTOR)
            object.__setattr__(self, 'vertex_xyz', coords)
        else:
            object.__setattr__(self, 'vertex_xyz', None)
        if not vertex and self.vertex_xyz is None:
            raise ValueError(VERTEX_NEEDS_SELECTOR)
        object.__setattr__(self, 'vertex', vertex)
        object.__setattr__(self, 'edge', vertex or 'vertex')
        distances = []
        for value, label in (
                (self.magnitude, 'd1'),
                (self.distance2, 'd2'),
                (self.distance3, 'd3'),
        ):
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(VERTEX_NEEDS_DISTANCES) from exc
            if not math.isfinite(number) or number <= 0.0:
                raise ValueError(VERTEX_NEEDS_DISTANCES)
            distances.append(number)
        object.__setattr__(self, 'magnitude', distances[0])
        object.__setattr__(self, 'distance2', distances[1])
        object.__setattr__(self, 'distance3', distances[2])

    @property
    def is_edge(self) -> bool:
        """True when the selector is ``<face>.edge_<N>``."""
        return is_edge_identifier(self.edge)

    @property
    def is_whole_face(self) -> bool:
        """True when the selector is a named face, not an edge."""
        return bool(self.edge) and not self.is_edge

    @property
    def is_ordinary(self) -> bool:
        return not self.variant
