"""
kenforma.part
=============
The Part class — top-level container for the feature tree.

A Part holds:
- A unit system (ambient units for this file)
- A material declaration
- An ordered feature tree (sketches + solid features)
- Reference geometry (origin planes, axes)

The feature tree is the program. Executing it top-to-bottom
builds the 3D geometry through a sequence of operations.

Usage (matches the .kenforma file template)
-------------------------------------------
    from kenforma.part import Part
    from kenforma.units import UnitSystem, inch, degree
    from kenforma.color import ColorRegistry

    units = UnitSystem(length=inch, angle=degree)
    part  = Part(units=units)

    # The @part.sketch decorator creates named sketch functions
    @part.sketch(part.XY_plane)
    def bracket_profile(sk):
        A  = sk.point(0.0, 0.0, name='A')
        B  = sk.point(6.0, 0.0, name='B')
        C  = sk.point(6.0, 4.0, name='C')
        D  = sk.point(0.0, 4.0, name='D')
        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(B, C, name='L2')
        L3 = sk.line(C, D, name='L3')
        L4 = sk.line(D, A, name='L4')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.vertical(L2),
            sk.length(L1) == 6.0,
            sk.length(L2) == 4.0,
        )
        return sk

    # Feature commands on sketches
    Boss1 = part.extrude(bracket_profile, depth=2.0)

    # Rigid placement of the finished solid (not a feature)
    part.set_pose(12.0 * inch, 0.0 * inch, 0.0 * inch, rz=15 * degree)
"""

from __future__ import annotations

import math
import os
import time
import copy
import weakref
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional, Union

from kenforma.part._cut_extrude import (
    CUT_EXTRUDE_DRAFT_COLLAPSE,
    CUT_EXTRUDE_DRAFT_DIR,
    CUT_EXTRUDE_DRAFT_GE_90,
    CUT_EXTRUDE_MULTI_LOOP,
    CUT_EXTRUDE_OPEN_WITHOUT_THIN,
    CUT_EXTRUDE_THIN_DIR,
    CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED,
    CUT_EXTRUDE_THIN_GE_HALF_WIDTH,
    CUT_EXTRUDE_THIN_NONPOSITIVE,
    CUT_EXTRUDE_THIN_WITH_UP_TO,
)
from kenforma.part.feature_names import (
    AmbiguousFeatureName,
    DUPLICATE_FEATURE_NAME_SENTENCE,
    DuplicateFeatureNameWarning,
    FeatureNameError,
    OccurrenceFeatureIndex,
    ambiguous_name_message,
    consume_auto_name,
    next_auto_name,
    warn_duplicate_feature_name,
)

import pint

from kenforma.color import ColorRegistry, Palette
from kenforma.part.active import (
    NoActiveSolid,
    active_feature_nodes,
    force_full_registry_rebuild_enabled,
    in_source_run,
    note_dirty_part,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, Q_, meter, inch, degree


# ── Material ──────────────────────────────────────────────────────────────────

@dataclass
class Material:
    """
    PBR material definition for viewport rendering.

    Parameters drive the Cook-Torrance BRDF in the viewport renderer.
    Also used for mass calculations if density is provided.

    color_hue: Oklch hue angle (0–360°). When set, overrides albedo
    for viewport rendering using the perceptually uniform Oklch palette
    (L=0.68, C=0.12). Set automatically by Part() if not specified.
    The user can override it in the .kenforma file by passing
    color_hue=NNN to Part() or Material().
    """
    name:      str
    albedo:    tuple[float, float, float] = (0.91, 0.92, 0.92)  # RGB [0,1]
    metallic:  float = 0.95   # 0 = dielectric, 1 = metal
    roughness: float = 0.40   # 0 = mirror, 1 = fully diffuse
    ior:       float = 1.44   # index of refraction
    clearcoat: float = 0.0    # anodized/coated layer intensity
    density:   Optional[float] = None  # kg/m³, for mass calculations
    color_hue: Optional[float] = None  # Oklch hue override (0–360°)

    @classmethod
    def default(cls) -> 'Material':
        """Default material — aluminum 6061-T6."""
        return cls.aluminum()

    @classmethod
    def aluminum(cls, anodize: bool = False,
                 anodize_color: tuple = (0.1, 0.2, 0.8)) -> 'Material':
        albedo = anodize_color if anodize else (0.91, 0.92, 0.92)
        return cls(
            name='Aluminum 6061-T6',
            albedo=albedo,
            metallic=0.95,
            roughness=0.40,
            ior=1.44,
            clearcoat=0.8 if anodize else 0.0,
            density=2700.0,
        )

    @classmethod
    def steel(cls) -> 'Material':
        return cls(
            name='Steel 4130',
            albedo=(0.70, 0.70, 0.72),
            metallic=0.98,
            roughness=0.55,
            ior=2.50,
            density=7850.0,
        )

    @classmethod
    def titanium(cls) -> 'Material':
        return cls(
            name='Ti-6Al-4V',
            albedo=(0.76, 0.73, 0.69),
            metallic=0.95,
            roughness=0.45,
            ior=2.16,
            density=4430.0,
        )

    @classmethod
    def inconel(cls) -> 'Material':
        return cls(
            name='Inconel 718',
            albedo=(0.72, 0.70, 0.68),
            metallic=0.95,
            roughness=0.35,
            ior=2.40,
            density=8190.0,
        )

    @classmethod
    def carbon_fiber(cls) -> 'Material':
        return cls(
            name='CFRP',
            albedo=(0.08, 0.08, 0.09),
            metallic=0.0,
            roughness=0.30,
            ior=1.55,
            clearcoat=0.6,
            density=1600.0,
        )

    def __repr__(self) -> str:
        return f"Material('{self.name}')"


# ── Reference geometry ────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ReferencePlane:
    """A named reference plane for sketch creation.

    Standard planes (``XY_plane``, ``XZ_plane``, ``YZ_plane``, and
    ``offset_plane`` of those) carry a :class:`~kenforma.sketch.SketchPlane`
    and an SI offset along that plane's normal. A plane built from a
    named planar face also carries ``frame`` — origin on the face,
    normal = face normal, X/Y from the face's existing frame when it
    has one — and ``source_face``, the handle (``Boss.top``) it was
    built from. ``@part.sketch`` takes a ``ReferencePlane``, not a
    face id; this is how a named face becomes one.

    ``flipped`` reverses the inward cut sense of ``thread_hole``,
    ``hole``, ``oring_groove`` and ``sae_port`` (they travel
    ``'+Z'`` instead of ``'-Z'``). The sketch UV and offset stay
    put — this is the entry-face flag, not a second sketch frame.
    Set it with ``offset_plane(..., flip=True)``.
    """
    name:   str
    plane:  SketchPlane
    offset: float = 0.0   # SI offset from origin
    frame:  Optional[object] = None   # SketchPlaneFrame, when placed on a face
    source_face: Optional[str] = None
    flipped: bool = False
    placement: Optional[str] = None   # through_axis / through_points / normal_to_curve
    # Cross-part bind (K4). A host plane leaves source_face None so
    # feature_sources does not walk the child's own features.
    source_kind: Optional[str] = None
    source_instance: Optional[str] = None
    source_id: Optional[str] = None
    source_handle_kind: Optional[str] = None

    def __repr__(self) -> str:
        flip = ', flip' if self.flipped else ''
        if self.source_face:
            return (f"ReferencePlane('{self.name}', {self.plane.value}, "
                    f"face={self.source_face!r}{flip})")
        return f"ReferencePlane('{self.name}', {self.plane.value}{flip})"


@dataclass(frozen=True)
class ReferenceAxis:
    """A named reference axis.

    Principal axes (``part.axis.X`` / ``Y`` / ``Z``) keep
    ``origin=(0, 0, 0)`` and ``construction=None``. A user axis from
    :meth:`Part.reference_axis` stores the resolved origin (SI metres)
    and the construction that produced it. ``__repr__`` stays
    ``ReferenceAxis('name')`` so ``pattern_circular`` and
    ``parse_axis_string`` keep reading the principal form.
    """
    name:      str
    direction: tuple[float, float, float]  # unit vector
    origin:    tuple[float, float, float] = (0.0, 0.0, 0.0)
    construction: Optional[str] = None

    def __repr__(self) -> str:
        return f"ReferenceAxis('{self.name}')"


@dataclass(frozen=True)
class ReferencePoint:
    """A named reference point in part space (SI metres)."""
    name: str
    point: tuple[float, float, float]
    construction: Optional[str] = None

    def __repr__(self) -> str:
        return f"ReferencePoint('{self.name}')"


@dataclass(frozen=True)
class CoordinateSystem:
    """A named right-handed coordinate system in part space (SI metres)."""
    name: str
    origin: tuple[float, float, float]
    x_dir: tuple[float, float, float]
    y_dir: tuple[float, float, float]
    z_dir: tuple[float, float, float]

    def __repr__(self) -> str:
        return f"CoordinateSystem('{self.name}')"


class _Axes:
    """``part.axis.X`` / ``Y`` / ``Z``.

    A module-level class so a copied or pickled Part can rebuild
    ``axis`` without a function-local type, which pickle refuses.
    """

    X = ReferenceAxis('X', (1.0, 0.0, 0.0))
    Y = ReferenceAxis('Y', (0.0, 1.0, 0.0))
    Z = ReferenceAxis('Z', (0.0, 0.0, 1.0))


# ── Feature tree nodes ────────────────────────────────────────────────────────

class FeatureStatus(Enum):
    PENDING    = 'pending'    # not yet computed
    COMPUTED   = 'computed'   # SDF evaluated
    DIRTY      = 'dirty'      # needs recompute
    ERROR      = 'error'      # evaluation failed


@dataclass
class FeatureNode:
    """
    A node in the feature tree.

    Every modeling operation (sketch, extrude, revolve, boolean, etc.)
    creates a FeatureNode. The tree is executed top-to-bottom to build
    the part geometry.

    The SDF geometry is computed lazily — only when the feature is
    first needed or when it's marked dirty.

    ``params`` values are immutable. Replace a key, or reassign
    ``params``, rather than mutating a stored object in place.
    When ``KENFORMA_FREEZE_PARAMS=1`` (tests), stored list and
    dict values (``type(value) is list`` / ``type(value) is
    dict``) are frozen recursively (``FrozenParamList`` /
    ``FrozenParamDict``) so a nested in-place edit raises.
    Tuples, sets, dict/list subclasses, and ndarrays are left
    as stored; a list nested in a tuple stays mutable.
    ``FrozenParamDict.copy`` / ``FrozenParamList.copy`` return
    a plain mutable container. The flag is off in the app
    (test-only; production freeze is a follow-up); the check
    is a cached bool. ``params |= mapping`` copy-on-writes via
    ``update``. ``children`` is a list wrapper that
    copy-on-writes this node the same way. A write to any
    public field except ``status`` and ``compute_time``
    copy-on-writes this node out of undo history, including
    ``node.x = node.x``. ``children += x`` setattr's the same
    wrapper back and does not detach twice.
    """
    name:       str
    kind:       str              # 'sketch', 'extrude', 'revolve', etc.
    params:     dict             # values are immutable; replace a key to edit
    parent:     Optional['FeatureNode'] = None
    children:   list['FeatureNode'] = field(default_factory=list)
    status:     FeatureStatus    = FeatureStatus.PENDING
    created_at: float            = field(default_factory=time.perf_counter)
    compute_time: Optional[float] = None
    suppressed: bool             = False   # excluded from rebuild when True
    visible:    bool             = False   # sketch/plane hidden in 3D by default; toggle with eye button
    # Public Part method that registered this node ('extrude', 'hole').
    # A sketch defined in kenforma.part is 'internal'. A sketch the
    # user wrote is 'sketch'. Counterbore and countersink cuts are
    # stamped 'hole' — the method that registered them — and dropped
    # later by hole_role. They are not stamped 'internal'. Empty when
    # nothing on the stack was a Part method.
    # Not a parameter: the geometry hash and STEP read ``params`` only.
    method:     str              = ''
    # Face handle a mirror plane was built from (``Boss.top``,
    # ``Rib.occ_2.top``). Not the owning feature. A datum plane
    # leaves it ``None``. Not a parameter: the geometry hash reads
    # kind, name, params, and ``suppressed``. ``to_dict`` and STEP
    # do not read it. A node constructed without it reads ``None``.
    plane_source_face: Optional[str] = None
    # Cross-part bind (K4). Copied from a host ReferencePlane onto the
    # sketch node so feature_sources and the geometry hash can see it.
    source_kind: Optional[str] = None
    source_instance: Optional[str] = None
    source_id: Optional[str] = None
    source_handle_kind: Optional[str] = None

    def __setattr__(self, name, value):
        if name == 'params':
            if (
                not isinstance(value, _HistoryAwareParams)
                or getattr(value, '_node', None) is not self
            ):
                raw = value if isinstance(value, dict) else {}
                value = _HistoryAwareParams(self, raw)
        elif name == 'children':
            if (
                not isinstance(value, _HistoryAwareChildren)
                or getattr(value, '_node', None) is not self
            ):
                value = _HistoryAwareChildren(
                    self, () if value is None else value)
        old_name = self.__dict__.get('name') if name == 'name' else None
        if (
            name in self.__dict__
            and name not in _FEATURE_NODE_COW_SKIP
            and not name.startswith('_')
        ):
            # ``children += x`` setattr's the same wrapper back.
            # Skip only that reassignment. ``node.x = node.x``
            # and a later field write after ``kids +=`` detach.
            if not (
                name == 'children'
                and value is self.__dict__.get('children')
            ):
                owner = _feature_node_owner(self)
                if owner is not None:
                    refuse = getattr(owner, '_refuse_frozen_feature_edit', None)
                    if callable(refuse):
                        refuse(self)
                    owner._detach_live_node_from_history(self)
        object.__setattr__(self, name, value)
        if (
            name == 'name'
            and old_name not in (None, value)
        ):
            owner = _feature_node_owner(self)
            if owner is not None:
                from kenforma.part._derived_sketch import retarget_derived_from
                retarget_derived_from(owner, old_name, value)

    def __getstate__(self):
        state = dict(self.__dict__)
        state.pop('_owning_part_ref', None)
        params = state.get('params')
        if isinstance(params, _HistoryAwareParams):
            state['params'] = dict(params)
        children = state.get('children')
        if isinstance(children, _HistoryAwareChildren):
            state['children'] = list(children)
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)

    def __deepcopy__(self, memo):
        clone = self.__class__.__new__(self.__class__)
        memo[id(self)] = clone
        for key, value in self.__dict__.items():
            if key in ('_owning_part_ref', '_config_id'):
                continue
            clone.__dict__[key] = copy.deepcopy(value, memo)
        return clone

    def mark_dirty(self) -> None:
        """Mark this feature and all dependents as needing recompute."""
        self.status = FeatureStatus.DIRTY
        for child in self.children:
            child.mark_dirty()

    def is_ready(self) -> bool:
        return self.status == FeatureStatus.COMPUTED

    def to_dict(self) -> dict:
        params = {}
        for key, value in self.params.items():
            if self.kind == 'sketch_3d' and key == 'sketch':
                dump = getattr(value, 'to_dict', None)
                if dump is None:
                    raise TypeError(
                        f"FeatureNode.to_dict: sketch_3d {self.name!r} "
                        f"sketch has no to_dict()."
                    )
                dumped = dump()
                if not isinstance(dumped, dict):
                    raise TypeError(
                        f"FeatureNode.to_dict: sketch_3d {self.name!r} "
                        f"to_dict() must return a dict, got "
                        f"{type(dumped).__name__}."
                    )
                params[key] = dumped
            elif self.kind == 'derived_sketch' and key == 'sketch':
                dump = getattr(value, 'to_dict', None)
                if dump is None:
                    raise TypeError(
                        f"FeatureNode.to_dict: derived_sketch {self.name!r} "
                        f"sketch has no to_dict()."
                    )
                dumped = dump()
                if not isinstance(dumped, dict):
                    raise TypeError(
                        f"FeatureNode.to_dict: derived_sketch {self.name!r} "
                        f"to_dict() must return a dict, got "
                        f"{type(dumped).__name__}."
                    )
                params[key] = dumped
            else:
                pictures = getattr(value, '_pictures', None)
                dump = getattr(value, 'to_dict', None)
                if pictures and callable(dump):
                    params[key] = dump()
                else:
                    params[key] = str(value)
        return {
            'name':   self.name,
            'kind':   self.kind,
            'params': params,
            'status': self.status.value,
        }

    def __repr__(self) -> str:
        return f"FeatureNode('{self.name}', kind='{self.kind}', status={self.status.value})"


_FEATURE_NODE_COW_SKIP = frozenset({
    'status', 'compute_time', 'rebuild_count',
})


# Cached at import. tests/conftest.py sets the env before any
# kenforma import. The app leaves it unset (no freeze walk).
_FREEZE_PARAMS = os.environ.get('KENFORMA_FREEZE_PARAMS') == '1'


def _freeze_params_enabled() -> bool:
    """True only when tests set ``KENFORMA_FREEZE_PARAMS=1``."""
    return _FREEZE_PARAMS


class FrozenParamDict(dict):
    """Read-only ``dict`` stored in ``params`` when freeze is on.

    ``isinstance(value, dict)`` stays true so ``json``,
    ``geometry.hashing`` and equality keep working. Mutators raise.
    ``copy`` / ``deepcopy`` / pickle (``__reduce__``) return a
    plain ``dict``.
    """

    _REFUSAL = 'FrozenParamDict is read-only; replace the params key'

    def __setitem__(self, key, value):
        raise TypeError(self._REFUSAL)

    def __delitem__(self, key):
        raise TypeError(self._REFUSAL)

    def clear(self):
        raise TypeError(self._REFUSAL)

    def pop(self, *args, **kwargs):
        raise TypeError(self._REFUSAL)

    def popitem(self):
        raise TypeError(self._REFUSAL)

    def setdefault(self, key, default=None):
        raise TypeError(self._REFUSAL)

    def update(self, *args, **kwargs):
        if args or kwargs:
            raise TypeError(self._REFUSAL)

    def __ior__(self, other):
        self.update(other)
        return self

    def copy(self):
        return dict(self)

    def __copy__(self):
        return dict(self)

    def __deepcopy__(self, memo):
        return copy.deepcopy(dict(self), memo)

    def __reduce__(self):
        return dict, (dict(self),)


class FrozenParamList(list):
    """Read-only ``list`` stored in ``params`` when freeze is on.

    ``isinstance(value, list)`` stays true so ``json``,
    ``geometry.hashing`` and equality keep working. Mutators raise.
    ``copy`` / ``deepcopy`` / pickle (``__reduce__``) return a
    plain ``list``.
    """

    _REFUSAL = 'FrozenParamList is read-only; replace the params key'

    def __setitem__(self, key, value):
        raise TypeError(self._REFUSAL)

    def __delitem__(self, key):
        raise TypeError(self._REFUSAL)

    def append(self, value):
        raise TypeError(self._REFUSAL)

    def extend(self, values):
        raise TypeError(self._REFUSAL)

    def insert(self, index, value):
        raise TypeError(self._REFUSAL)

    def remove(self, value):
        raise TypeError(self._REFUSAL)

    def pop(self, *args, **kwargs):
        raise TypeError(self._REFUSAL)

    def clear(self):
        raise TypeError(self._REFUSAL)

    def reverse(self):
        raise TypeError(self._REFUSAL)

    def sort(self, *args, **kwargs):
        raise TypeError(self._REFUSAL)

    def __iadd__(self, other):
        raise TypeError(self._REFUSAL)

    def __imul__(self, n):
        raise TypeError(self._REFUSAL)

    def copy(self):
        return list(self)

    def __copy__(self):
        return list(self)

    def __deepcopy__(self, memo):
        return copy.deepcopy(list(self), memo)

    def __reduce__(self):
        return list, (list(self),)


def _freeze_param_value(value):
    """Recursively freeze plain list / dict params values when opted in.

    Only ``type(value) is list`` and ``type(value) is dict`` are
    wrapped. Tuples, sets, dict/list subclasses, and ndarrays
    are returned as-is; a list nested in a tuple stays mutable.
    """
    if type(value) is dict:
        return FrozenParamDict(
            (k, _freeze_param_value(v)) for k, v in value.items()
        )
    if type(value) is list:
        return FrozenParamList(_freeze_param_value(v) for v in value)
    return value


class _HistoryAwareParams(dict):
    """FeatureNode.params that copy-on-writes the node into history.

    Register snapshots share ``FeatureNode`` objects. A later in-place
    ``params[key] = …`` (edit, hole stamp, undo_group depth tweak)
    or a ``params`` reassignment must freeze the pre-edit node in
    every snapshot that still aliases it. Values stored in this map
    are immutable; replace the key instead of mutating a value.
    When ``KENFORMA_FREEZE_PARAMS=1``, plain list and dict
    values are frozen recursively. ``params |= mapping`` goes
    through ``update`` so it copy-on-writes and freezes.
    """

    def __init__(self, node: FeatureNode, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._node = node
        if _freeze_params_enabled():
            for key, value in list(self.items()):
                frozen = _freeze_param_value(value)
                if frozen is not value:
                    dict.__setitem__(self, key, frozen)

    def _notify(self) -> None:
        owner = _feature_node_owner(self._node)
        if owner is not None:
            owner._detach_live_node_from_history(self._node)

    def _refuse_frozen(self) -> None:
        owner = _feature_node_owner(self._node)
        if owner is None:
            return
        refuse = getattr(owner, '_refuse_frozen_feature_edit', None)
        if callable(refuse):
            refuse(self._node)

    def _record_config_param(self, key, value) -> None:
        owner = _feature_node_owner(self._node)
        if owner is None:
            return
        record = getattr(owner, '_record_active_param_edit', None)
        if callable(record):
            record(self._node, key, value)

    def __setitem__(self, key, value):
        self._refuse_frozen()
        self._notify()
        if _freeze_params_enabled():
            value = _freeze_param_value(value)
        super().__setitem__(key, value)
        self._record_config_param(key, value)

    def __delitem__(self, key):
        self._refuse_frozen()
        self._notify()
        super().__delitem__(key)

    def update(self, *args, **kwargs):
        if not args and not kwargs:
            return super().update(*args, **kwargs)
        self._refuse_frozen()
        self._notify()
        incoming = dict(*args, **kwargs)
        if _freeze_params_enabled():
            incoming = {
                k: _freeze_param_value(v) for k, v in incoming.items()
            }
        result = super().update(incoming)
        for key, value in incoming.items():
            self._record_config_param(key, value)
        return result

    def pop(self, *args, **kwargs):
        self._refuse_frozen()
        self._notify()
        return super().pop(*args, **kwargs)

    def popitem(self):
        self._refuse_frozen()
        self._notify()
        return super().popitem()

    def clear(self):
        if self:
            self._refuse_frozen()
            self._notify()
        super().clear()

    def setdefault(self, key, default=None):
        if key not in self:
            self._refuse_frozen()
            self._notify()
            if _freeze_params_enabled():
                default = _freeze_param_value(default)
        return super().setdefault(key, default)

    def __ior__(self, other):
        self.update(other)
        return self

    def __deepcopy__(self, memo):
        return copy.deepcopy(dict(self), memo)


class _HistoryAwareChildren(list):
    """FeatureNode.children that copy-on-writes the node into history.

    A plain list bypasses ``FeatureNode.__setattr__``. In-place
    ``append`` / ``extend`` / item writes must freeze the pre-edit
    node in every snapshot that still aliases it. Installing the
    wrapper is O(children); each mutation notify is the existing
    detach scan.
    """

    def __init__(self, node: FeatureNode, iterable=()):
        super().__init__(iterable)
        self._node = node

    def _notify(self) -> None:
        owner = _feature_node_owner(self._node)
        if owner is not None:
            owner._detach_live_node_from_history(self._node)

    def append(self, value):
        self._notify()
        super().append(value)

    def extend(self, values):
        values = list(values)
        if values:
            self._notify()
        super().extend(values)

    def insert(self, index, value):
        self._notify()
        super().insert(index, value)

    def remove(self, value):
        self._notify()
        super().remove(value)

    def pop(self, *args):
        self._notify()
        return super().pop(*args)

    def clear(self):
        if self:
            self._notify()
        super().clear()

    def __setitem__(self, key, value):
        self._notify()
        super().__setitem__(key, value)

    def __delitem__(self, key):
        self._notify()
        super().__delitem__(key)

    def reverse(self):
        if len(self) > 1:
            self._notify()
        super().reverse()

    def sort(self, *args, **kwargs):
        if len(self) > 1:
            self._notify()
        super().sort(*args, **kwargs)

    def __iadd__(self, other):
        # ``node.children += x`` setattr's this same wrapper back.
        # Notify via extend; FeatureNode.__setattr__ skips only
        # when the identical wrapper is reassigned.
        other = list(other)
        if other:
            self.extend(other)
        return self

    def __imul__(self, n):
        self._notify()
        return super().__imul__(n)

    def __deepcopy__(self, memo):
        return copy.deepcopy(list(self), memo)


def _feature_node_owner(node):
    ref = getattr(node, '_owning_part_ref', None)
    if ref is None:
        return None
    return ref()


def _copy_pose(pose):
    """A 4×4 identity, or a copy of ``pose``, so snapshots do not alias."""
    import numpy as np
    if pose is None:
        return np.eye(4, dtype=np.float64)
    return np.array(pose, dtype=np.float64, copy=True)


def _preserve_config_ids(sources, clones) -> None:
    """Copy registration-time ``_config_id`` onto Part-owned clones.

    :meth:`FeatureNode.__deepcopy__` drops ``_config_id`` so a copy
    that is then registered (mirror, pattern, insert) gets a new
    ``#n``. Undo, snapshot, and ``Part.__deepcopy__`` still name the
    same features, so they put the id back.
    """
    for src, dst in zip(sources, clones):
        cid = getattr(src, '_config_id', None)
        if cid is not None:
            dst._config_id = cid


RIGID_POSE_REFUSAL = (
    "Part.set_pose refuses a non-rigid transform (scale or shear). "
    "The linear block must satisfy ‖RᵀR − I‖∞ ≤ 1e-9 and det R > 0."
)

POSE_FINITE_REFUSAL = (
    "Part.set_pose transform must be finite."
)

POSE_TRANSLATION_REFUSAL = (
    "Part.set_pose refuses a translation with |t| > 1e3 m."
)

EXTRUDE_DEPTH_WITH_DEPTH_1 = (
    "Part.extrude refuses depth combined with depth_1."
)
EXTRUDE_DEPTH_WITH_DEPTH_2 = (
    "Part.extrude refuses depth combined with depth_2."
)
EXTRUDE_SYMMETRIC_WITH_DEPTH_1 = (
    "Part.extrude refuses symmetric combined with depth_1."
)
EXTRUDE_SYMMETRIC_WITH_DEPTH_2 = (
    "Part.extrude refuses symmetric combined with depth_2."
)
EXTRUDE_NEGATIVE_DEPTH_1 = (
    "Part.extrude refuses a negative depth_1."
)
EXTRUDE_NEGATIVE_DEPTH_2 = (
    "Part.extrude refuses a negative depth_2."
)
EXTRUDE_NONPOSITIVE_TWO_SIDED = (
    "Part.extrude refuses a non-positive two-sided depth."
)

REVOLVE_SWEEP_EXCEEDS_360 = (
    "Part.revolve refuses angle + angle2 greater than 360 degrees."
)
REVOLVE_NONPOSITIVE_THIN = (
    "Part.revolve refuses a non-positive thin."
)
REVOLVE_PROFILE_CROSSES_AXIS = (
    "Part.revolve refuses a profile that crosses the rotation axis."
)
REVOLVE_NEGATIVE_ANGLE2 = (
    "Part.revolve refuses a negative angle2."
)
REVOLVE_THIN_NEEDS_POLYLINE = (
    "Part.revolve refuses thin unless the profile is exactly one closed polyline."
)
REVOLVE_THIN_COLLAPSES_PROFILE = (
    "Part.revolve refuses a thin that collapses or self-intersects the profile."
)

from kenforma.part._extrude_up_to import (
    CUT_EXTRUDE_DEPTH_WITH_UP_TO,
    CUT_EXTRUDE_FACE_NOT_REACHED,
    CUT_EXTRUDE_MULTIPLE_UP_TO,
    CUT_EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET,
    CUT_EXTRUDE_NONPLANAR_UP_TO_FACE,
    CUT_EXTRUDE_NONPERPENDICULAR_UP_TO_FACE,
    CUT_EXTRUDE_OFFSET_WITHOUT_UP_TO,
    CUT_EXTRUDE_SYMMETRIC_WITH_UP_TO,
    CUT_EXTRUDE_UP_TO_BODY_NEEDS_OCC,
    CUT_EXTRUDE_UP_TO_BODY_NONPLANAR,
    CUT_EXTRUDE_UP_TO_BODY_NONPERPENDICULAR,
    CUT_EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE,
    CUT_EXTRUDE_UP_TO_BODY_PROFILE_INSIDE,
    CUT_EXTRUDE_ZERO_DEPTH,
    EXTRUDE_DEPTH_WITH_UP_TO,
    EXTRUDE_FACE_NOT_REACHED,
    EXTRUDE_MULTIPLE_UP_TO,
    EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET,
    EXTRUDE_NONPLANAR_UP_TO_FACE,
    EXTRUDE_NONPERPENDICULAR_UP_TO_FACE,
    EXTRUDE_OFFSET_WITHOUT_UP_TO,
    EXTRUDE_SYMMETRIC_WITH_UP_TO,
    EXTRUDE_UP_TO_BODY_NEEDS_OCC,
    EXTRUDE_UP_TO_BODY_NONPLANAR,
    EXTRUDE_UP_TO_BODY_NONPERPENDICULAR,
    EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE,
    EXTRUDE_UP_TO_BODY_PROFILE_INSIDE,
)

#: Absolute SI metres. ×1000 into OCC mm; above this the rounding
#: step exceeds OCC's 1e-7 mm tolerance.
POSE_TRANSLATION_BOUND_M = 1e3


def require_rigid_pose(transform):
    """Raise ``FeatureBuildError`` unless ``transform`` is a rigid 4×4.

    Finite first: a NaN or inf anywhere refuses, including the
    translation column, with :data:`POSE_FINITE_REFUSAL` (not
    :data:`RIGID_POSE_REFUSAL`). Rigid means the linear block is a
    proper rotation (``‖RᵀR − I‖∞ ≤ 1e-9`` and ``det R > 0``) and
    the last row is ``[0, 0, 0, 1]``. Every comparison is written
    so NaN fails it. ``|t|`` must be ≤ 1e3 m. A near-identity matrix
    (``allclose`` at 1e-12) snaps to exact ``I``. The 6-vector form
    of ``Part.set_pose`` builds such a matrix; this guard is the
    refusal for a matrix argument and for a mutated ``_pose``.
    """
    import numpy as np
    from kenforma.export.step import FeatureBuildError

    try:
        T = np.asarray(transform, dtype=float)
    except (TypeError, ValueError) as exc:
        raise FeatureBuildError(
            "Part.set_pose transform must be a 4×4 rigid matrix."
        ) from exc
    if T.shape != (4, 4):
        raise FeatureBuildError(
            "Part.set_pose transform must be a 4×4 rigid matrix."
        )
    if not np.all(np.isfinite(T)):
        raise FeatureBuildError(POSE_FINITE_REFUSAL)
    R = T[:3, :3]
    residual = R.T @ R - np.eye(3)
    max_res = float(np.max(np.abs(residual)))
    det = float(np.linalg.det(R))
    last_row_err = float(np.max(np.abs(
        T[3] - np.array([0.0, 0.0, 0.0, 1.0]))))
    # NaN fails each of these (``not (x <= tol)`` / ``not (det > 0)``).
    if not (max_res <= 1e-9) or not (det > 0.0) or not (last_row_err <= 1e-9):
        raise FeatureBuildError(RIGID_POSE_REFUSAL)
    t_abs = float(np.max(np.abs(T[:3, 3])))
    if not (t_abs <= POSE_TRANSLATION_BOUND_M):
        raise FeatureBuildError(POSE_TRANSLATION_REFUSAL)
    if np.allclose(T, np.eye(4), atol=1e-12):
        return np.eye(4, dtype=np.float64)
    return np.array(T, dtype=np.float64, copy=True)


def _as_pose_matrix(value):
    """A 4×4 ndarray when ``value`` is a matrix, else None."""
    import numpy as np
    if isinstance(value, pint.Quantity):
        return None
    try:
        arr = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if getattr(arr, 'ndim', None) == 2 and arr.shape == (4, 4):
        return arr
    return None



def _as_context_handle(face):
    """A host ``ContextHandle``, or None.

    Duck-typed so ``part`` does not import ``assembly`` at module load.
    """
    inst = getattr(face, 'instance_name', None)
    sid = getattr(face, 'stable_id', None)
    kind = getattr(face, 'kind', None)
    if (
        isinstance(inst, str) and inst
        and isinstance(sid, str) and sid
        and kind in ('face', 'plane')
    ):
        return face
    return None


# Public Part methods that register a feature. ``_register_feature``
# stamps the outermost one on the node. Nested helpers
# (``_cut_hole_circle``, ``_round_edges_of_face``) are not in this
# set, so a bore cut made by ``hole`` is ``hole``, not ``cut_extrude``.
#: Written on ``Part.to_dict`` when the dump needs a newer reader.
#: ``1`` is user datums or a circular pattern on a user axis.
#: ``2`` is a ``sketch_3d`` feature (structured dump, not a repr),
#: or ``snap_hook`` / ``lip_groove`` / ``mounting_boss`` / ``vent``.
#: ``3`` is a sketch that
#: carries replace-entity aliases. ``4`` is a sketch picture.
#: ``5`` is a reader-gate marker for a dump that carries
#: ``derived_sketch``: a version-4 reader refuses. This reader
#: does not rebuild a Part from that JSON dump (no ``Part.from_dict``).
#: ``6`` is an external reference. ``7`` is a sketch that holds
#: ``infinite_line`` or ``close_to_model``. This reader refuses
#: a dump whose ``min_reader`` is greater than this version.
#: Already-released readers do not see the key: they drop a
#: user-axis pattern with a warning (the ``ValueError`` path in
#: ``parse_axis_string``) and a ``.kenforma`` that calls
#: ``reference_axis`` fails outright. A dump with ``sketch_3d``
#: writes ``min_reader`` 2 so a version-1 reader refuses rather
#: than loading the part without its path. A dump with
#: replacements writes ``min_reader`` 3 so a version-2 reader
#: refuses rather than dropping the aliases. A dump with a
#: sketch picture writes ``min_reader`` 4 so a version-3 reader
#: refuses rather than dropping the underlay. A dump with
#: ``derived_sketch`` writes ``min_reader`` 5 so a version-4
#: reader refuses rather than loading the part without the
#: linked profile. A dump with an external reference writes
#: ``min_reader`` 6 so a version-5 reader refuses rather than
#: loading the part without the links. A dump with
#: ``infinite_line`` or ``close_to_model`` writes ``min_reader``
#: 7 so a version-6 reader refuses rather than silently dropping
#: the line and the constraints that name it. A dump with
#: ``fillet_variable`` writes ``min_reader`` 8 so a version-7
#: reader refuses rather than skipping the kind. Surface kinds
#: (``surface_extrude``, ``surface_revolve``, ``knit``,
#: ``replace_face``) are deliberately ungated: an older reader
#: has no ``Part.surface_revolve``, so ``exec`` of the
#: ``.kenforma`` raises AttributeError and stores no feature. A
#: bump would only rewrite dumps that stay byte-identical today.
#: Parts without those features omit the key, so their dumps
#: stay byte-identical to the pre-API form.
PART_READER_DATUMS = 1
PART_READER_SKETCH3D = 2
PART_READER_REPLACE = 3
PART_READER_PICTURE = 4
PART_READER_DERIVED_SKETCH = 5
PART_READER_EXTERNAL = 6
PART_READER_INFINITE_LINE = 7
PART_READER_FILLET_VARIABLE = 8
PART_READER_VERSION = 8


def dump_min_reader(part) -> int | None:
    """Minimal ``min_reader`` for ``part.to_dict``, or ``None`` to omit.

    The value is the max of the feature readers used. ``8`` when
    ``fillet_variable`` is present. ``7`` when a
    sketch holds ``infinite_line`` or ``close_to_model``. ``6`` when
    an external reference is present. ``5`` is a
    refusal marker for older readers when ``derived_sketch`` is
    present (this reader does not reload a Part from that JSON).
    ``4`` when a sketch carries a picture, ``3`` when a sketch
    carries replace-entity aliases, ``2`` when ``sketch_3d``,
    ``snap_hook``, ``lip_groove``, ``mounting_boss``, or ``vent``
    is present,
    ``1`` when the
    dump carries user datums or a circular pattern on a user
    axis, otherwise omitted so older dumps stay byte-identical.
    Surface kinds are ungated because an old reader fails at
    ``exec`` with AttributeError before any feature is stored.
    """
    features = list(getattr(part, '_features', ()) or ())
    kinds = {getattr(node, 'kind', None) for node in features}
    needed: list[int] = []
    if 'fillet_variable' in kinds:
        needed.append(PART_READER_FILLET_VARIABLE)
    if _sketches_need_infinite_line_reader(features):
        needed.append(PART_READER_INFINITE_LINE)
    if getattr(part, '_external_references', None):
        needed.append(PART_READER_EXTERNAL)
    if 'derived_sketch' in kinds:
        needed.append(PART_READER_DERIVED_SKETCH)
    if any(
        getattr((getattr(node, 'params', None) or {}).get('sketch'),
                '_pictures', None)
        for node in features
    ):
        needed.append(PART_READER_PICTURE)
    if any(
        getattr((getattr(node, 'params', None) or {}).get('sketch'),
                '_replace_ops', None)
        for node in features
    ):
        needed.append(PART_READER_REPLACE)
    if (
        'sketch_3d' in kinds
        or 'snap_hook' in kinds
        or 'lip_groove' in kinds
        or 'mounting_boss' in kinds
        or 'vent' in kinds
    ):
        needed.append(PART_READER_SKETCH3D)
    geo = None
    method = getattr(part, '_reference_geometry_dict', None)
    if callable(method):
        geo = method()
    has_user_axis_pattern = any(
        getattr(node, 'kind', None) == 'pattern_circular'
        and ((node.params or {}).get('axis_dir') is not None
             or (node.params or {}).get('axis_point') is not None)
        for node in features
    )
    if geo and (geo.get('axes') or geo.get('points')
                or geo.get('coordinate_systems')):
        needed.append(PART_READER_DATUMS)
    if has_user_axis_pattern:
        needed.append(PART_READER_DATUMS)
    return max(needed) if needed else None


def _sketches_need_infinite_line_reader(features) -> bool:
    """True when a live sketch dump would silently drop new kinds."""
    for node in features:
        if getattr(node, 'kind', None) != 'sketch':
            continue
        sketch = (getattr(node, 'params', None) or {}).get('sketch')
        if sketch is None:
            continue
        if getattr(sketch, '_infinite_lines', None):
            return True
        if getattr(sketch, '_close_to_model_edges', None):
            return True
        if isinstance(sketch, dict):
            if sketch.get('close_to_model'):
                return True
            entities = sketch.get('entities') or ()
            if any(
                isinstance(item, dict) and item.get('type') == 'infinite_line'
                for item in entities
            ):
                return True
    return False


def require_min_reader(payload) -> None:
    """Refuse a ``to_dict`` dump newer than this reader.

    Missing ``min_reader`` is a no-op (old files). A value greater
    than :data:`PART_READER_VERSION` raises ``ReferenceGeometryError``
    with code ``min_reader``.
    """
    if not isinstance(payload, dict):
        return
    raw = payload.get('min_reader')
    if raw is None:
        return
    from kenforma.geometry.reference import ReferenceGeometryError

    try:
        needed = int(raw)
    except (TypeError, ValueError) as exc:
        raise ReferenceGeometryError(
            f'min_reader {raw!r} is not an integer.',
            code='min_reader') from exc
    if needed > PART_READER_VERSION:
        raise ReferenceGeometryError(
            f'this reader is version {PART_READER_VERSION}; '
            f'the file requires min_reader {needed}.',
            code='min_reader')

_PUBLIC_PART_METHODS = frozenset({
    'sketch', 'sketch_3d', 'extrude', 'cut_extrude', 'revolve',
    'sweep', 'loft',
    'hole', 'thread',
    'derived_sketch',
    'insert_library_feature',
})


def _outer_part_method() -> str:
    """Outermost public Part method on the stack, or ``''``.

    ``hole`` calling ``cut_extrude`` stamps ``hole``. A sketch the
    user called has no Part method above the wrapper, so the caller
    treats that as a user sketch.
    """
    import sys
    found = ''
    frame = sys._getframe(1)
    while frame is not None:
        self_ = frame.f_locals.get('self')
        if (frame.f_code.co_name in _PUBLIC_PART_METHODS
                and self_ is not None
                and hasattr(self_, '_register_feature')):
            found = frame.f_code.co_name
        frame = frame.f_back
    return found


# ── Build-time revolve checks ─────────────────────────────────────────────────

def _check_revolve_axis_crossing(
    sketch,
    axis_name:  str,
    axis_dir:   list,
    axis_point: list,
    feature_name: str,
) -> list[str]:
    """Detect polylines on the sketch that cross the rotation axis.

    Returns a list of warning strings (empty if no crossings found).
    Each warning names the offending polyline so the user can locate
    it in the source file.

    The SDF revolve uses a non-negative radial coordinate
    `r = length(perpendicular_to_axis)`. If any polyline vertex has
    negative signed radial distance from the axis (in the sketch plane),
    the SDF reflects it to the positive side — silently producing
    different geometry than what the user wrote.

    Only the principal-axis cases (X/Y/Z) are checked here. Custom
    arbitrary-direction axes through arbitrary points are not yet
    validated; that's a Tier-4 extension.

    Parameters
    ----------
    sketch
        The Sketch object being revolved.
    axis_name
        'X', 'Y', 'Z', or 'CUSTOM'.
    axis_dir, axis_point
        3-element lists, the 3D axis direction and a point on the axis.
    feature_name
        Name of the revolve feature, for the warning text.
    """
    if sketch is None:
        return []
    polylines = list(getattr(sketch, '_polylines', {}).values())
    if not polylines:
        return []

    # Identify which 2D direction in the sketch plane the axis runs along.
    # The sketch-plane→3D mapping is:
    #   XY plane: sketch (x, y) → world (x, y, plane_offset)
    #   XZ plane: sketch (x, y) → world (x, plane_offset, y)
    #   YZ plane: sketch (x, y) → world (plane_offset, x, y)
    # An axis perpendicular to the sketch plane means r = sqrt(sx² + sy²)
    # which is always ≥ 0 → no crossing possible.
    # An axis lying IN the sketch plane is what we check.
    sk_plane = getattr(sketch, 'plane', None)
    if sk_plane is None:
        return []

    # Build the (2D axis direction, 2D axis point) within the sketch plane.
    # The plane-normal axis case (where the rotation axis is perpendicular
    # to the sketch plane) returns None — no check needed in that case.
    axis_2d = _project_axis_to_sketch_plane(sk_plane, axis_dir, axis_point)
    if axis_2d is None:
        return []

    ax_pt_2d, ax_dir_2d = axis_2d

    # Import locally to avoid circular import at module load
    from kenforma.polygon_validation import polygon_crosses_axis

    warnings = []
    for pl in polylines:
        if polygon_crosses_axis(pl.points_si, ax_pt_2d, ax_dir_2d):
            warnings.append(
                f"Revolve '{feature_name}': polyline '{pl.name}' has "
                f"vertices on both sides of the rotation axis. The SDF "
                f"revolve uses non-negative radial distance, so vertices "
                f"on the far side will be silently reflected to the near "
                f"side. Either keep all vertices on one side of the axis "
                f"or split the profile into two sketches."
            )
    return warnings


def _project_axis_to_sketch_plane(sk_plane, axis_dir, axis_point):
    """Project a 3D rotation axis into the sketch plane's 2D coordinates.

    Returns
    -------
    None
        If the axis is perpendicular to the sketch plane (no in-plane
        component, so no crossing is possible).
    ((px, py), (dx, dy)) | None
        The 2D point + direction representation of the axis in the
        sketch plane, when the axis lies in (or has a component in) the
        sketch plane. Returns None for arbitrary axes that aren't aligned
        with a principal direction — those are deferred.
    """
    # Map sketch-plane axes to 3D axes:
    #   XY plane: sketch-x = world-x, sketch-y = world-y, normal = +Z
    #   XZ plane: sketch-x = world-x, sketch-y = world-z, normal = +Y
    #   YZ plane: sketch-x = world-y, sketch-y = world-z, normal = +X
    if sk_plane == SketchPlane.XY:
        sx_world = (1.0, 0.0, 0.0)
        sy_world = (0.0, 1.0, 0.0)
        normal   = (0.0, 0.0, 1.0)
    elif sk_plane == SketchPlane.XZ:
        sx_world = (1.0, 0.0, 0.0)
        sy_world = (0.0, 0.0, 1.0)
        normal   = (0.0, 1.0, 0.0)
    elif sk_plane == SketchPlane.YZ:
        sx_world = (0.0, 1.0, 0.0)
        sy_world = (0.0, 0.0, 1.0)
        normal   = (1.0, 0.0, 0.0)
    else:
        return None

    # Project the 3D axis direction onto the sketch's 2D axes
    ad_dot_sx = axis_dir[0]*sx_world[0] + axis_dir[1]*sx_world[1] + axis_dir[2]*sx_world[2]
    ad_dot_sy = axis_dir[0]*sy_world[0] + axis_dir[1]*sy_world[1] + axis_dir[2]*sy_world[2]
    ad_dot_n  = axis_dir[0]*normal[0]   + axis_dir[1]*normal[1]   + axis_dir[2]*normal[2]

    # If the axis is almost perpendicular to the sketch plane, no
    # in-plane crossing is possible — r = sqrt(sx² + sy²) is always ≥ 0.
    in_plane_mag_sq = ad_dot_sx*ad_dot_sx + ad_dot_sy*ad_dot_sy
    if in_plane_mag_sq < 1e-12:
        return None

    # If the axis is NOT close to lying in the sketch plane (i.e., the
    # out-of-plane component is non-negligible), this check doesn't apply
    # — that's an off-plane revolve which we don't analyze for crossing.
    if abs(ad_dot_n) > 1e-6:
        return None

    # Axis direction in sketch-plane 2D coords:
    ax_dir_2d = (ad_dot_sx, ad_dot_sy)

    # Axis point in sketch-plane 2D coords. We project the 3D axis point
    # onto the sketch plane via the same dot-product trick; the
    # plane-offset component is irrelevant for the in-plane crossing test
    # (it affects only z, not radial distance).
    ap_x = axis_point[0]*sx_world[0] + axis_point[1]*sx_world[1] + axis_point[2]*sx_world[2]
    ap_y = axis_point[0]*sy_world[0] + axis_point[1]*sy_world[1] + axis_point[2]*sy_world[2]
    ax_pt_2d = (ap_x, ap_y)
    return ax_pt_2d, ax_dir_2d


# ── Part ──────────────────────────────────────────────────────────────────────

# Import the standards-method mixins. These were factored out of this module
# in the Tier 4 god-class split; mixing them in here keeps the public API
# identical (Part.thread_hole, Part.flange, etc. all still work) while letting
# each concern live in its own ~300-line file.
from kenforma.part._threads  import ThreadingMixin
from kenforma.part._pipe_run import PipeRunMixin
from kenforma.part._structural_member import StructuralMemberMixin
from kenforma.part._hole     import HoleMixin
from kenforma.part.surfaces import SurfacesMixin
from kenforma.part._configurations import ConfigurationMixin
from kenforma.part._fastening import FasteningMixin
from kenforma.part._properties import (
    PROPERTY_FORMAT,
    PropertyMixin,
    PropertyRef,
    require_property_format,
)
from kenforma.part._display_state import DisplayState, DisplayStateMixin
from kenforma.part._freeze import FreezeMixin
from kenforma.part._library import LibraryFeatureMixin
from kenforma.part.flex import FlexMixin
from kenforma.part.configuration import (
    DEFAULT_CONFIGURATION_NAME,
    PartConfiguration,
    StaleConfigurationOverride,
    default_configuration_table,
    snapshot_configurations,
)


class _RestoreCandidate:
    """A Part image used to build one restore before any field is assigned.

    Snapshot fields live on this object. ``propagate_all`` and the
    datum and tolerance validators run against it, so a failure
    there does not write the live part. Reads of anything else
    (units, name) come from the live part and are not written back.
    """

    def __init__(self, part: 'Part', **fields) -> None:
        object.__setattr__(self, '_live', part)
        for key, value in fields.items():
            object.__setattr__(self, key, value)

    def __getattr__(self, name: str):
        return getattr(self._live, name)


class _UndoGroup:
    """One activation of :meth:`Part.undo_group`.

    The token is what makes exit last-in, first-out. Calling
    ``__exit__`` on any group other than the newest one raises
    and leaves the part's group stacks as they were.
    """

    def __init__(self, part: 'Part', label: str) -> None:
        self._part = part
        self._label = label
        self._token = object()

    def __enter__(self) -> None:
        self._part._enter_undo_group(self._label, self._token)

    def __exit__(self, exc_type, exc, tb) -> bool:
        self._part._exit_undo_group(self._token, exc_type, exc)
        return False


class Part(ThreadingMixin,
           PipeRunMixin, StructuralMemberMixin,
           HoleMixin,
           SurfacesMixin, ConfigurationMixin, PropertyMixin,
           FlexMixin, FasteningMixin,
           FreezeMixin, DisplayStateMixin, LibraryFeatureMixin):
    """
    Top-level container for a Kenforma parametric part.

    Holds the unit system, material, reference geometry, and the
    ordered feature tree. The feature tree is the program — executing
    it builds the 3D geometry.

    The Part class is what users interact with in .kenforma files:

        part = Part()

        @part.sketch(part.XY_plane)
        def my_profile(sk):
            ...
            return sk

        Boss1 = part.extrude(my_profile, depth=2.0)

    The standards-method API surface (``thread``, ``thread_hole``,
    ``thread_bolt``,
    ``oring_groove``, ``oring_groove_radial``, ``sae_port``, ``flange``)
    is provided by mixins from ``kenforma.part._threads``, ``_oring``,
    ``_sae_port``, and ``_flange`` respectively. ``snap_hook`` and
    ``lip_groove`` come from ``_fastening``. ``import_step`` is
    provided by ``_import_step``; ``import_iges`` by ``_import_iges``.
    Those modules were separated from this file in the Tier 4
    god-class split; the public API is unchanged.

    ``Part.set_pose(tx, ty, tz, rx=None, ry=None, rz=None)`` is a
    public method that is **not** a feature: one rigid placement of
    the finished solid, applied after build. A 4×4 SI matrix may be
    passed as ``tx``; scale or shear raises ``FeatureBuildError``.

    Parameters
    ----------
    units : UnitSystem
        Ambient unit system. If None, uses default (SI).
    material : Material
        Default material for all features.
    name : str
        Part name (used in exports and file metadata).
    registry : ColorRegistry
        Shared color registry. If None, creates a new one.
    """

    # Maximum number of snapshots retained on each of the undo and redo
    # stacks. Each snapshot holds a shallow copy of the feature list
    # (nodes are shared until an in-place edit, which copy-on-writes
    # only that node into history). 50 is a reasonable balance for
    # typical parts; bump higher if working with very large feature
    # trees is rare and unwinding far back is needed.
    _UNDO_MAX_DEPTH: int = 50

    def __init__(
        self,
        units:     Optional[UnitSystem]    = None,
        material:  Optional[Material]      = None,
        name:      str                     = 'untitled',
        registry:  Optional[ColorRegistry] = None,
        color_hue: Optional[float]         = None,
        *,
        part_number: Optional[str]         = None,
        description: Optional[str]         = None,
    ):
        """
        color_hue: Oklch hue angle (0–360°) for the viewport color.
          If not provided, auto-assigned from part name hash (stable).
          Override in .kenforma: Part(name='bracket', color_hue=210.0)
          Common values:
            0=pink  30=red  60=orange  90=yellow  120=lime  150=green
            180=teal  210=cyan  240=blue  270=purple  300=magenta  330=rose

        part_number, description: the two columns a vendor asks for
          first, and the two an assembly BOM could not carry until now
          (docs/phase-d6-assembly-drawing-design.md §7, Q3). Keyword-only
          so the positional argument order is not something a later
          field can disturb, and so a call site says which is which — a
          part number and a description are both strings, and swapping
          them silently is exactly the mistake to make impossible.

          They live on the Part rather than on the assembly instance for
          the reason D5-3 put datums on the part: a part number kept in
          the assembly file is a part number two assemblies can disagree
          about.

          Neither is geometry. The geometry hash does not move when they
          change, and a test pins that.
        """
        self._units    = units    or UnitSystem()
        self._material = material or Material.default()
        self._name     = name
        self._part_number = self._check_metadata(part_number, 'part_number')
        self._description = self._check_metadata(description, 'description')
        self._registry = registry or ColorRegistry()

        # Assign Oklch hue for viewport color.
        # Priority: explicit color_hue arg > material.color_hue > hash of name
        from kenforma.color.oklch import random_part_hue
        final_hue = (
            color_hue
            if color_hue is not None
            else self._material.color_hue
            if self._material.color_hue is not None
            else random_part_hue(seed=name)
        )
        if final_hue != self._material.color_hue:
            self._material = Material(
                name      = self._material.name,
                albedo    = self._material.albedo,
                metallic  = self._material.metallic,
                roughness = self._material.roughness,
                ior       = self._material.ior,
                clearcoat = self._material.clearcoat,
                density   = self._material.density,
                color_hue = final_hue,
            )

        # Feature tree — ordered list of top-level nodes
        self._features: list[FeatureNode] = []
        # String-form suppress calls that missed, while a file runs.
        # Empty once the name is claimed or the runner has raised.
        self._pending_suppress: list[str] = []
        # Nodes the file's ``suppress("name")`` set. Chrome does not
        # write this. Identity, so two features can share a name.
        self._file_suppressed_ids: set[int] = set()

        # Occurrence index. Integer keys are positions in
        # ``_features`` (iteration yields those positions). A unique
        # name still resolves through ``index[name]`` /
        # ``index.get(name)``. ``index.get`` on a repeated name
        # returns the first occurrence and does not raise;
        # ``index[name]`` raises AmbiguousFeatureName.
        self._feature_index = OccurrenceFeatureIndex()

        # Auto-naming counters
        self._counters: dict[str, int] = {}

        # Undo / redo stacks (snapshot-based). Each entry is a state dict
        # produced by ``_snapshot_state()``. Bounded by ``_UNDO_MAX_DEPTH``
        # to keep memory predictable for big parts; oldest entries are
        # dropped when the limit is exceeded.
        # Labels are a parallel list, not a key on the snapshot: a hash
        # that walked snapshot contents would otherwise see them, and
        # ``_restore_state`` adopts ``snapshot['features']`` by reference.
        # ``None`` is an entry pushed outside ``undo_group``.
        self._undo_stack: list[dict] = []
        self._redo_stack: list[dict] = []
        self._undo_labels: list[Optional[str]] = []
        self._redo_labels: list[Optional[str]] = []
        # UI-only observers. Not a public API; clones start empty.
        self._history_changed_hooks: list = []
        self._undo_group_depth: int = 0
        self._undo_group_label: Optional[str] = None
        self._undo_group_dirty: bool = False
        # Parallel to each other, newest at the end. Exit must be
        # last-in, first-out. A clone drops both; an open group on
        # the source is not an open group on the copy.
        self._undo_group_tokens: list[object] = []
        self._undo_group_savepoints: list[dict] = []

        # Named-face registry (Phase D1). Rebuilt from scratch via
        # propagate_all. During a ``source_run`` the rebuild is deferred
        # until the first read or the run's exit; elsewhere it still
        # runs on every ``_register_feature``. Public ``_face_registry``
        # / ``_registration_registry`` are lazy properties over these
        # stores so every reader flushes first.
        from kenforma.geometry import FaceRegistry as _FaceRegistry
        self._face_registry_dirty: bool = False
        self._face_registry_store: _FaceRegistry = _FaceRegistry()
        # Back-reference so NamedFace.edges can walk to the OCC compound
        # via face._registry._part. The registry's _part stays None when
        # the registry is constructed standalone in tests.
        self._face_registry_store._part = self
        self._registration_registry_store = None
        # Cheap pick-cache generation. Bumped in `_rebuild_face_registry`
        # and `_install_restored_state` only (suppress, rollback, undo,
        # redo, undo_group abort). Public as `face_registry_token`.
        self._face_registry_token: int = 0
        # Aliases whose faces left the published registry (suppress).
        # R2 owner lookup still needs identifier ← alias.
        self._inactive_face_aliases: dict[str, str] = {}

        # Declared datums (Phase D5.1), letter → Datum. Owned by the
        # Part rather than the registry: the registry is thrown away
        # and rebuilt on every feature registration, and an alias that
        # no longer resolves is dropped silently — right for a display
        # name, catastrophic for a datum. The table survives the
        # rebuild untouched and ``validate_datum_table`` re-checks it
        # afterwards instead.
        self._datums: dict = {}

        # Declared Y14.5 §4.24 datum targets, ``(letter, index) →
        # DeclaredDatumTarget``. Owned by the Part for the datum
        # table's reason: a target is a fact about the geometry,
        # not about one sheet. The 3D overlay consumes this
        # table; the sheet ``DatumTarget`` annotation stays the
        # 2D consume.
        self._datum_targets: dict = {}

        # Declared geometric tolerances (Phase D7.1), a list rather than
        # a keyed table: a located hole normally carries both a position
        # tolerance and a perpendicularity one, and there is no letter to
        # key them by. Owned by the Part for the datum table's reason,
        # and re-checked by ``validate_tolerance_table`` after each
        # registry rebuild rather than re-applied.
        self._tolerances: list = []

        # Declared size/location dimensions (D7 dimensions-only
        # dataset). Owned by the Part for the tolerance table's
        # reason. Not written to STEP — Q3 forbids a dimensions-only
        # *export*; the table is what the sheet consume reads.
        self._dimensions: list = []

        # One rigid placement of the finished solid, in part space.
        # Applied after build. Not a FeatureNode. Identity by default.
        import numpy as _np
        self._pose = _np.eye(4, dtype=_np.float64)

        # Named configurations. A new part, and any file that never
        # calls the configuration API, is a single Default row.
        self._init_configurations()
        self._init_freeze()
        self._init_display_states()
        self._init_library_features()

        # Custom properties (A14). Old pickles lack ``_properties``;
        # ``_migrate_properties`` fills an empty table.
        self._init_properties()

        # Establish standard reference geometry
        self._init_reference_geometry()

        self._external_references: list = []

    def __copy__(self):
        """Shallow copy with a fresh occurrence index.

        The default copy shares ``_feature_index`` and, when the index
        itself is copied, binds every name twice. Rebuilding from
        ``_features`` leaves a unique name unique.
        """
        clone = self.__class__.__new__(self.__class__)
        clone.__dict__.update(self.__dict__)
        clone._feature_index = OccurrenceFeatureIndex(
            getattr(clone, '_features', ()))
        return clone

    def __setstate__(self, state):
        """Restore pickle state and re-attach copy-on-write watches.

        ``FeatureNode.__getstate__`` drops ``_owning_part_ref``, so an
        unpickled Part would otherwise have COW off. Every live node
        is re-watched, which also rebinds ``Sketch._part_ref`` (dropped
        by ``Sketch.__getstate__``). A pickle from before the
        deferred-registry stores used ``_face_registry`` /
        ``_registration_registry``; those values move into the store
        keys when the new keys are absent. ``_face_registry_dirty``
        defaults to True when there is no store. ``FaceRegistry._part``
        is rebound after that.
        """
        self.__dict__.update(state)
        data = self.__dict__
        if '_face_registry_store' not in data:
            data['_face_registry_store'] = data.pop('_face_registry', None)
        if '_registration_registry_store' not in data:
            data['_registration_registry_store'] = data.pop(
                '_registration_registry', None)
        if '_face_registry_dirty' not in data:
            data['_face_registry_dirty'] = (
                data.get('_face_registry_store') is None)
        store = data.get('_face_registry_store')
        if store is not None:
            store._part = self
        registration = data.get('_registration_registry_store')
        if registration is not None:
            registration._part = self
        for node in data.get('_features') or ():
            self._watch_node(node)
        self._migrate_configurations()
        self._migrate_reference_geometry()
        self._migrate_properties()
        self._migrate_freeze()
        self._migrate_display_states()
        self._migrate_library_features()
        data.setdefault('_derived_source', None)
        data.setdefault('_external_references', [])
        from kenforma.part._derived_sketch import validate_derived_from
        validate_derived_from(self)

    def _init_reference_geometry(self) -> None:
        """Create standard reference planes and axes."""
        self.XY_plane = ReferencePlane('XY_plane', SketchPlane.XY)
        self.XZ_plane = ReferencePlane('XZ_plane', SketchPlane.XZ)
        self.YZ_plane = ReferencePlane('YZ_plane', SketchPlane.YZ)

        self.origin = (0.0, 0.0, 0.0)  # SI
        self.axis = _Axes()
        # Angled datum planes. Not features: the hash moves only when a
        # sketch sits on one, and only because that sketch stores the
        # plane. Visibility stays in the overlay.
        self._datum_planes: dict[str, ReferencePlane] = {}
        # User reference geometry (SW 2026 §23.7). Feature-tree datums:
        # suppressible, editable, and saved. Old pickles lack these
        # keys; ``_migrate_reference_geometry`` fills them.
        self._datum_axes: dict[str, ReferenceAxis] = {}
        self._datum_points: dict[str, ReferencePoint] = {}
        self._datum_csys: dict[str, CoordinateSystem] = {}

    @property
    def datum_planes(self) -> tuple:
        """Angled datum planes, in the order they were built."""
        return tuple(self._datum_planes.values())

    @property
    def reference_axes(self) -> tuple:
        """User reference axes, in the order they were built."""
        return tuple((getattr(self, '_datum_axes', {}) or {}).values())

    @property
    def reference_points(self) -> tuple:
        """User reference points, in the order they were built."""
        return tuple((getattr(self, '_datum_points', {}) or {}).values())

    @property
    def coordinate_systems(self) -> tuple:
        """User coordinate systems, in the order they were built."""
        return tuple((getattr(self, '_datum_csys', {}) or {}).values())

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def geometry_hash(self) -> str:
        """``'sha256:...'`` over this part's evaluated geometry.

        Deterministic across processes and platforms, blind to source
        formatting, and moving when and only when the geometry does —
        so a pin that records it detects a real change and ignores a
        reformat. ``docs/phase-d1-named-faces-design.md`` §C4.

        Computed on demand rather than cached: a Part is mutable
        (``part.undo()``, a later feature), and a stale hash is worse
        than a recomputed one. The cost is a walk of the feature tree,
        no OpenCASCADE involved.

        For "which drawings does this change affect", use
        :func:`kenforma.geometry.geometry_hash_components`, which
        returns the per-feature and per-face hashes this is composed
        from.
        """
        from kenforma.geometry import part_geometry_hash
        self._ensure_face_registry()
        return part_geometry_hash(self)

    @property
    def classification(self):
        """This part's export-control classification.

        A :class:`kenforma.runner.Classification`, read from the
        ``# Classification:`` header of the .kenforma file the part came
        from, and attached by :class:`~kenforma.runner.KenformaRunner`
        when it builds the part. A Part constructed directly — in a
        test, or by code that never went through a file — has no header
        to read and is UNCONTROLLED.

        Read-only on purpose: a part's control status comes from its
        file, not from whoever is holding the object. The runner writes
        the backing ``_classification`` attribute.

        This exists because the gates that need it could not reach it.
        ``export_step`` refused ITAR parts by reading ``_classification``,
        but nothing outside tests ever set it, so every real export of
        an ITAR part went through ungated — the classification was on
        the RunResult, which the export path never sees.
        """
        from kenforma.runner import Classification
        value = getattr(self, '_classification', None)
        return value if value is not None else Classification.UNCONTROLLED

    @property
    def name(self) -> str:
        return self._name

    @property
    def part_number(self) -> Optional[str]:
        """The part number an assembly BOM quotes, or ``None``.

        Set at construction and read-only afterwards, like ``name`` and
        for the same reason: it identifies the part, and a drawing that
        was rendered against one number must not find another one on the
        same object later. A setter can be added when something needs to
        edit it; going the other way would be a breaking change.

        Kenforma imposes no format. Organisations number parts
        differently and none of the schemes is more correct than the
        others, so this is a string the author chooses and the BOM
        prints verbatim.
        """
        return self._part_number

    @property
    def description(self) -> Optional[str]:
        """The BOM description line for this part, or ``None``.

        The prose a vendor reads next to the part number — "BRACKET,
        MOUNTING, 6061-T6". Read-only for the same reason as
        ``part_number``.
        """
        return self._description

    @staticmethod
    def _check_metadata(value: Optional[str], field: str) -> Optional[str]:
        """``None`` or a non-blank string, or raise.

        A blank string is refused rather than stored, because a BOM cell
        holding ``''`` and one holding ``None`` render the same and mean
        different things — "this part has no number" versus "someone
        meant to fill this in". ``None`` is the way to say the first, so
        the second stays available to mean a mistake.
        """
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError(
                f"Part({field}=...) must be a string or None, not "
                f"{type(value).__name__}."
            )
        if not value.strip():
            raise ValueError(
                f"Part({field}=...) is blank. Omit it, or pass None, to "
                f"say this part has none."
            )
        return value

    @property
    def units(self) -> UnitSystem:
        return self._units

    @property
    def material(self) -> Material:
        return self._material

    @material.setter
    def material(self, mat: Material) -> None:
        self._material = mat

    @property
    def registry(self) -> ColorRegistry:
        return self._registry

    @property
    def features(self) -> list[FeatureNode]:
        """All feature tree nodes in creation order."""
        return list(self._features)

    @property
    def n_features(self) -> int:
        return len(self._features)

    # ── Bounding box ──────────────────────────────────────────────────────────

    def bbox_si(self) -> tuple[tuple[float, float, float],
                                tuple[float, float, float]]:
        """
        Compute an approximate axis-aligned bounding box for the part in
        SI metres. Walks the feature tree and unions per-feature extents.

        Returns
        -------
        ((min_x, min_y, min_z), (max_x, max_y, max_z))
            All values in metres. If the part has no geometry-producing
            features, returns ((0,0,0), (0,0,0)).

        Notes
        -----
        Subtractive features (cut_extrude, cut_revolve, hollow sweeps) do
        not shrink the bbox — they only ever cut into existing material.
        Patterns are not yet expanded and are treated as no-ops here.

        This is approximate: revolves around non-Z axes use perpendicular-
        distance projection which is exact for a single sketch corner but
        slightly over-estimates the axial extent. Good enough for camera
        framing; not collision detection.

        The box is posed (``_pose`` applied to the eight corners). Part-local
        queries use :meth:`_unposed_bbox_si`.
        """
        lo, hi = self._unposed_bbox_si()
        return self._posed_aabb(lo, hi)

    def _unposed_bbox_si(self) -> tuple[tuple[float, float, float],
                                        tuple[float, float, float]]:
        """Feature-tree AABB in part-local metres, ignoring ``_pose``."""
        BIG = 1e18
        lo = [ BIG,  BIG,  BIG]
        hi = [-BIG, -BIG, -BIG]

        for f in self.active_features:
            fbb = self.feature_bbox_si(f, include_subtractive=False)
            if fbb is None:
                continue
            (fl, fh) = fbb
            for i in range(3):
                if fl[i] < lo[i]: lo[i] = fl[i]
                if fh[i] > hi[i]: hi[i] = fh[i]

        if lo[0] > hi[0]:
            return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        return ((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))

    def _posed_aabb(self, lo, hi):
        """Loose 8-corner AABB of ``(lo, hi)`` under ``_pose``."""
        import numpy as np
        pose = getattr(self, '_pose', None)
        if pose is None or np.array_equal(pose, np.eye(4)):
            return (tuple(lo), tuple(hi))
        xs, ys, zs = (lo[0], hi[0]), (lo[1], hi[1]), (lo[2], hi[2])
        R = pose[:3, :3]
        t = pose[:3, 3]
        corners = [
            R @ np.array((x, y, z), dtype=float) + t
            for x in xs for y in ys for z in zs
        ]
        pts = np.stack(corners, axis=0)
        return (
            (float(pts[:, 0].min()), float(pts[:, 1].min()),
             float(pts[:, 2].min())),
            (float(pts[:, 0].max()), float(pts[:, 1].max()),
             float(pts[:, 2].max())),
        )

    @property
    def pose(self):
        """The 4×4 SI placement of the finished solid. Default identity."""
        return _copy_pose(getattr(self, '_pose', None))

    def set_pose(self, tx, ty=None, tz=None, rx=None, ry=None, rz=None) -> 'Part':
        """One rigid placement of the finished solid, in part space.

        tx, ty, tz — length Quantity (same contract as PartInstance.set_pose).
        rx, ry, rz — angle Quantity, optional, default zero.
        Rotation is R = Rx·Ry·Rz (column vectors: Z first, then Y, then
        X, about fixed axes), same as PartInstance.set_pose
        ("applied Z→Y→X, extrinsic").
        A second call replaces the first. Returns self.

        A single 4×4 SI ndarray may be passed as ``tx`` (``ty`` through
        ``rz`` omitted). Scale or shear raises ``FeatureBuildError``.
        """
        import numpy as np
        from kenforma.units import meter as _m, radian as _rad
        from kenforma.assembly import _angle_to_radians

        matrix = _as_pose_matrix(tx)
        if matrix is not None:
            if any(slot is not None for slot in (ty, tz, rx, ry, rz)):
                raise TypeError(
                    "Part.set_pose(transform) takes one 4×4 matrix; "
                    "do not pass ty, tz, rx, ry, or rz."
                )
            T = require_rigid_pose(matrix)
            self._push_undo()
            self._pose = T
            return self
        if ty is None or tz is None:
            raise TypeError(
                "Part.set_pose(tx, ty, tz, ...) requires three length "
                "Quantities (e.g. 1.0 * mm)."
            )

        def _len_to_si(v, name):
            if not isinstance(v, pint.Quantity):
                raise TypeError(
                    f"Part.set_pose({name}=...) requires a length "
                    f"Quantity (e.g. 1.0 * mm), got {type(v).__name__}."
                )
            try:
                si = float(v.to(_m).magnitude)
            except pint.DimensionalityError:
                raise TypeError(
                    f"Part.set_pose({name}=...) requires a length "
                    f"Quantity (e.g. 1.0 * mm); got a Quantity with "
                    f"non-length dimensionality."
                ) from None
            if not math.isfinite(si):
                unit = f'{v.units:~}'
                raise ValueError(
                    f"Part.set_pose({name}=...) must be finite, "
                    f"got {v.magnitude} {unit}."
                )
            return si

        t_si = [
            _len_to_si(tx, 'tx'),
            _len_to_si(ty, 'ty'),
            _len_to_si(tz, 'tz'),
        ]
        zero_rad = 0.0 * _rad
        angles = []
        for value, slot in (
                (rx, 'rx'), (ry, 'ry'), (rz, 'rz')):
            qty = zero_rad if value is None else value
            rad = _angle_to_radians(
                qty, _method=f'Part.set_pose({slot})')
            if not math.isfinite(rad):
                unit = f'{qty.units:~}'
                raise ValueError(
                    f"Part.set_pose({slot}=...) must be finite, "
                    f"got {qty.magnitude} {unit}."
                )
            angles.append(rad)
        rx_rad, ry_rad, rz_rad = angles

        from kenforma.assembly import _rot_x, _rot_y, _rot_z
        R = _rot_x(rx_rad) @ _rot_y(ry_rad) @ _rot_z(rz_rad)
        T = np.eye(4, dtype=np.float64)
        T[:3, :3] = R
        T[:3, 3] = t_si
        T = require_rigid_pose(T)
        self._push_undo()
        self._pose = T
        return self

    def feature_bbox_si(
        self,
        feature: 'FeatureNode',
        *,
        include_subtractive: bool = True,
    ) -> Optional[tuple[tuple[float, float, float],
                         tuple[float, float, float]]]:
        """
        Compute an approximate AABB in SI metres for a single feature.

        Parameters
        ----------
        feature
            The FeatureNode to bound.
        include_subtractive
            When True (default), returns the bbox of a cut feature as if
            it were additive — i.e. the volume the cut would occupy.
            This is what build-order analysis needs: "where does this cut
            sweep through, and is something later refilling that region?"
            When False (the bbox_si() use case), subtractive features
            return None — they don't grow the part bbox.

        Returns
        -------
        ((min_x, min_y, min_z), (max_x, max_y, max_z)) or None
            Returns None for sketches, patterns/mirrors (not yet expanded),
            and features whose source sketch can't be resolved.

        Notes
        -----
        Sketch resolution uses the part's full feature list — even
        suppressed sketches participate so this method works for
        rollback / suppression analysis.

        A sweep with ``params['spine']`` follows that open path
        (line, line chain, polyline, or arc) in world space and
        grows by the tube radius. Without a spine it stays the
        straight +Z frustum at the origin.
        """
        # ── Sketch lookup (same as bbox_si's older logic) ─────────────────────
        from kenforma.part._derived_sketch import PROFILE_SKETCH_KINDS

        sk_lookup = {}
        for f in self._features:
            if f.kind in PROFILE_SKETCH_KINDS:
                sk_obj = f.params.get('sketch')
                pl_obj = f.params.get('plane_obj')
                if sk_obj is not None:
                    sk_lookup[sk_obj.name] = (sk_obj, pl_obj)
                sk_lookup[f.name] = (sk_obj, pl_obj)

        def _resolve_sketch(ref):
            if ref is None: return None, None
            if isinstance(ref, str): return sk_lookup.get(ref, (None, None))
            return ref, None

        def _project(plane_obj, x, y):
            from kenforma.geometry.sketch_frame import sketch_plane_frame
            frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
            if frame is not None:
                o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
                return (o[0] + x * ax[0] + y * ay[0],
                        o[1] + x * ax[1] + y * ay[1],
                        o[2] + x * ax[2] + y * ay[2])
            offset = float(getattr(plane_obj, 'offset', 0.0)) if plane_obj else 0.0
            plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
            if plane == SketchPlane.XZ: return (x, offset, y)
            if plane == SketchPlane.YZ: return (offset, x, y)
            return (x, y, offset)

        def _normal(plane_obj):
            from kenforma.geometry.sketch_frame import sketch_plane_frame
            frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
            if frame is not None:
                return frame.normal
            plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
            if plane == SketchPlane.XZ: return (0.0, 1.0, 0.0)
            if plane == SketchPlane.YZ: return (1.0, 0.0, 0.0)
            return (0.0, 0.0, 1.0)

        def _profile_xy_extents(sk):
            xs, ys = [], []
            for pl in getattr(sk, '_polylines', {}).values():
                xmin, ymin, xmax, ymax = pl.bounding_box_si()
                xs += [xmin, xmax]; ys += [ymin, ymax]
            for c in getattr(sk, '_circles', {}).values():
                xs += [c.center.x - c.radius, c.center.x + c.radius]
                ys += [c.center.y - c.radius, c.center.y + c.radius]
            for arc in getattr(sk, '_arcs', {}).values():
                xs += [arc.center.x - arc.radius, arc.center.x + arc.radius]
                ys += [arc.center.y - arc.radius, arc.center.y + arc.radius]
            if not xs:
                for pt in getattr(sk, '_points', {}).values():
                    if pt.name == 'origin':
                        continue
                    xs.append(pt.x); ys.append(pt.y)
            return xs, ys

        def _spine_xy_stations(sk):
            """Open-path stations in sketch XY — line, polyline, arc.

            Same entities ``Part._require_path`` accepts and the
            STEP / viewport sweep already follow. An arc includes
            its endpoints plus any axis-aligned extrema that sit
            on the wedge, so a 180° U-bend grows in the bulge
            direction instead of collapsing to the two ends.
            """
            pts = []
            for pl in getattr(sk, '_polylines', {}).values():
                pts.extend((float(x), float(y)) for x, y in pl.points_si)
            for ln in getattr(sk, '_lines', {}).values():
                pts.append((float(ln.start.x), float(ln.start.y)))
                pts.append((float(ln.end.x), float(ln.end.y)))
            two_pi = 2.0 * math.pi
            for arc in getattr(sk, '_arcs', {}).values():
                cx = float(arc.center.x)
                cy = float(arc.center.y)
                radius = float(arc.radius)
                start = float(arc.start_angle)
                sweep = float(arc.sweep_angle)
                for t in (0.0, 1.0):
                    ang = start + t * sweep
                    pts.append((cx + radius * math.cos(ang),
                                cy + radius * math.sin(ang)))
                if abs(sweep) < 1e-12:
                    continue
                for k in range(4):
                    theta = 0.25 * two_pi * k
                    rel = (theta - start) % two_pi
                    on_ccw = sweep > 0.0 and rel <= sweep + 1e-9
                    on_cw = sweep < 0.0 and (
                        (start - theta) % two_pi) <= abs(sweep) + 1e-9
                    if on_ccw or on_cw:
                        pts.append((cx + radius * math.cos(theta),
                                    cy + radius * math.sin(theta)))
            return pts

        kind = feature.kind
        params = feature.params or {}

        # ── Per-kind logic — same math as the previous bbox_si() body ────────
        BIG = 1e18
        lo = [ BIG,  BIG,  BIG]
        hi = [-BIG, -BIG, -BIG]
        def _add(pt):
            for i in range(3):
                if pt[i] < lo[i]: lo[i] = pt[i]
                if pt[i] > hi[i]: hi[i] = pt[i]

        is_hollow = bool(params.get('hollow', False))

        if kind == 'extrude' or (kind == 'cut_extrude'):
            if kind == 'cut_extrude' and not include_subtractive:
                return None
            sk, plane_obj = _resolve_sketch(params.get('sketch'))
            if sk is None: return None
            depth = float(params.get('depth_si') or 0.0)
            nx, ny, nz = _normal(plane_obj)
            # cut_extrude may have a direction kwarg flipping the normal
            direction = params.get('direction', None)
            if getattr(plane_obj, 'placement', None):
                # Same dots as the SDF / STEP prism: '-Y' on a 30°
                # datum is +n when -Y · n̂ > 0.5. The leading-minus
                # flip framed the opposite half-space, so iso Fit
                # clipped 4 of 8 tilted-pad corners.
                from kenforma.geometry._propagation import _prism_sign
                sign = _prism_sign(direction, (nx, ny, nz))
                if sign is None:
                    sign = 1.0
                nx, ny, nz = nx * sign, ny * sign, nz * sign
            elif direction == '-Z' or direction == '-X' or direction == '-Y':
                nx, ny, nz = -nx, -ny, -nz
            symmetric = bool(params.get('symmetric', False))
            from kenforma.geometry._propagation import two_sided_depths_si
            two_sided = two_sided_depths_si(params)
            xs, ys = _profile_xy_extents(sk)
            if not xs: return None
            for x in (min(xs), max(xs)):
                for y in (min(ys), max(ys)):
                    p0 = _project(plane_obj, x, y)
                    if two_sided is not None:
                        d1, d2 = two_sided
                        # [−d2, +d1] along the signed sketch normal.
                        pm = (p0[0] - nx * d2,
                              p0[1] - ny * d2,
                              p0[2] - nz * d2)
                        pp = (p0[0] + nx * d1,
                              p0[1] + ny * d1,
                              p0[2] + nz * d1)
                        _add(pm); _add(pp)
                    elif symmetric:
                        # spans ±depth/2 from plane
                        pm = (p0[0] - nx * depth / 2,
                              p0[1] - ny * depth / 2,
                              p0[2] - nz * depth / 2)
                        pp = (p0[0] + nx * depth / 2,
                              p0[1] + ny * depth / 2,
                              p0[2] + nz * depth / 2)
                        _add(pm); _add(pp)
                    else:
                        p1 = (p0[0] + nx * depth,
                              p0[1] + ny * depth,
                              p0[2] + nz * depth)
                        _add(p0); _add(p1)

        elif kind == 'sweep':
            if is_hollow and not include_subtractive:
                return None
            r1 = float(params.get('r_start') or 0.0)
            r2 = float(params.get('r_end')   or 0.0)
            rmax = max(r1, r2)
            spine_ref = params.get('spine')
            if spine_ref:
                # Same geometry the STEP pipe / viewport seed follow:
                # stations on the open path, expanded by the tube
                # radius. A missing spine sketch is not the origin
                # +Z frustum — that box is a lie for a bent pipe.
                sk, plane_obj = _resolve_sketch(spine_ref)
                if sk is None:
                    return None
                stations = _spine_xy_stations(sk)
                if not stations:
                    return None
                for x, y in stations:
                    p = _project(plane_obj, x, y)
                    _add((p[0] - rmax, p[1] - rmax, p[2] - rmax))
                    _add((p[0] + rmax, p[1] + rmax, p[2] + rmax))
            else:
                length = float(params.get('length_si') or 0.0)
                z0 = float(params.get('z_offset') or 0.0)
                _add((-rmax, -rmax, z0))
                _add(( rmax,  rmax, z0 + length))

        elif kind == 'revolve':
            if is_hollow and not include_subtractive:
                return None
            sk, plane_obj = _resolve_sketch(params.get('sketch'))
            if sk is None: return None
            axis_pt = params.get('axis_point') or [0.0, 0.0, 0.0]
            axis_dir = params.get('axis_dir') or [0.0, 0.0, 1.0]
            ap = (float(axis_pt[0]), float(axis_pt[1]), float(axis_pt[2]))
            ad_raw = (float(axis_dir[0]), float(axis_dir[1]), float(axis_dir[2]))
            ad_n = math.sqrt(sum(c*c for c in ad_raw)) or 1.0
            ad = (ad_raw[0]/ad_n, ad_raw[1]/ad_n, ad_raw[2]/ad_n)

            xs, ys = _profile_xy_extents(sk)
            if not xs: return None
            rmax_disk = 0.0
            axial_lo, axial_hi = float('inf'), float('-inf')
            for x in (min(xs), max(xs)):
                for y in (min(ys), max(ys)):
                    p = _project(plane_obj, x, y)
                    v = (p[0] - ap[0], p[1] - ap[1], p[2] - ap[2])
                    s = v[0]*ad[0] + v[1]*ad[1] + v[2]*ad[2]
                    perp = (v[0] - s*ad[0], v[1] - s*ad[1], v[2] - s*ad[2])
                    r = math.sqrt(perp[0]**2 + perp[1]**2 + perp[2]**2)
                    if r > rmax_disk: rmax_disk = r
                    if s < axial_lo:  axial_lo = s
                    if s > axial_hi:  axial_hi = s
            for sign_a in (axial_lo, axial_hi):
                centre = (ap[0] + sign_a*ad[0],
                          ap[1] + sign_a*ad[1],
                          ap[2] + sign_a*ad[2])
                for i in range(3):
                    ext = rmax_disk * math.sqrt(max(0.0, 1.0 - ad[i]**2))
                    if centre[i] - ext < lo[i]: lo[i] = centre[i] - ext
                    if centre[i] + ext > hi[i]: hi[i] = centre[i] + ext

        elif kind == 'loft':
            # Union of the section profiles in world space. A ruled
            # two-section loft's AABB is exactly that union; a smooth
            # three-section loft can bulge, so this is the same
            # "good enough for framing" bound the other kinds use.
            # Offset / eccentric circles show up here: the box grows
            # in the offset direction instead of staying the
            # concentric frustum. A hollow loft (cut_loft) is a
            # subtractive seed — skip it unless the caller asked
            # for cuts, the same way hollow revolve / sweep do.
            if is_hollow and not include_subtractive:
                return None
            names = list(params.get('sketches') or [])
            if len(names) < 2:
                return None
            for sketch_name in names:
                sk, plane_obj = _resolve_sketch(sketch_name)
                if sk is None:
                    return None
                xs, ys = _profile_xy_extents(sk)
                if not xs:
                    return None
                for x in (min(xs), max(xs)):
                    for y in (min(ys), max(ys)):
                        _add(_project(plane_obj, x, y))

        elif kind == 'boundary':
            # Same framing bound as loft: union of the direction-1
            # profiles in world space. Direction-2 guides can bulge
            # the skin, so this is "good enough for framing".
            names = list(params.get('dir1') or [])
            if len(names) < 2:
                return None
            for sketch_name in names:
                sk, plane_obj = _resolve_sketch(sketch_name)
                if sk is None:
                    return None
                xs, ys = _profile_xy_extents(sk)
                if not xs:
                    return None
                for x in (min(xs), max(xs)):
                    for y in (min(ys), max(ys)):
                        _add(_project(plane_obj, x, y))

        elif kind in ('pattern_circular', 'pattern_linear'):
            seed = self._feature_index.get(params.get('feature'))
            if seed is not None and seed.kind == 'loft':
                from kenforma.ui.gl.loft_sdf import rotated_loft_aabb
                box = rotated_loft_aabb(self, feature, seed)
                if box is not None:
                    return box

        elif kind == 'import_step':
            from kenforma.geometry.step_import import imported_node_bbox_si
            return imported_node_bbox_si(self, feature)

        elif kind == 'import_iges':
            from kenforma.geometry.iges_import import imported_iges_node_bbox_si
            return imported_iges_node_bbox_si(self, feature)

        else:
            # sketch, mirror, pattern_*, union/difference/intersection, etc.
            # These either have no spatial footprint of their own or
            # reference another feature whose bbox is already captured.
            return None

        if lo[0] > hi[0]:
            return None
        return ((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))

    # ── Auto-naming ───────────────────────────────────────────────────────────

    def _held_names(self, ref) -> set:
        """Names a sketch argument already carries, before it is registered.

        A ``@part.sketch`` wrapper is not in ``_features`` until the
        feature method calls it. The name on the wrapper is still
        taken: an unnamed extrude of a sketch called ``Boss1`` must
        not become a second ``Boss1``. Looking the name up does not
        call the sketch. A wrapped-section refusal uses
        :meth:`_next_auto_name` and does not move the counter. A
        failure after :meth:`_auto_name` still does.
        """
        if ref is None:
            return set()
        if isinstance(ref, (list, tuple)):
            names: set = set()
            for item in ref:
                names |= self._held_names(item)
            return names
        if isinstance(ref, str):
            return {ref} if ref else set()
        names = set()
        sketch_name = getattr(ref, '_sketch_name', None)
        if isinstance(sketch_name, str) and sketch_name:
            names.add(sketch_name)
        if isinstance(ref, Sketch):
            sk_name = getattr(ref, 'name', None)
            if isinstance(sk_name, str) and sk_name:
                names.add(sk_name)
        return names

    def _auto_name(self, prefix: str, *held) -> str:
        """Next ``{prefix}{n}`` that no feature or sketch already holds.

        The choice is :func:`kenforma.part.feature_names.consume_auto_name`,
        which is also what :func:`~kenforma.part.feature_names.next_auto_name`
        predicts without consuming. The counter still starts at 1 and
        still advances by one when the candidate is free, so a part
        that never reuses a name gets the same ``Boss1``, ``Boss2``,
        … sequence it always has. A name a feature or a sketch
        already uses is skipped: an explicit ``Boss1`` followed by an
        unnamed extrude is ``Boss2``, not a second ``Boss1``. ``held``
        is the sketch argument of this call, whose name is taken even
        though the sketch is registered a few lines later. A call that
        passes ``name=`` does not reach here, so it does not increment
        the counter.
        """
        extra = []
        for item in held:
            extra.extend(self._held_names(item))
        return consume_auto_name(self, prefix, *extra)

    def _next_auto_name(self, prefix: str, *held) -> str:
        """The name :meth:`_auto_name` would assign, without moving the counter."""
        extra = []
        for item in held:
            extra.extend(self._held_names(item))
        return next_auto_name(self, prefix, *extra)

    def _name_planar_feature(self, name, prefix, *held, refs, verb):
        """Name a planar feature only after the wrapped-section refusal.

        The refusal sentence uses :func:`next_auto_name`. ``_auto_name``
        runs only when every ref is accepted, so a refused wrapped
        call does not spend ``Boss1``.
        """
        feature_name = name or self._next_auto_name(prefix, *held)
        for ref in refs:
            if ref is None:
                continue
            self._refuse_wrapped(ref, feature=feature_name, verb=verb)
        if name is None:
            return self._auto_name(prefix, *held)
        return name

    def _register_feature(self, node: FeatureNode, *, before=None) -> FeatureNode:
        """Add a feature node to the tree and index."""
        claimed = self._pending_suppress_claimed_by(node)
        if claimed is not None:
            raise FeatureNameError(
                f"Suppress {claimed!r} after the feature is defined."
            )
        # The UI groups a live node by the call that made it. The
        # stamp is the outermost public method on the stack (``hole``
        # while ``hole`` is inside ``cut_extrude``). A node that
        # already carries one — a user sketch, an internal helper —
        # keeps it. The field is not in ``params``, so the geometry
        # hash and STEP export do not move.
        if not getattr(node, 'method', ''):
            node.method = _outer_part_method()
        if node.kind == 'loft':
            n_guides = len(Part._flatten_loft_guides(
                (node.params or {}).get('guides')))
            if n_guides > 2:
                raise ValueError(
                    Part._loft_too_many_guides_message(node.name, n_guides))
        insert_at = None
        if before is not None:
            anchor = self._resolve_config_feature(before)
            insert_at = self._features.index(anchor)
            if self._index_is_frozen(insert_at):
                raise ValueError(
                    f"Cannot edit '{anchor.name}': the feature is frozen.")
        self._bind_sketch_part_ref(node)
        self._rebuild_feature_close_to_model(node)
        # Snapshot pre-mutation state so this addition is undoable.
        self._push_undo()
        if insert_at is None:
            self._features.append(node)
        else:
            self._features.insert(insert_at, node)
        self._feature_index = OccurrenceFeatureIndex(self._features)
        # Duplicate names stay legal. The warning names both (or
        # every) feature and its position; it does not raise.
        warn_duplicate_feature_name(self, node.name, stacklevel=3)
        # During a .kenforma run the registry is marked dirty and
        # rebuilt on the first read (named-face lookup, alias,
        # face_registry_token, …) or when source_run exits. The
        # test-only force_full_registry_rebuild switch, and any
        # call outside a file, keep the old per-register rebuild.
        if force_full_registry_rebuild_enabled() or not in_source_run():
            self._rebuild_face_registry()
        else:
            self._mark_face_registry_dirty()
        self._watch_node(node)
        self._record_config_factory(node)
        return node

    def _watch_node(self, node: FeatureNode) -> None:
        """Attach copy-on-write hooks so history survives in-place edits."""
        raw = node.params if isinstance(node.params, dict) else {}
        if not isinstance(raw, _HistoryAwareParams):
            object.__setattr__(node, 'params', _HistoryAwareParams(node, raw))
        children = getattr(node, 'children', None)
        if not isinstance(children, _HistoryAwareChildren):
            object.__setattr__(
                node, 'children',
                _HistoryAwareChildren(node, children or ()),
            )
        node._owning_part_ref = weakref.ref(self)
        self._bind_sketch_part_ref(node)

    def _bind_sketch_part_ref(self, node: FeatureNode) -> None:
        """Rebind ``Sketch._part_ref`` after load. Pickle drops it.

        ``rebuild_close_to_model`` re-projects only when this ref is
        set. ``_register_feature`` then refuses :data:`MSG_STALE` if
        the stored edges are missing or have changed.
        """
        if getattr(node, 'kind', None) != 'sketch':
            return
        sketch = (node.params if isinstance(node.params, dict) else {}).get(
            'sketch')
        if not isinstance(sketch, Sketch):
            return
        sketch._part_ref = weakref.ref(self)
        plane = (node.params or {}).get('plane_obj')
        if plane is not None:
            sketch._plane_ref = plane

    def _rebuild_feature_close_to_model(self, node: FeatureNode) -> None:
        """Re-project close-to-model edges after a sketch is attached.

        ``__setstate__`` only rebinds ``_part_ref`` — a pickle load
        must not evaluate named edges. Registering a sketch on a live
        part re-validates: missing or changed edges raise
        :data:`MSG_STALE` so a stale frozen copy is never kept.
        """
        if getattr(node, 'kind', None) != 'sketch':
            return
        sketch = (node.params if isinstance(node.params, dict) else {}).get(
            'sketch')
        if not isinstance(sketch, Sketch):
            return
        if not getattr(sketch, '_close_to_model_edges', None):
            return
        if getattr(sketch, '_close_to_model_validated', False):
            return
        from kenforma.sketch._close_to_model import rebuild_close_to_model
        rebuild_close_to_model(sketch)

    def _mark_face_registry_dirty(self) -> None:
        """Note that published / registration registries are stale."""
        self._face_registry_dirty = True
        note_dirty_part(self)

    def _ensure_face_registry(self) -> None:
        """Rebuild the face registries if a register call skipped it."""
        if getattr(self, '_rebuilding_face_registry', False):
            return
        if getattr(self, '_face_registry_dirty', False):
            self._rebuild_face_registry()

    def _rebuild_face_registry(self) -> None:
        """Rebuild the face registry from the current active feature list.

        Preserves aliases and per-face colours across rebuilds: both
        maps are extracted from the old registry, the new registry is
        built fresh, and any entry whose identifier survives is
        reapplied. A retired alias is carried in
        ``_inactive_face_aliases`` until its identifier returns.
        """
        from kenforma.geometry._propagation import propagate_all
        if getattr(self, '_rebuilding_face_registry', False):
            return
        # Nested ensure (hash / named-face during propagate) must not
        # recurse. Dirty is cleared up front like main so a later
        # datum/tolerance raise leaves the already-bumped token
        # readable. Linked-curve refusal sets dirty again.
        self._rebuilding_face_registry = True
        try:
            self._face_registry_dirty = False
            # Read the raw store. The public property would ensure, and
            # a snapshot / rebuild must not depend on that.
            store = getattr(self, '_face_registry_store', None)
            old_aliases = dict(store.aliases()) if store is not None else {}
            old_colors = dict(store.colors()) if store is not None else {}

            # Fresh propagation. Published faces skip suppressed and
            # skipped features. Registration still sees every feature,
            # so a fillet after a suppress line can name a skipped face.
            self._face_registry = propagate_all(self)
            self._bump_face_registry_token()
            self._registration_registry = propagate_all(
                self, include_inactive=True)

            # Reapply aliases that still point to live identifiers.
            # Seed from the previous retired map so a second rebuild
            # (suppress Boss1, then Pad1) still names the owner. Call
            # set_alias again when the identifier returns (unsuppress).
            inactive_aliases = {}
            prior_inactive = dict(getattr(self, '_inactive_face_aliases', {}) or {})
            for alias, identifier in {**prior_inactive, **old_aliases}.items():
                if identifier in self._face_registry:
                    try:
                        self._face_registry.set_alias(identifier, alias)
                    except Exception:
                        # If the alias is no longer valid (shouldn't happen
                        # since we just verified the identifier is in the
                        # registry), drop it silently.
                        inactive_aliases[alias] = identifier
                else:
                    inactive_aliases[alias] = identifier
            self._inactive_face_aliases = inactive_aliases

            for identifier, rgb in old_colors.items():
                if identifier in self._face_registry:
                    try:
                        self._face_registry.set_color(identifier, rgb)
                    except Exception:
                        pass

            # Declared datums are re-checked, never re-applied and never
            # dropped (design doc D5-4, D5-5). If the feature just added
            # consumed or split a datum's face, this raises — loudly, here,
            # rather than leaving a drawing citing a datum that references
            # nothing. A no-op for a part with no datums.
            #
            # The one exception is suppression, which suspends rather than
            # raising because the face is coming back (Andrew, 2026-09-08);
            # ``suppress`` below is the caller that reaches it.
            from kenforma.geometry.datum import validate_datum_table
            validate_datum_table(self)
            self._refresh_reference_geometry()

            # And declared tolerances, on the same terms and for a reason
            # with one thing added: a drawing missing a datum symbol is
            # visibly missing one, while a part whose position tolerance
            # quietly stopped applying to a hole looks exactly like a part
            # that never had one.
            from kenforma.geometry.tolerance import validate_tolerance_table
            validate_tolerance_table(self)
            self._refresh_live_converts()
            try:
                compound = self._refresh_linked_curves()
                if compound is None:
                    return
                # Linked sketches just moved. Re-propagate so an extrude
                # or cut that consumes them updates its faces, then keep
                # the downstream evaluate compound on the new store.
                self._face_registry = propagate_all(self)
                self._bump_face_registry_token()
                self._registration_registry = propagate_all(
                    self, include_inactive=True)
                inactive_aliases = {}
                prior_inactive = dict(getattr(self, '_inactive_face_aliases', {}) or {})
                for alias, identifier in {**prior_inactive, **old_aliases}.items():
                    if identifier in self._face_registry:
                        try:
                            self._face_registry.set_alias(identifier, alias)
                        except Exception:
                            inactive_aliases[alias] = identifier
                    else:
                        inactive_aliases[alias] = identifier
                self._inactive_face_aliases = inactive_aliases
                for identifier, rgb in old_colors.items():
                    if identifier in self._face_registry:
                        try:
                            self._face_registry.set_color(identifier, rgb)
                        except Exception:
                            pass
                store = getattr(self, '_face_registry_store', None)
                if store is not None and compound is not None:
                    store._cached_compound = compound
            except Exception:
                self._face_registry_dirty = True
                raise
        finally:
            self._rebuilding_face_registry = False

    def _refresh_linked_curves(self) -> None:
        """Re-derive linked sketch curves from their source face or body.

        All sketches are planned first, then committed together. A
        refusal restores every linked sketch and leaves the face
        registry dirty.
        """
        from kenforma.sketch._linked import refresh_all_linked_curves
        return refresh_all_linked_curves(self)

    def _refresh_live_converts(self) -> None:
        """Re-derive live converted sketch entities from source edges.

        A missing source raises rather than keeping the last
        projected geometry.
        """
        from kenforma.sketch._convert import (
            live_convert_entities, rebuild_live_converts,
        )
        for node in getattr(self, '_features', ()) or ():
            if getattr(node, 'kind', None) != 'sketch':
                continue
            sketch = (getattr(node, 'params', None) or {}).get('sketch')
            if sketch is None or not live_convert_entities(sketch):
                continue
            rebuild_live_converts(sketch, self)

    def _bump_face_registry_token(self) -> None:
        self._face_registry_token = int(
            getattr(self, '_face_registry_token', 0)) + 1

    @property
    def _face_registry(self):
        """Published named-face registry. Every read flushes a deferral."""
        self._ensure_face_registry()
        return getattr(self, '_face_registry_store', None)

    @_face_registry.setter
    def _face_registry(self, value) -> None:
        self._face_registry_store = value

    @property
    def _registration_registry(self):
        """Registration registry (includes inactive). Flushes first."""
        self._ensure_face_registry()
        return getattr(self, '_registration_registry_store', None)

    @_registration_registry.setter
    def _registration_registry(self, value) -> None:
        self._registration_registry_store = value

    @property
    def face_registry(self):
        """Published named-face registry, rebuilt if a register deferred it."""
        self._ensure_face_registry()
        return self._face_registry_store

    @property
    def face_registry_token(self) -> int:
        """Cheap generation counter for the published face registry.

        Bumped when the registry is rebuilt or a snapshot is installed
        (undo / redo / rollback / suppress). Pick caches consult this
        before computing ``geometry_hash``. A dirty deferred rebuild
        is flushed first so the token matches the faces a caller
        would now read.
        """
        self._ensure_face_registry()
        return int(getattr(self, '_face_registry_token', 0))

    def get_feature(self, name: str) -> Optional[FeatureNode]:
        """Look up a feature by name or by occurrence stem.

        A name that occurs once returns that feature, as it always
        has. ``Rib.occ_2`` returns that ranked occurrence. A bare
        name that occurs more than once raises
        :class:`AmbiguousFeatureName`; the message lists the stems
        that do resolve (``'Rib'``, ``'Rib.occ_2'``). A sketch that
        shares a name with one other feature does not count:
        ``get_feature('Base')`` is the extrude, and
        ``lookup_sketch`` is the sketch. Building does not come
        through here: ``_feature_index.get`` is the soft lookup and
        returns the first occurrence.
        """
        try:
            return self._feature_index[name]
        except KeyError:
            return None

    def check(self) -> list[str]:
        """Validation findings for this part. Does not raise.

        Duplicate feature names come first: each repeated name, and
        every feature that carries it, with its position in the
        feature list. Build-order findings follow — the same list
        ``kenforma check`` appends for a part file.
        """
        from kenforma.build_order import check_build_order
        return check_build_order(self)

    # ── Named-face public API (Phase D1) ──────────────────────────────────────

    def named_bodies(self) -> tuple:
        """Live body names implied by the feature tree.

        A single fused solid is named after the first additive
        feature. ``union(..., merge=False)``, ``split``,
        ``move_body(..., copy=True)``, ``delete_body``, and
        ``intersect`` update the list. No OpenCASCADE.
        """
        from kenforma.part.multibody import named_bodies
        return named_bodies(self)

    def named_faces(self) -> list:
        """All ACTIVE named faces on the current B-rep. Sorted by identifier.

        Returns a list of ``NamedFace`` instances. ACTIVE means the face
        is currently on the B-rep boundary — has not been split, removed,
        absorbed by a boolean, or merged into another face.
        """
        self._ensure_face_registry()
        return self._face_registry.active_faces()

    def all_named_faces(self) -> list:
        """Every named face the part has ever known about, regardless of
        status. Used for debugging propagation."""
        self._ensure_face_registry()
        return self._face_registry.all_faces()

    def named_face(self, name_or_alias: str):
        """Look up a named face by identifier or alias.

        Raises ``KeyError`` if neither matches, or ``FaceNotActiveError``
        with a precise diagnostic if the face exists but isn't ACTIVE
        (was split, removed, absorbed, or merged).

        **One miss gets a reason rather than a bare key**: an identifier
        whose leading segment names a feature nothing builds — a
        boolean — cannot resolve, and saying so is the
        difference between "you spelled it wrong" and "kenforma does not
        build this yet". Before ``propagate_mirror`` learned to stop
        naming, ``Mir.Boss.top`` resolved to a face that was not on the
        solid; the honest failure needs to say why it now does not, or
        the fix reads as a regression. The same shape as
        ``PatternRef``'s "is in the pattern's skip list", for the same
        reason.
        """
        self._ensure_face_registry()
        from kenforma.part.flex import refuse_named_face_after_flex
        refuse_named_face_after_flex(self)
        face = self._face_registry.find(name_or_alias)
        if face is None:
            registration = getattr(self, '_registration_registry', None)
            if registration is not None:
                face = registration.find(name_or_alias)
        if face is None:
            raise KeyError(self._unresolved_face_reason(name_or_alias))
        # If alias was looked up, use the underlying identifier for the
        # status check.
        from kenforma.geometry import FaceStatus
        if face.status != FaceStatus.ACTIVE:
            return self._face_registry.get_active(face.identifier)
        return face

    def face(self, name_or_alias):
        """Look up a named face. Alias of :meth:`named_face`.

        SolidWorks-style ``part.face('Pad.top')`` for extrude
        ``up_to=`` targets. A ``NamedFace`` is returned unchanged
        after the same ACTIVE check ``named_face`` applies.
        """
        ident = getattr(name_or_alias, 'identifier', None)
        if ident:
            name_or_alias = ident
        return self.named_face(name_or_alias)

    def _unresolved_face_reason(self, name_or_alias: str) -> str:
        """The message for a ``named_face`` miss.

        Plain identifier unless the leading segment names an unbuilt
        feature, in which case the kind and the fact are named. Kept off
        the happy path — this runs only when a lookup has already
        failed, so it may walk the feature index.
        """
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.part.feature_names import (
            lookup_face_source, split_selector,
        )

        head, _rest = split_selector(str(name_or_alias))
        node = lookup_face_source(self, head)
        if node is not None and node.kind in UNBUILT_FEATURE_KINDS:
            return (
                f"{name_or_alias!r}: {head!r} is a {node.kind!r} feature, "
                f"which kenforma does not build yet — it warns and leaves "
                f"the solid unchanged — so it names no faces. There is "
                f"nothing under {head + '.'!r} to look up."
            )
        return str(name_or_alias)

    def has_named_face(self, name_or_alias: str) -> bool:
        """True if a face with this identifier or alias exists in the
        registry, regardless of status."""
        self._ensure_face_registry()
        return self._face_registry.has(name_or_alias)

    # ── Named-edge selector (Phase K1 prerequisite) ───────────────────────────

    def named_edge(self, identifier: str):
        """Look up a named edge by identifier: ``<face>.edge_<N>``.

        The selector API D1 built ``NamedEdge`` for and deferred — *"the
        user-facing API for selecting edges waits for D2 when there's
        actual use"*. K1 is that use: a fillet names the edges it rounds,
        and until now the only route was
        ``part.named_face('Boss1.top').edges[0]``, which spells an
        identifier the user already has as a list index.

            part.named_edge('Boss1.top.edge_0')
            part.named_edge('MyAlias.edge_2')     # face alias works too

        The face half accepts anything :meth:`named_face` accepts, so an
        alias resolves the same way — and the returned edge's
        ``identifier`` is built from the face's *canonical* identifier,
        not the alias it was reached by, so two spellings of the same
        edge compare equal.

        Raises, rather than returning ``None`` for any of it:

        ``ValueError``
            The identifier is not of the form ``<face>.edge_<N>``.
        ``KeyError`` / ``FaceNotActiveError``
            From :meth:`named_face`, unchanged — the face does not
            exist, or exists but was split, removed, absorbed or merged.
        ``RuntimeError``
            The face is fine but its edges could not be enumerated, with
            the reason named. **This is the one that matters**: without
            OpenCASCADE every face reports zero edges, so an index that
            is out of range for a missing edge list is not the same
            answer as one out of range for a real one. Silently
            conflating them is how a fillet would build empty on CI and
            solid on a laptop.
        ``IndexError``
            The edge list was enumerated and ``N`` is past its end. The
            message says how many edges the face actually has.
        """
        face_name, separator, index_text = identifier.rpartition('.edge_')
        if not separator or not face_name:
            raise ValueError(
                f"Not an edge identifier: {identifier!r}. Expected "
                f"'<face>.edge_<N>', e.g. 'Boss1.top.edge_0'."
            )
        if not index_text.isdigit():
            raise ValueError(
                f"Not an edge identifier: {identifier!r}. The part after "
                f"'.edge_' must be a non-negative integer, got "
                f"{index_text!r}."
            )

        face = self.named_face(face_name)
        edges = face.edges
        if not edges:
            raise RuntimeError(
                f"Cannot resolve {identifier!r}: "
                f"{face.edges_unavailable_reason()}."
            )
        index = int(index_text)
        if index >= len(edges):
            raise IndexError(
                f"{identifier!r} is out of range: {face.identifier!r} has "
                f"{len(edges)} edges (edge_0 to edge_{len(edges) - 1})."
            )
        return edges[index]

    @property
    def external_references(self) -> tuple:
        """In-context links this part holds to another component."""
        return tuple(getattr(self, '_external_references', ()) or ())

    def load_external_references(self, payload) -> None:
        from kenforma.assembly.external import load_part_external_references
        load_part_external_references(self, payload)

    def edge(self, identifier: str):
        """Named edge for convert and other selectors.

        ``part.edge('Pad.top.edge_0')`` is :meth:`named_edge`. The
        identifier ``sk.convert(..., live=True)`` persists so a
        rebuild can re-derive from the current edge.
        """
        return self.named_edge(identifier)

    # ── Pattern-instance addressing (Phase D1 Commit 5) ───────────────────────

    def pattern(self, name: str):
        """Address a pattern's instances: ``PatternRef``.

            part.pattern('ToothPattern').instance(2).face('wall')
            # → the NamedFace 'ToothPattern.instance_2.GapCut.wall'

        The identifiers have resolved as strings since D1 shipped;
        what this adds is not having to build them. It matters most for
        instance 0, which keeps the patterned feature's own names
        (``GapCut.wall``) while every other instance is namespaced — so
        a loop that assembles the string by hand needs a special case
        that is easy to get wrong in a way which still resolves.

        Raises ``KeyError`` if no feature has this name,
        :class:`AmbiguousFeatureName` if more than one does, and
        ``NotAPatternError`` (a ``ValueError``) if the feature exists
        but is not a pattern, naming the kind it actually is.
        """
        from kenforma.geometry.pattern_ref import (
            NotAPatternError, PATTERN_KINDS, PatternRef,
        )

        try:
            node = self._feature_index[name]
        except KeyError:
            node = None
        if node is None:
            raise KeyError(
                f"No feature named {name!r} on part {self.name!r}."
            )
        if node.kind not in PATTERN_KINDS:
            raise NotAPatternError(
                f"Feature {name!r} is a {node.kind!r}, not a pattern. "
                f"Only {' and '.join(PATTERN_KINDS)} have instances to "
                f"address."
            )
        return PatternRef(self, node)

    def rename_face(
        self,
        identifier: str,
        alias: str,
        *,
        signature=None,
        warn_on_mismatch: bool = True,
    ) -> None:
        """Set or change the alias for a face.

        Raises if the alias is invalid, collides with the reserved
        identifier pattern, or is already in use on another face.

        For imported STEP faces, automatically records a
        :class:`~kenforma.geometry.registry.FaceGeometricSignature` (when
        OpenCASCADE is available). If an explicit ``signature`` is provided
        and the face at ``identifier`` no longer matches (e.g. after STEP
        regeneration renumbered sort-order IDs), re-binds to the matching
        face or emits :class:`~kenforma.geometry.registry.FaceAliasMismatchWarning`
        (#4803).

        This call does not push the undo stack. Inside
        :meth:`undo_group` the alias is still part of the one entry,
        because the group commits when the part's state differs at
        exit. Recording an ungrouped ``rename_face`` is a follow-up.
        """
        from kenforma.geometry.registry import FaceGeometricSignature

        self._ensure_face_registry()
        explicit_sig = signature is not None
        if isinstance(signature, dict):
            signature = FaceGeometricSignature.from_dict(signature)
        if signature is None:
            from kenforma.geometry.step_import import imported_face_signature
            signature = imported_face_signature(self, identifier)
        self._face_registry.set_alias(identifier, alias, signature=signature)
        if explicit_sig and signature is not None:
            from kenforma.geometry.step_import import imported_feature_face_signatures
            cands = imported_feature_face_signatures(self)
            if cands:
                self._face_registry.rebind_aliases(
                    cands, warn_on_mismatch=warn_on_mismatch,
                )

    def rebind_face_aliases(self, *, warn_on_mismatch: bool = True) -> dict[str, str]:
        """Re-verify and re-bind imported STEP face aliases by geometric signature (#4803)."""
        from kenforma.geometry.step_import import imported_feature_face_signatures

        self._ensure_face_registry()
        cands = imported_feature_face_signatures(self)
        if not cands:
            return {}
        return self._face_registry.rebind_aliases(
            cands, warn_on_mismatch=warn_on_mismatch,
        )

    def clear_alias(self, identifier_or_alias: str) -> None:
        """Remove the alias for a face. Accepts the face's identifier
        or its current alias. Idempotent."""
        self._ensure_face_registry()
        self._face_registry.clear_alias(identifier_or_alias)

    def aliases(self) -> dict[str, str]:
        """``alias → identifier`` mapping for all named-face aliases on
        this part."""
        self._ensure_face_registry()
        return self._face_registry.aliases()

    # ── Datums (Phase D5.1) ───────────────────────────────────────────────────

    @property
    def datums(self) -> dict:
        """``letter → Datum`` for every datum declared on this part.

        A copy: the table is maintained through ``NamedFace.as_datum``
        and ``clear_datum`` so the letter rules and the one-letter-per-
        face rule cannot be bypassed by writing into it.
        """
        return dict(getattr(self, '_datums', {}))

    def datum(self, letter: str):
        """The ``Datum`` declared under ``letter``.

        Raises ``KeyError`` naming what *is* declared, so a typo reads
        as a typo rather than as a missing feature.
        """
        table = getattr(self, '_datums', {})
        key = str(letter).strip().upper()
        if key not in table:
            declared = ', '.join(sorted(table)) or '(none)'
            raise KeyError(
                f'No datum {key!r} on part {self._name!r}. Declared: '
                f'{declared}.')
        return table[key]

    def clear_datum(self, letter: str) -> None:
        """Undeclare a datum. Idempotent.

        The way out of ``DatumLetterInUseError``, and what an author
        reaches for after a ``DatumFaceConsumedError`` before
        re-declaring on a face that is still there.
        """
        getattr(self, '_datums', {}).pop(str(letter).strip().upper(), None)
        from kenforma.geometry.datum import clear_datum_targets_for
        clear_datum_targets_for(self, letter)

    @property
    def datum_targets(self) -> tuple:
        """Every Y14.5 §4.24 target declared on this part.

        A copy, letter then index. The table is maintained
        through ``NamedFace.datum_target`` and
        ``clear_datum_target``.
        """
        table = getattr(self, '_datum_targets', None) or {}
        return tuple(
            table[key] for key in sorted(table)
        )

    def clear_datum_target(self, letter: str, index: int) -> None:
        """Undeclare one datum target. Idempotent."""
        from kenforma.geometry.datum import clear_datum_target
        clear_datum_target(self, letter, index)

    # ── Geometric tolerances (Phase D7.1) ─────────────────────────────────────

    @property
    def tolerances(self) -> tuple:
        """Every geometric tolerance declared on this part, in
        declaration order.

        A copy, as ``datums`` is: the table is maintained through
        ``NamedFace.tolerance`` and ``clear_tolerance`` so the
        one-characteristic-per-face rule cannot be bypassed by writing
        into it.
        """
        return tuple(getattr(self, '_tolerances', ()))

    def clear_tolerance(self, face_id, characteristic=None) -> None:
        """Undeclare tolerances on a face. Idempotent.

        With a ``characteristic``, drops that one; without, drops every
        tolerance on the face. The way out of
        ``ToleranceAlreadyDeclaredError``, and what an author reaches
        for after a ``ToleranceFaceConsumedError`` before re-declaring
        on a face that is still there.

        ``face_id`` takes a ``NamedFace`` or its identifier, because the
        errors that send you here quote an identifier and the code that
        calls you usually holds a face.
        """
        table = getattr(self, '_tolerances', None)
        if not table:
            return
        wanted = getattr(face_id, 'identifier', face_id)
        self._tolerances = [
            t for t in table
            if not (t.face_id == wanted
                    and (characteristic is None
                         or t.characteristic is characteristic))
        ]
        self._forget_last_pmi()

    @property
    def dimensions(self) -> tuple:
        """Every size/location dimension declared on this part.

        A copy, as ``tolerances`` is: the table is maintained through
        ``NamedFace.dimension`` and ``clear_dimension`` so the
        one-kind-per-face-set rule cannot be bypassed by writing
        into it. Empty when nobody has done dimensions-as-MBD,
        which is every shipped part today.
        """
        return tuple(getattr(self, '_dimensions', ()))

    def clear_dimension(self, face_id, kind=None) -> None:
        """Undeclare dimensions that name ``face_id``. Idempotent.

        With a ``kind``, drops that one; without, drops every
        dimension that names the face. ``face_id`` takes a
        ``NamedFace`` or its identifier.
        """
        table = getattr(self, '_dimensions', None)
        if not table:
            return
        wanted = getattr(face_id, 'identifier', face_id)
        if kind is not None:
            from kenforma.geometry.dimension import DimensionKind
            if not isinstance(kind, DimensionKind):
                kind = DimensionKind(kind)
        self._dimensions = [
            d for d in table
            if not (wanted in d.face_ids
                    and (kind is None or d.kind is kind))
        ]
        self._forget_last_pmi()

    def _forget_last_pmi(self) -> None:
        """Drop ``_last_pmi`` when that record is no longer on the part."""
        last = getattr(self, '_last_pmi', None)
        if last is None:
            return
        dimensions = getattr(self, '_dimensions', ()) or ()
        tolerances = getattr(self, '_tolerances', ()) or ()
        if last not in dimensions and last not in tolerances:
            self._last_pmi = None

    # ── Suspended annotations (Andrew's decision, 2026-09-08) ─────────────────

    @property
    def suspended_datums(self) -> dict:
        """``letter → Suspension`` for every datum a suppressed feature
        has put into the suspended state.

        Empty for every part that suppresses nothing, which is nearly
        all of them. The declaration itself stays in :attr:`datums` —
        suspension is a state it is in, not a removal — and the entry
        here goes away by itself on the rebuild that follows
        ``unsuppress``. See ``kenforma/geometry/_suspension.py``.
        """
        from kenforma.geometry._suspension import suspended_datums
        return suspended_datums(self)

    @property
    def suspended_tolerances(self) -> tuple:
        """Every geometric tolerance suspended by a suppressed feature,
        in a stable order. :attr:`suspended_datums`' twin.
        """
        from kenforma.geometry._suspension import suspended_tolerances
        return suspended_tolerances(self)

    @property
    def suspended_annotations(self) -> tuple:
        """Both of the above, datums first in letter order.

        The one call the drawing layer makes: ``Drawing.export`` warns
        about what is in here and ``Drawing.release`` refuses on it.
        """
        from kenforma.geometry._suspension import suspended_annotations
        return suspended_annotations(self)

    # ── Undo / redo (snapshot-based) ──────────────────────────────────────────

    def _snapshot_state(self) -> dict:
        """Capture the mutable portion of Part state.

        Returns a dict that can be passed to ``_restore_state`` to roll
        back to this point. Only the feature tree and counters are
        deep-copied; immutable construction-time fields (units, name,
        material, registry) are excluded since they never change after
        construction.

        Named-face aliases are snapshotted as a plain dict; the registry
        itself is regenerated by ``_prepare_restored_state`` after
        restore, and the alias dict re-seeds it.

        The feature list is a shallow copy by default. ``FeatureNode``
        objects are shared with the live tree until an in-place edit
        copy-on-writes that node into every snapshot that still
        aliases it. ``undo_group`` sets ``_snapshot_state_deep`` so
        the entry snapshot is a full copy and a grouped param /
        curve edit is visible to the exit comparison.

        Aliases and colours come from the raw store. Reading the
        public ``_face_registry`` property would flush a deferred
        rebuild on every ``_push_undo`` during ``source_run``.
        """
        deep = bool(getattr(self, '_snapshot_state_deep', False))
        if deep:
            live = list(self._features)
            features = copy.deepcopy(live)
            _preserve_config_ids(live, features)
        else:
            features = list(self._features)
        store = getattr(self, '_face_registry_store', None)
        return {
            'features':       features,
            'counters':       dict(self._counters),
            'rollback_index': getattr(self, '_rollback_index', None),
            'z_stack':        getattr(self, '_z_stack', 0.0),
            'face_aliases':   dict(store.aliases()) if store is not None else {},
            'face_colors':    dict(store.colors()) if store is not None else {},
            # Datums are values, not derived state, so the snapshot
            # carries them: undoing the feature that declared a datum
            # must undo the declaration too.
            'datums':         dict(getattr(self, '_datums', {})),
            'datum_targets':  dict(getattr(self, '_datum_targets', {})),
            'tolerances':     list(getattr(self, '_tolerances', [])),
            'dimensions':     list(getattr(self, '_dimensions', [])),
            'pose':           _copy_pose(getattr(self, '_pose', None)),
            'datum_axes':     dict(getattr(self, '_datum_axes', {}) or {}),
            'datum_points':   dict(getattr(self, '_datum_points', {}) or {}),
            'datum_csys':     dict(getattr(self, '_datum_csys', {}) or {}),
            **self._snapshot_configurations(),
            **self._snapshot_freeze(),
            **self._snapshot_display_states(),
            **self._snapshot_library_features(),
        }

    def _prepare_restored_state(self, snapshot: dict) -> dict:
        """Build one restored image without assigning it to this part.

        ``propagate_all``, ``validate_datum_table`` and
        ``validate_tolerance_table`` run on a candidate. Nothing on
        ``self`` is written until :meth:`_install_restored_state`.
        """
        snap_features = list(snapshot['features'])
        features = copy.deepcopy(snap_features)
        _preserve_config_ids(snap_features, features)
        feature_index = OccurrenceFeatureIndex(features)
        candidate = _RestoreCandidate(
            self,
            _features=features,
            _feature_index=feature_index,
            _counters=dict(snapshot['counters']),
            _rollback_index=snapshot['rollback_index'],
            _z_stack=snapshot['z_stack'],
            _datums=dict(snapshot.get('datums', {})),
            _datum_targets=dict(snapshot.get('datum_targets', {})),
            _tolerances=list(snapshot.get('tolerances', [])),
            _dimensions=list(snapshot.get('dimensions', [])),
            _datum_axes=dict(snapshot.get('datum_axes', {})),
            _datum_points=dict(snapshot.get('datum_points', {})),
            _datum_csys=dict(snapshot.get('datum_csys', {})),
            _suspended_datums=dict(
                getattr(self, '_suspended_datums', None) or {}),
            _suspended_tolerances=dict(
                getattr(self, '_suspended_tolerances', None) or {}),
            _face_registry_dirty=False,
            # Candidate is a finished image; propagate_all runs next.
            # The stub keeps a validator / hash read from flushing the
            # live part via ``__getattr__`` fall-through.
            _ensure_face_registry=lambda: None,
        )
        from kenforma.geometry._propagation import propagate_all
        registry = propagate_all(candidate)
        registration = propagate_all(candidate, include_inactive=True)
        for alias, identifier in snapshot.get('face_aliases', {}).items():
            if identifier in registry:
                try:
                    registry.set_alias(identifier, alias)
                except Exception:
                    pass
        for identifier, rgb in snapshot.get('face_colors', {}).items():
            if identifier in registry:
                try:
                    registry.set_color(identifier, rgb)
                except Exception:
                    pass
        candidate._face_registry = registry
        candidate._registration_registry = registration
        from kenforma.geometry.datum import validate_datum_table
        validate_datum_table(candidate)
        from kenforma.geometry.tolerance import validate_tolerance_table
        validate_tolerance_table(candidate)
        return {
            'features': features,
            'feature_index': feature_index,
            'counters': candidate._counters,
            'rollback_index': candidate._rollback_index,
            'z_stack': candidate._z_stack,
            'face_registry': registry,
            'registration_registry': registration,
            'datums': candidate._datums,
            'datum_targets': candidate._datum_targets,
            'tolerances': candidate._tolerances,
            'dimensions': candidate._dimensions,
            'datum_axes': dict(getattr(candidate, '_datum_axes', {}) or {}),
            'datum_points': dict(getattr(candidate, '_datum_points', {}) or {}),
            'datum_csys': dict(getattr(candidate, '_datum_csys', {}) or {}),
            'suspended_datums': candidate._suspended_datums,
            'suspended_tolerances': candidate._suspended_tolerances,
            'pose': _copy_pose(snapshot.get('pose')),
            'configurations': snapshot_configurations(
                snapshot.get('configurations')
                or default_configuration_table()),
            'active_configuration': snapshot.get(
                'active_configuration', DEFAULT_CONFIGURATION_NAME),
            'config_factory': copy.deepcopy(
                snapshot.get('config_factory') or {}),
            'next_config_id': int(snapshot.get('next_config_id') or 1),
            'freeze_after': snapshot.get('freeze_after'),
            'frozen_geometry_ready': bool(
                snapshot.get('frozen_geometry_ready', False)),
            'display_states': {
                name: (state.copy() if hasattr(state, 'copy') else state)
                for name, state in (snapshot.get('display_states') or {}).items()
            },
            'active_display_state': snapshot.get('active_display_state'),
            'library_inserts': copy.deepcopy(
                snapshot.get('library_inserts') or []),
        }

    def _install_restored_state(self, prepared: dict) -> None:
        """Swap a prepared image in. The caller has already validated it."""
        self._features = prepared['features']
        self._face_registry_dirty = False
        self._feature_index = prepared['feature_index']
        self._counters = prepared['counters']
        self._rollback_index = prepared['rollback_index']
        self._z_stack = prepared['z_stack']
        self._face_registry = prepared['face_registry']
        self._face_registry._part = self
        self._registration_registry = prepared['registration_registry']
        self._registration_registry._part = self
        self._datums = prepared['datums']
        self._datum_targets = prepared['datum_targets']
        self._tolerances = prepared['tolerances']
        self._dimensions = prepared['dimensions']
        self._datum_axes = dict(prepared.get('datum_axes') or {})
        self._datum_points = dict(prepared.get('datum_points') or {})
        self._datum_csys = dict(prepared.get('datum_csys') or {})
        self._suspended_datums = prepared['suspended_datums']
        self._suspended_tolerances = prepared['suspended_tolerances']
        self._pose = _copy_pose(prepared.get('pose'))
        self._configurations = snapshot_configurations(
            prepared.get('configurations')
            or default_configuration_table())
        self._active_configuration = prepared.get(
            'active_configuration', DEFAULT_CONFIGURATION_NAME)
        self._config_factory = copy.deepcopy(
            prepared.get('config_factory') or {})
        self._next_config_id = int(prepared.get('next_config_id') or 1)
        self._restore_freeze(prepared)
        self._restore_display_states(prepared)
        self._restore_library_features(prepared)
        self._bump_face_registry_token()
        for node in self._features:
            self._watch_node(node)

    def _restore_state(self, snapshot: dict) -> None:
        """Restore Part state from a snapshot produced by ``_snapshot_state``.

        The image is built and validated before any field here is
        replaced, so a failure leaves this part as it was.
        """
        self._install_restored_state(self._prepare_restored_state(snapshot))

    def _push_undo(self) -> None:
        """Push current state onto the undo stack and clear redo.

        Called by every mutator immediately before modifying state.
        Any pending redo entries are discarded because mutating after
        an undo starts a new history branch.

        Inside an open ``undo_group`` this does not snapshot and does
        not clear redo. The outermost group commits its entry
        snapshot iff the part's state differs at exit. The dirty
        flag is not that decision.
        """
        if self._undo_group_depth:
            # Bookkeeping only. Commit compares the part with the
            # entry snapshot, so a caught failure that never changes
            # state pushes nothing.
            self._undo_group_dirty = True
            return
        self._undo_stack.append(self._snapshot_state())
        self._undo_labels.append(None)
        self._trim_history(self._undo_stack, self._undo_labels)
        # Mutation invalidates the redo history
        self._redo_stack.clear()
        self._redo_labels.clear()
        self._notify_history_changed()

    def _trim_history(self, stack: list, labels: list) -> None:
        """Drop the oldest entry once a history stack passes the cap.

        ``labels`` stays parallel to ``stack`` through the drop.
        """
        if len(stack) > self._UNDO_MAX_DEPTH:
            stack.pop(0)
            labels.pop(0)

    def _notify_history_changed(self) -> None:
        """Tell UI observers the undo / redo stacks changed."""
        for hook in list(getattr(self, '_history_changed_hooks', ())):
            try:
                hook()
            except Exception:
                continue

    def _refuse_history_edit_inside_group(self) -> None:
        """undo/redo would split a group that has not committed yet."""
        if self._undo_group_depth:
            raise RuntimeError('undo/redo inside an open undo_group')

    def undo(self) -> bool:
        """Roll back the most recent mutation.

        Returns True if an undo was applied, False if the stack was empty.
        The current state is pushed onto the redo stack so it can be
        recovered with ``redo()``. The entry's label moves with it.

        The restored image is prepared before either stack moves.
        A failure there leaves this part and both stacks as they were.
        """
        self._refuse_history_edit_inside_group()
        if not self._undo_stack:
            return False
        label = self._undo_labels[-1]
        prepared = self._prepare_restored_state(self._undo_stack[-1])
        current = self._snapshot_state()
        self._redo_stack.append(current)
        self._redo_labels.append(label)
        self._trim_history(self._redo_stack, self._redo_labels)
        self._undo_labels.pop()
        self._undo_stack.pop()
        self._install_restored_state(prepared)
        self._notify_history_changed()
        return True

    def _history_feature_lists(self):
        """Feature lists stored on undo / redo and open-group savepoints."""
        for snap in self._undo_stack:
            feats = snap.get('features')
            if feats is not None:
                yield feats
        for snap in self._redo_stack:
            feats = snap.get('features')
            if feats is not None:
                yield feats
        for save in getattr(self, '_undo_group_savepoints', ()) or ():
            snap = save.get('snapshot') if isinstance(save, dict) else None
            if not isinstance(snap, dict):
                continue
            feats = snap.get('features')
            if feats is not None:
                yield feats

    def _detach_live_node_from_history(self, feature: FeatureNode) -> None:
        """Copy ``feature`` into history before mutating it in place.

        Snapshots share ``FeatureNode`` objects with the live tree.
        A write to a public field (except ``status`` and
        ``compute_time``) deepcopy's only that node into every
        history list that still aliases it.
        """
        frozen = None
        for feats in self._history_feature_lists():
            for index, node in enumerate(feats):
                if node is feature:
                    if frozen is None:
                        frozen = copy.deepcopy(feature)
                        _preserve_config_ids((feature,), (frozen,))
                    feats[index] = frozen

    def redo(self) -> bool:
        """Re-apply a previously undone mutation.

        Returns True if a redo was applied, False if the redo stack was
        empty. The current state is pushed onto the undo stack, and the
        redo entry's label comes back with it.

        The restored image is prepared before either stack moves.
        A failure there leaves this part and both stacks as they were.
        """
        self._refuse_history_edit_inside_group()
        if not self._redo_stack:
            return False
        label = self._redo_labels[-1]
        prepared = self._prepare_restored_state(self._redo_stack[-1])
        current = self._snapshot_state()
        self._undo_stack.append(current)
        self._undo_labels.append(label)
        self._trim_history(self._undo_stack, self._undo_labels)
        self._redo_labels.pop()
        self._redo_stack.pop()
        self._install_restored_state(prepared)
        self._notify_history_changed()
        return True

    @property
    def can_undo(self) -> bool:
        """True when an undo entry exists and no group is open.

        An open :meth:`undo_group` reports False, so a caller that
        checks this before ``undo()`` does not raise. ``undo()``
        still raises if it is called with a group open.
        """
        if self._undo_group_depth:
            return False
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        """True when a redo entry exists and no group is open.

        Same rule as :attr:`can_undo`: False for the duration of
        :meth:`undo_group`. ``redo()`` still raises if called anyway.
        """
        if self._undo_group_depth:
            return False
        return bool(self._redo_stack)

    @property
    def in_undo_group(self) -> bool:
        """True while this part is inside :meth:`undo_group`."""
        return self._undo_group_depth > 0

    @property
    def undo_history(self) -> tuple[str | None, ...]:
        """Labels of the undo stack, oldest to newest.

        ``None`` is an entry pushed outside :meth:`undo_group`.
        Undo moves that entry's label onto the redo stack; redo
        puts the same label back. Labels are not part of
        ``geometry_hash`` or any other hash.
        """
        return tuple(self._undo_labels)

    @property
    def redo_history(self) -> tuple[str | None, ...]:
        """Labels of the redo stack, oldest to newest.

        Mirrors :attr:`undo_history`. ``None`` is an entry that was
        pushed outside :meth:`undo_group`. Undo moves a label here;
        redo moves it back. Labels are not part of any hash.
        """
        return tuple(self._redo_labels)

    def undo_group(self, label: str) -> AbstractContextManager[None]:
        """Group every mutation in the block into one undo entry.

        ``label`` is a non-empty ``str``. It is recorded on the
        entry and returned by :attr:`undo_history`. A label that is
        not a ``str`` raises ``TypeError``. An empty label raises
        ``ValueError``.

        Every group is atomic, nested ones included. Entering any
        group snapshots the part. An exception that leaves a group
        puts that group back to its own entry state and propagates
        with its traceback. Nested groups keep the outermost label
        and push nothing of their own. If the outer block catches
        the inner exception, the outer group continues and, on
        success, commits one entry of the edits that survived the
        inner rollback. That commit happens only when the part at
        exit differs from the snapshot taken when the outer group
        was entered. When nothing survived, the states match and
        the outer group pushes nothing.

        A group commits one entry iff the part's state differs at
        exit. Cheap fields are compared first: feature count, names,
        kinds, suppressed flags, the rollback index, then the
        aliases, colours, datums, tolerances, dimensions and z-stack
        the entry snapshot already holds. ``feature_geometry_hash``
        runs only when those match, once per feature in one walk of
        each list, with no second deepcopy. The auto-name counters
        are not part of that comparison. They are still stored on
        the snapshot and restored by undo and by a rollback, but a
        caught failure can bump a counter before it raises, and
        that alone must not commit or clear redo. A block that
        mutates nothing, and a block whose calls are all no-ops,
        pushes nothing and leaves redo alone. The same no-op calls
        outside a group still push one entry each. A sketch that
        holds curves is compared from those curves, so the exit
        does not raise and an empty group still pushes nothing.
        An explicit curve's x range is a length. A quantity is
        written in millimetres. A bare float is the part's own
        length unit, then millimetres: on an inch part ``2*inch``
        matches ``2.0``, and on a millimetre part ``2*inch``
        matches ``50.8``. Callable curves are compared by
        identity. The snapshot keeps the same function objects,
        so an unchanged curve still matches, and two lambdas
        that share a qualname compare unequal. That identity is
        undo-only and is not part of ``part_geometry_hash``. Any
        other hash error still counts as a change: a successful
        block must not fail on the way out.

        ``FeatureNode.visible`` and sketch constraints are not
        part of the comparison. A group that only toggles
        visibility, or only adds a constraint, pushes nothing.
        The same calls outside a group push nothing either.

        ``rename_face`` does not push an undo entry of its own.
        Inside a group the alias change is part of that comparison,
        so a group that only renames a face commits one entry and
        undo restores the aliases. Recording an ungrouped
        ``rename_face`` is a follow-up.

        Undoing a group also reverts bookkeeping a mutator changes
        before it records history, or changes without recording
        history at all. The auto-name counter is one of those: after
        a grouped ``extrude`` is undone, the next boss reuses the
        name the group used. An ungrouped ``extrude`` that is undone
        does not give that name back.

        ``undo`` or ``redo`` inside the block raises RuntimeError
        and changes nothing. :attr:`can_undo` and :attr:`can_redo`
        are False while the group is open. :attr:`in_undo_group`
        is True.

        Rollback is all or nothing. The restored tree is built and
        validated on a candidate — propagation, the datum table, and
        the tolerance table — and only then swapped in. When that
        succeeds, the part ends at this group's entry state: features,
        registry, counters, rollback, aliases, colours, datums, and,
        for the outermost group, both history stacks and their labels.
        When building the candidate fails, none of those fields are
        assigned, so the part keeps the complete state it had when
        the exception was raised. The entry snapshot is discarded
        with the group, so there is no undo entry that returns to
        the pre-group state; that is the S3 rule, and U11's error
        handling has to live with it. Either way the group depth,
        tokens and savepoints match the groups that are still open,
        and an outermost group ends at depth 0. A failed rollback
        raises ``RuntimeError`` whose ``__cause__`` is the original
        exception and whose message is
        ``undo_group rollback failed: ...``. A rollback that
        succeeds re-raises that original exception itself.

        A feature handle taken before the group, or before an
        undo, does not survive a restore. Re-resolve handles by
        name (``get_feature``) after an exception or undo.
        The same refusal applies outside a group. These mutators
        raise ``ValueError`` for a node that is not in the tree:
        ``suppress``, ``unsuppress``, ``rollback_to`` (when passed
        a node), ``union``, ``difference``, ``intersection``,
        ``smooth_union``, ``pattern_linear``, ``pattern_circular``,
        and ``mirror``.

        A part and its groups belong to one thread. A group must
        not span ``await`` or ``yield``. Groups exit last in,
        first out. Any other exit raises RuntimeError and does not
        roll the part back. That refused exit does not run again,
        so the part stays inside the groups that are still open:
        ``can_undo`` stays False, ``undo`` stays refused, and
        nothing public closes those groups. The part is unusable
        for undo afterwards.
        """
        return _UndoGroup(self, label)

    def _enter_undo_group(self, label: str, token: object) -> None:
        """Open one group. Depth advances inside the ``try``."""
        if not isinstance(label, str):
            raise TypeError(
                f'undo_group label must be str, not {type(label).__name__}'
            )
        if label == '':
            raise ValueError('undo_group label must be non-empty')
        outermost = self._undo_group_depth == 0
        # One snapshot per entry. Commit and abort share it: abort
        # does not push, so the adopted feature list is not also a
        # stack entry. Nested entries snapshot too; that copy is the
        # savepoint an inner exception restores.
        self._snapshot_state_deep = True
        try:
            snapshot = self._snapshot_state()
        finally:
            self._snapshot_state_deep = False
        savepoint = {
            'snapshot': snapshot,
            'outermost': outermost,
            'saved_dirty': self._undo_group_dirty,
        }
        if outermost:
            savepoint['saved_undo'] = list(self._undo_stack)
            savepoint['saved_redo'] = list(self._redo_stack)
            savepoint['saved_undo_labels'] = list(self._undo_labels)
            savepoint['saved_redo_labels'] = list(self._redo_labels)
        entered = False
        try:
            self._undo_group_depth += 1
            entered = True
            self._undo_group_tokens.append(token)
            self._undo_group_savepoints.append(savepoint)
            if outermost:
                self._undo_group_label = label
                self._undo_group_dirty = False
        except BaseException:
            if entered:
                self._undo_group_depth -= 1
                if (self._undo_group_tokens
                        and self._undo_group_tokens[-1] is token):
                    self._undo_group_tokens.pop()
                if (self._undo_group_savepoints
                        and self._undo_group_savepoints[-1] is savepoint):
                    self._undo_group_savepoints.pop()
                if outermost:
                    self._undo_group_label = None
                    self._undo_group_dirty = False
            raise

    def _exit_undo_group(
        self,
        token: object,
        exc_type: Optional[type],
        exc: Optional[BaseException],
    ) -> None:
        """Close the group that ``token`` opened, or refuse."""
        if (not self._undo_group_tokens
                or self._undo_group_tokens[-1] is not token):
            raise RuntimeError('undo_group exited out of order')
        self._undo_group_depth -= 1
        self._undo_group_tokens.pop()
        savepoint = self._undo_group_savepoints.pop()
        if exc_type is not None:
            if exc is None:
                exc = exc_type()
            self._abort_undo_group(savepoint, exc)
            return
        if savepoint['outermost']:
            self._commit_undo_group(savepoint['snapshot'])

    def _abort_undo_group(
        self,
        savepoint: dict,
        original: BaseException,
    ) -> None:
        """Restore this group's entry state, or leave it untouched.

        The candidate is validated before any Part field is assigned.
        ``savepoint['snapshot']`` is not on a stack. Depth, tokens
        and savepoints were already popped by :meth:`_exit_undo_group`.
        A failed build raises ``RuntimeError`` from ``original`` and
        does not assign the image.
        """
        try:
            prepared = self._prepare_restored_state(savepoint['snapshot'])
        except BaseException as restore_err:
            self._close_aborted_group(savepoint, restored=False)
            raise RuntimeError(
                f'undo_group rollback failed: {restore_err!r}'
            ) from original
        self._install_restored_state(prepared)
        self._close_aborted_group(savepoint, restored=True)

    def _close_aborted_group(self, savepoint: dict, *, restored: bool) -> None:
        """Finish group bookkeeping after the feature image is settled.

        ``restored`` means the entry image was swapped in. Otherwise
        the part still holds the pre-abort image, and the history
        stacks stay with it. A nested group that did roll back gives
        the outer group its dirty flag from entry of the nested group.
        One that could not roll back stays dirty, because those edits
        are still in the tree. The flag is not the commit decision:
        the outermost exit compares the part with the entry snapshot.
        """
        if savepoint['outermost']:
            if restored:
                self._undo_stack = savepoint['saved_undo']
                self._redo_stack = savepoint['saved_redo']
                self._undo_labels = savepoint['saved_undo_labels']
                self._redo_labels = savepoint['saved_redo_labels']
                self._notify_history_changed()
            self._undo_group_label = None
            self._undo_group_dirty = False
            return
        if restored:
            self._undo_group_dirty = savepoint['saved_dirty']

    def _commit_undo_group(self, commit_snapshot: dict) -> None:
        """Push one labelled entry iff the part differs from entry.

        ``commit_snapshot`` is the snapshot taken when this group
        was entered. Equal states push nothing and leave redo
        intact. The comparison does not call ``_snapshot_state``.
        """
        label = self._undo_group_label
        self._undo_group_label = None
        self._undo_group_dirty = False
        if self._undo_group_state_matches(commit_snapshot):
            return
        self._undo_stack.append(commit_snapshot)
        self._undo_labels.append(label)
        self._trim_history(self._undo_stack, self._undo_labels)
        self._redo_stack.clear()
        self._redo_labels.clear()
        self._notify_history_changed()

    def _undo_group_state_matches(self, snapshot: dict) -> bool:
        """True when the live part equals ``snapshot``.

        Cheap fields first. Hashes run only when those match, one
        digest per feature. A hash error means "differs": the
        caller commits rather than failing a block that succeeded.

        Counters are not compared. ``_auto_name`` bumps them before
        checks that can raise, so a caught failure can differ only
        there. The snapshot still carries them for undo and abort.
        """
        if not self._undo_group_cheap_match(snapshot):
            return False
        try:
            live = self._feature_geometry_hashes(self._features)
            saved = self._feature_geometry_hashes(snapshot['features'])
        except Exception:
            return False
        return live == saved

    def _undo_group_cheap_match(self, snapshot: dict) -> bool:
        """Names, kinds, flags, rollback, and the snapshot's tables.

        No hashing and no deepcopy. Feature count is the length of
        the name tuple.
        """
        live = self._features
        saved = snapshot['features']
        if len(live) != len(saved):
            return False
        for feature, old in zip(live, saved):
            if (feature.name != old.name
                    or feature.kind != old.kind
                    or bool(feature.suppressed) != bool(old.suppressed)):
                return False
        if getattr(self, '_rollback_index', None) != snapshot['rollback_index']:
            return False
        if getattr(self, '_z_stack', 0.0) != snapshot['z_stack']:
            return False
        if self._alias_table() != snapshot['face_aliases']:
            return False
        if self._color_table() != snapshot['face_colors']:
            return False
        if dict(getattr(self, '_datums', {})) != snapshot['datums']:
            return False
        if (dict(getattr(self, '_datum_targets', {}))
                != snapshot.get('datum_targets', {})):
            return False
        if list(getattr(self, '_tolerances', [])) != snapshot['tolerances']:
            return False
        if list(getattr(self, '_dimensions', [])) != snapshot['dimensions']:
            return False
        if self._configurations_picture() != self._snapshot_configurations_picture(
                snapshot):
            return False
        return True

    def _alias_table(self) -> dict:
        self._ensure_face_registry()
        store = getattr(self, '_face_registry_store', None)
        return dict(store.aliases()) if store is not None else {}

    def _color_table(self) -> dict:
        self._ensure_face_registry()
        store = getattr(self, '_face_registry_store', None)
        return dict(store.colors()) if store is not None else {}

    @staticmethod
    def _feature_geometry_hashes(features) -> tuple:
        """One ``feature_geometry_hash`` per feature, in one walk.

        ``resolved`` is the name-keyed view of features already
        visited, so each call digests that node only. Passing the
        live part would walk the whole list again. Snapshot copies
        are hashed against this list, not against the live part.
        """
        from kenforma.geometry.hashing import (
            GeometryHashError,
            _combine_name_digests,
            feature_geometry_hash,
        )

        resolved: dict[str, str] = {}
        buckets: dict[str, list[str]] = {}
        hashes = []
        for feature in features:
            try:
                digest = feature_geometry_hash(feature, resolved=resolved)
            except GeometryHashError:
                # Curve sketches are refused by the public hash on
                # purpose. The exit check still has to tell two of
                # them apart, and must not raise on an empty group.
                if not Part._feature_has_curve_sketch(feature):
                    raise
                digest = Part._curve_feature_digest(feature, resolved)
            name = feature.name
            bucket = buckets.setdefault(name, [])
            bucket.append(digest)
            resolved[name] = _combine_name_digests(bucket)
            hashes.append(digest)
        return tuple(hashes)

    @staticmethod
    def _feature_has_curve_sketch(feature) -> bool:
        params = getattr(feature, 'params', None) or {}
        for value in params.values():
            if (type(value).__name__ == 'Sketch'
                    and (getattr(value, '_curves', None) or {})):
                return True
        return False

    @staticmethod
    def _curve_feature_digest(feature, resolved: dict) -> str:
        """Digest one feature whose sketch the public hash refuses.

        Same shape as ``_feature_digest``, with each curve sketch
        written out instead of raising. Callers use this only after
        ``feature_geometry_hash`` has already refused the node.
        """
        import hashlib

        from kenforma.geometry.hashing import (
            _REFERENCE_KEYS, _reference, _value,
        )

        name = feature.name
        kind = feature.kind
        params = getattr(feature, 'params', None) or {}
        lines = [f'kind|{kind}', f'name|{name}']
        for key in sorted(params, key=str):
            where = f'feature {name!r} ({kind}) parameter {key!r}'
            value = params[key]
            if (type(value).__name__ == 'Sketch'
                    and (getattr(value, '_curves', None) or {})):
                text = Part._sketch_text_with_curves(value, where=where)
            elif key in _REFERENCE_KEYS:
                text = _reference(value, resolved, where=where)
            else:
                text = _value(value, where=where)
            lines.append(f'param|{key}|{text}')
        if getattr(feature, 'suppressed', False):
            lines.append('suppressed|true')
        return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()

    @staticmethod
    def _sketch_text_with_curves(sketch, *, where: str) -> str:
        """Sketch text, including ``_curves`` the public hash skips."""
        from kenforma.geometry.hashing import _num, _sketch_entities

        class _CurvesHidden:
            def __init__(self, inner):
                self._inner = inner
                self._curves = {}

            def __getattr__(self, item):
                return getattr(self._inner, item)

        lines = list(_sketch_entities(_CurvesHidden(sketch), where=where))
        curves = getattr(sketch, '_curves', None) or {}
        for curve_name in sorted(curves):
            lines.append(Part._curve_entity_line(
                curves[curve_name], where=where,
            ))
        return 'sketch:[' + '\n'.join(sorted(lines)) + ']'

    @staticmethod
    def _curve_entity_line(curve, *, where: str) -> str:
        from kenforma.geometry.hashing import _num

        name = getattr(curve, '_name', '') or ''
        form = getattr(curve, '_form', '')
        closed = 'true' if getattr(curve, '_closed', False) else 'false'
        n = getattr(curve, '_n', 0)
        points = getattr(curve, '_points', None)
        if points is not None:
            coords = ','.join(
                f'({_num(row[0], where=where)},{_num(row[1], where=where)})'
                for row in points
            )
            body = f'[{coords}]'
        else:
            bits = []
            for attr in ('_t_range', '_x_range'):
                span = getattr(curve, attr, None)
                if span is None:
                    continue
                # t is a parameter. x is a length in the curve's units.
                units = (getattr(curve, '_units', None)
                         if attr == '_x_range' else None)
                bits.append(attr + '=' + ','.join(
                    _num(Part._curve_span_number(v, units=units), where=where)
                    for v in span
                ))
            for attr in ('_x_func', '_y_func', '_f_func', '_g_func'):
                fn = getattr(curve, attr, None)
                if fn is None:
                    continue
                # id() is undo-only. The snapshot holds these objects.
                bits.append(
                    f'{attr}={getattr(fn, "__module__", "")}'
                    f'.{getattr(fn, "__qualname__", "")}@{id(fn)}'
                )
            body = '|'.join(bits)
        return f'curve|{name}|{form}|n={n}|closed={closed}|{body}'

    @staticmethod
    def _curve_span_number(value, *, units=None) -> float:
        """Plain float for one end of a curve range.

        A length quantity is millimetres, via :mod:`kenforma.units`.
        Dropping the unit and keeping the magnitude would make
        ``2*inch`` and ``2*mm`` the same text. A dimensionless
        quantity (a parametric ``t``) keeps its magnitude. A bare
        float in an x range is the curve's ambient length
        (``units.wrap_float``), then millimetres, the same
        conversion ``SketchCurve.evaluate`` uses. On an inch part
        ``2.0`` is two inches. Pass ``units=None`` for ``t``, so a
        bare parameter stays a parameter.
        """
        from kenforma.units import mm

        if hasattr(value, 'to') and hasattr(value, 'dimensionality'):
            if value.dimensionality == mm.dimensionality:
                return float(value.to(mm).magnitude)
            return float(value.magnitude)
        if units is not None:
            return float(units.wrap_float(float(value)).to(mm).magnitude)
        return float(value)

    def _reset_undo_group_state(self) -> None:
        """Drop open-group runtime. History stacks are left alone."""
        self._undo_group_depth = 0
        self._undo_group_label = None
        self._undo_group_dirty = False
        self._undo_group_tokens = []
        self._undo_group_savepoints = []

    def _require_live_feature(self, feature: 'FeatureNode') -> None:
        """Refuse a handle the current tree does not contain.

        The check is identity, not equality. A restore adopts deep
        copies, so a node kept across undo or an aborted group is
        not a member even when its fields still match.
        """
        for node in self._features:
            if node is feature:
                return
        raise ValueError(
            'feature handle is stale; re-resolve it by name after undo or rollback'
        )

    # ── Feature suppression + rollback ────────────────────────────────────────

    def suppress(self, feature: 'FeatureNode | str') -> None:
        """Suppress a feature — exclude it from rebuild. Reversible.

        A node is the program API. It records one undo entry through
        ``_push_undo``. An open ``undo_group`` folds that call into
        the group. A string is the file form. It calls
        :meth:`get_feature` and, while a ``.kenforma`` file is
        running, pushes no undo entry. An unknown name during that
        run is pending. The same call from the program API raises
        ``FeatureNameError`` and records nothing.

        A datum or a geometric tolerance declared on one of this
        feature's faces is **suspended**, not lost and not an error:
        the rebuild below warns naming the face and the feature, the
        declaration stays in :attr:`datums` / :attr:`tolerances`, and
        :attr:`suspended_annotations` lists it until ``unsuppress``.
        Andrew's decision of 2026-09-08 — suppressing is a normal,
        reversible edit and losing a datum table to it is not
        proportionate. A draft export renders such a part and warns; a
        release refuses it.

        The node must be a member of this part's tree. A handle kept
        across undo or an aborted :meth:`undo_group` is stale:
        re-resolve it by name after an exception or undo.
        """
        if isinstance(feature, str):
            self._suppress_named(feature, suppressed=True)
            return
        self._require_live_feature(feature)
        self._assert_datum_deactivation_ok(feature, action='suppress')
        self._push_undo()
        self._set_suppressed_and_rebuild(feature, True)

    def unsuppress(self, feature: 'FeatureNode | str') -> None:
        """Restore a suppressed feature.

        Anything :meth:`suppress` suspended comes back here, without
        bookkeeping: the rebuild finds the faces ACTIVE again and the
        suspension table is recomputed without them. The string form
        follows the same name rules as :meth:`suppress`.

        The node must still be in this part's tree. Re-resolve a
        handle by name after an exception or undo.
        """
        if isinstance(feature, str):
            self._suppress_named(feature, suppressed=False)
            return
        self._require_live_feature(feature)
        self._push_undo()
        self._set_suppressed_and_rebuild(feature, False)

    def _suppress_named(self, name: str, *, suppressed: bool) -> None:
        """String form. No undo entry. A miss is pending only in a file."""
        from kenforma.part.active import in_source_run

        try:
            node = self.get_feature(name)
        except AmbiguousFeatureName as exc:
            raise FeatureNameError(ambiguous_name_message(exc)) from exc
        if node is None:
            if in_source_run():
                if name not in self._pending_suppress:
                    self._pending_suppress.append(name)
                return
            raise FeatureNameError(f"No feature is named {name!r}.")
        if suppressed:
            self._assert_datum_deactivation_ok(node, action='suppress')
        self._set_suppressed_and_rebuild(node, suppressed)

    def _set_suppressed_and_rebuild(self, node, suppressed: bool) -> None:
        """Flip ``suppressed`` and rebuild, or restore the flag on refusal."""
        from kenforma.part.configuration import feature_config_key

        previous = bool(getattr(node, 'suppressed', False))
        key = feature_config_key(self, node)
        cfg = self._require_configuration(self._active_configuration)
        had = key in cfg.suppress_overrides
        previous_override = cfg.suppress_overrides.get(key)
        file_ids = getattr(self, '_file_suppressed_ids', None)
        file_had = file_ids is not None and id(node) in file_ids

        def restore():
            node.suppressed = previous
            if had:
                cfg.suppress_overrides[key] = previous_override
            else:
                cfg.suppress_overrides.pop(key, None)
            if file_ids is not None:
                if file_had:
                    file_ids.add(id(node))
                else:
                    file_ids.discard(id(node))

        node.suppressed = suppressed
        self._record_active_suppress(node, suppressed)
        if in_source_run() and file_ids is not None:
            if suppressed:
                file_ids.add(id(node))
            else:
                file_ids.discard(id(node))
        self._invalidate_frozen_if_feature(node)
        self._rebuild_or_restore(restore, always=True)

    def _refuse_delete_of_linked_source(self, node) -> None:
        """Raise ``missing_source`` before a delete that linked curves need."""
        from kenforma.sketch._linked import (
            LINKED_SOURCE_MISSING,
            LinkedError,
            _linked_sketches,
            _source_node,
            linked_entities,
        )

        for sketch in _linked_sketches(self):
            for entity in linked_entities(sketch):
                ident = str(getattr(entity, 'link_source', '') or '')
                if not ident:
                    continue
                if _source_node(self, ident) is node:
                    kind = str(
                        getattr(entity, 'link_kind', '') or 'linked_curve')
                    raise LinkedError(
                        LINKED_SOURCE_MISSING.format(op=kind, ident=ident),
                        code='missing_source')

    def _rebuild_or_restore(self, restore, *, always: bool = False) -> None:
        """Rebuild after a tree edit; ``restore`` then rebuild on refusal."""
        try:
            if always or force_full_registry_rebuild_enabled() or not in_source_run():
                self._rebuild_face_registry()
            else:
                self._mark_face_registry_dirty()
        except Exception:
            restore()
            try:
                self._rebuild_face_registry()
            except Exception:
                pass
            raise

    def _pending_suppress_claimed_by(self, node: FeatureNode) -> Optional[str]:
        """A pending suppress name this registration would resolve, or None.

        Checked before the node is stored, so a refusal leaves the
        flag and the undo stack untouched.
        """
        pending = list(getattr(self, '_pending_suppress', ()) or ())
        if not pending:
            return None
        trial = list(self._features) + [node]
        index = OccurrenceFeatureIndex(trial)
        for name in pending:
            try:
                found = index[name]
            except KeyError:
                continue
            except AmbiguousFeatureName:
                return name
            if found is node:
                return name
        return None

    def delete_feature(self, feature) -> None:
        """Remove ``feature`` from the tree.

        Configuration overrides for the removed node stay on the
        table and become stale. Pass a live node or a name.
        """
        node = self._resolve_config_feature(feature)
        self._refuse_frozen_feature_edit(node)
        from kenforma.part._derived_sketch import refuse_delete_source
        refuse_delete_source(self, node)
        self._assert_datum_deactivation_ok(node, action='delete')
        self._refuse_delete_of_linked_source(node)
        self._push_undo()
        index = self._features.index(node)
        axes = dict(getattr(self, '_datum_axes', {}) or {})
        points = dict(getattr(self, '_datum_points', {}) or {})
        csys = dict(getattr(self, '_datum_csys', {}) or {})

        def restore():
            if node not in self._features:
                self._features.insert(index, node)
            self._datum_axes = dict(axes)
            self._datum_points = dict(points)
            self._datum_csys = dict(csys)
            self._feature_index = OccurrenceFeatureIndex(self._features)

        self._features.remove(node)
        self._forget_reference_datum(node)
        self._feature_index = OccurrenceFeatureIndex(self._features)
        self._rebuild_or_restore(restore)

    def insert_feature(self, node: 'FeatureNode', *, before) -> 'FeatureNode':
        """Register ``node`` immediately before ``before``.

        ``before`` is a live node or a name. The inserted node gets
        its own configuration id. Use this rather than mutating
        ``_features``.
        """
        if not isinstance(node, FeatureNode):
            raise TypeError(
                f'insert_feature requires a FeatureNode, '
                f'got {type(node).__name__}.'
            )
        return self._register_feature(node, before=before)

    def rollback_to(self, feature, *, record: bool = True) -> None:
        """
        Roll feature tree back to a given feature (SolidWorks-style rollback bar).
        Features after the target are excluded from rebuild.
        Pass None to clear the rollback.

        ``record=True`` (the default) pushes the program undo stack —
        the DSL / Edit ▸ Undo path. The feature-tree chrome marker
        passes ``record=False`` so exploring the bar does not steal
        Ctrl+Z; ``load_part`` uses the same hook so a restore after
        the rebuild the bar already asked for does not push either.

        The bar parks on an occurrence, the same way the face registry
        and ``_feature_index`` do. A feature node is that node
        (identity). An integer is a position in ``_features``. A name
        is the only feature that carries it — a unique name parks
        where it always has. ``Rib.occ_2`` parks on that occurrence.
        A bare name that occurs more than once raises
        :class:`AmbiguousFeatureName` (a ``ValueError``) rather than
        parking on the first. A ``.kenforma`` file that calls
        ``rollback_to('Rib')`` on a repeated name now errors; pass
        the stem, the feature node, or its index.

        DSL usage::

            part.rollback_to('Boss1')   # rebuild stops after Boss1
            part.rollback_to(Cut1)       # rebuild stops after Cut1
            part.rollback_to(None)       # full rebuild
        """
        if isinstance(feature, FeatureNode):
            self._require_live_feature(feature)
        # Resolve before any history write. A missing name must not
        # push an entry or clear redo, grouped or not.
        index = self._rollback_index_for(feature)
        self._assert_datum_deactivation_ok(
            None, action='rollback', rollback_index=index)
        if record:
            self._push_undo()
        self._rollback_index = index
        self._rebuild_face_registry()

    def _rollback_index_for(self, feature) -> Optional[int]:
        """Index the bar would move to. ``None`` clears it.

        Raises ``ValueError`` when ``feature`` names nothing in this
        part. Callers record undo only after this returns.
        """
        if feature is None:
            return None
        return self._rollback_occurrence(feature)

    def _rollback_occurrence(self, feature) -> int:
        """Position the rollback bar parks on.

        A node is matched by identity, an int by position, a name
        or ``Name.occ_N`` stem by the feature index. A bare name
        resolves only when one non-sketch feature carries it.
        """
        if isinstance(feature, FeatureNode):
            for index, node in enumerate(self._features):
                if node is feature:
                    return index
            raise ValueError(
                f"Feature '{feature.name}' is not in part '{self.name}'"
            )
        if isinstance(feature, int) and not isinstance(feature, bool):
            if feature < 0 or feature >= len(self._features):
                raise ValueError(
                    f"Feature position {feature} is not in part '{self.name}'"
                )
            return feature
        try:
            node = self._feature_index[feature]
        except KeyError as exc:
            detail = exc.args[0] if exc.args else (
                f"Feature {feature!r} not found in part {self.name!r}"
            )
            raise ValueError(str(detail)) from None
        for index, candidate in enumerate(self._features):
            if candidate is node:
                return index
        raise ValueError(
            f"Feature {feature!r} not found in part {self.name!r}"
        )

    def clear_rollback(self, *, record: bool = True) -> None:
        """Remove rollback bar — all features active."""
        if record:
            self._push_undo()
        self._rollback_index = None
        self._rebuild_face_registry()

    def independent_copy(self) -> 'Part':
        """A second Part with the same geometry and its own mutable state.

        ``Assembly.insert`` memoises a part file by executing it once
        and handing each insert site one of these copies. A UI rollback
        (``rollback_to``), a suppress, or any other edit stays on that
        copy: it does not change another instance, another insert site
        that shares the memo entry, or the memoised prototype. The
        prototype is never handed out.

        Component patterns do not use this. ``Assembly._clone_instance``
        still shares the seed's Part across the pattern on purpose:
        those copies are one component placed many times, not many
        inserts.

        The copy is marked so evaluated B-reps of identical geometry
        can share one local solid (``kenforma.geometry.brep_cache``).
        The mark is not a pose. Placement stays on the ``PartInstance``.

        An open :meth:`undo_group` is not copied. The clone starts at
        depth 0, with no label, not dirty, and empty savepoint and
        token stacks, so ``undo()`` on it records its own mutations.
        """
        cloned = copy.deepcopy(self)
        cloned._prepare_independent_copy()
        return cloned

    def _prepare_independent_copy(self) -> None:
        """Mark this Part after ``independent_copy``: share B-rep, reset undo.

        Every memoised insert is an ``independent_copy``, so every
        instance — including the first — goes through here and can
        reuse the cached solid the same way later copies do.
        """
        registry = getattr(self, '_face_registry_store', None)
        if registry is not None:
            registry._part = self
        registration = getattr(self, '_registration_registry_store', None)
        if registration is not None:
            registration._part = self
        self._reset_undo_group_state()
        self._kenforma_share_brep = True

    def __deepcopy__(self, memo: dict) -> 'Part':
        """Deep copy, then drop any open undo group.

        History stacks are copied. Group depth, label, dirty flag,
        savepoints, and tokens are not copied at all: a clone is
        not inside the source's group, and an open savepoint is a
        full snapshot that would only be discarded. Values are
        written on the instance dict so a property of the same
        name is not invoked.

        ``_feature_index`` is rebuilt from the copied features.
        Copying the index itself binds every name twice.
        """
        skip = {
            '_undo_group_depth',
            '_undo_group_label',
            '_undo_group_dirty',
            '_undo_group_tokens',
            '_undo_group_savepoints',
            '_feature_index',
            '_history_changed_hooks',
        }
        clone = self.__class__.__new__(self.__class__)
        memo[id(self)] = clone
        for key, value in self.__dict__.items():
            if key in skip:
                continue
            clone.__dict__[key] = copy.deepcopy(value, memo)
        clone._feature_index = OccurrenceFeatureIndex(
            getattr(clone, '_features', ()))
        clone._history_changed_hooks = []
        clone._reset_undo_group_state()
        _preserve_config_ids(
            getattr(self, '_features', ()) or (),
            getattr(clone, '_features', ()) or (),
        )
        for node in getattr(clone, '_features', ()) or ():
            clone._watch_node(node)
        return clone

    @property
    def rollback_index(self) -> Optional[int]:
        """Current rollback position (None = all features active)."""
        return getattr(self, '_rollback_index', None)

    @property
    def rollback_feature_name(self) -> Optional[str]:
        """Name of the feature the rollback bar is parked after, or None."""
        rb = getattr(self, '_rollback_index', None)
        if rb is None:
            return None
        features = getattr(self, '_features', ())
        if rb < 0 or rb >= len(features):
            return None
        return features[rb].name

    @property
    def active_features(self) -> list:
        """Features included in the next rebuild.

        Not suppressed, at or before the rollback bar, and not a
        pattern or mirror whose source chain is inactive. The test
        itself is :func:`kenforma.part.active.active_feature_nodes`.
        This property is that list, so the viewport and the B-rep
        cannot grow a second copy of the rule.
        """
        return active_feature_nodes(self)

    # ── Sketch decorator ──────────────────────────────────────────────────────

    # ``sketch``, ``sketch_3d``, and ``derived_sketch`` are registered as
    # ``@register_feature`` plugins in ``kenforma/features/``.

    # ── Feature commands ──────────────────────────────────────────────────────

    # ``extrude``, ``cut_extrude``, ``union``, ``difference``, ``intersection``,
    # ``split``, ``intersect``, ``derived``, ``smooth_union``, ``helix``, and
    # ``polyline_path`` are registered as ``@register_feature`` plugins in
    # ``kenforma/features/``.

    def _resolve_path_feature(self, path_feature):
        """A helix, polyline, or 3D-sketch FeatureNode, or None."""
        if path_feature is None:
            return None
        if type(path_feature).__name__ == 'Sketch3D':
            name = getattr(path_feature, 'name', None)
            for feature in self._features:
                if feature.kind != 'sketch_3d':
                    continue
                stored = (feature.params or {}).get('sketch')
                if feature.name == name or stored is path_feature:
                    return feature
            raise ValueError(
                f"Part.sweep(path_feature={name!r}) is "
                "not a helix, polyline path, or 3D sketch in this part."
            )
        if isinstance(path_feature, FeatureNode):
            node = path_feature
        elif isinstance(path_feature, str):
            node = self.get_feature(path_feature)
            if node is None:
                raise ValueError(
                    f"Part.sweep(path_feature={path_feature!r}) is "
                    "not a helix, polyline path, or 3D sketch in this part."
                )
        else:
            raise TypeError(
                "Part.sweep(path_feature=...) needs a helix, a "
                "polyline path, a 3D sketch, or that feature's name, got "
                f"{type(path_feature).__name__}."
            )
        if getattr(node, 'kind', None) not in (
                'helix', 'polyline_path', 'sketch_3d'):
            raise ValueError(
                f"Part.sweep(path_feature={node.name!r}) is a "
                f"{node.kind!r}, not a helix, polyline path, or 3D sketch."
            )
        return node

    def _sketch_plane_obj(self, sketch):
        from kenforma.part._derived_sketch import PROFILE_SKETCH_KINDS

        name = getattr(sketch, 'name', None)
        for feature in self._features:
            if feature.kind not in PROFILE_SKETCH_KINDS:
                continue
            stored = (feature.params or {}).get('sketch')
            if feature.name == name or stored is sketch:
                return (feature.params or {}).get('plane_obj')
        return None

    def _uv_to_world_si(self, plane_obj, u, v):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            origin, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            return (
                origin[0] + u * ax[0] + v * ay[0],
                origin[1] + u * ax[1] + v * ay[1],
                origin[2] + u * ax[2] + v * ay[2],
            )
        offset = float(getattr(plane_obj, 'offset', 0.0) or 0.0)
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        if plane == SketchPlane.XZ:
            return (u, offset, v)
        if plane == SketchPlane.YZ:
            return (offset, u, v)
        return (u, v, offset)

    def _sketch_path_tangents(self, sketch):
        """World-SI tangents and an arc plane normal when the path is an arc."""
        from kenforma.geometry.sweep_path import (
            SAMPLE_COUNT, _construction_entity_ids,
        )

        plane_obj = self._sketch_plane_obj(sketch)
        tangents = []
        has_arc = bool(getattr(sketch, '_arcs', None))

        def _dir(u0, v0, u1, v1):
            a = self._uv_to_world_si(plane_obj, u0, v0)
            b = self._uv_to_world_si(plane_obj, u1, v1)
            return (b[0] - a[0], b[1] - a[1], b[2] - a[2])

        skip = _construction_entity_ids(sketch)
        for line in (getattr(sketch, '_lines', None) or {}).values():
            if id(line) in skip:
                continue
            tangents.append(_dir(line.start.x, line.start.y,
                                 line.end.x, line.end.y))
        for poly in (getattr(sketch, '_polylines', None) or {}).values():
            if id(poly) in skip:
                continue
            pts = (
                getattr(poly, 'points_si', None)
                or getattr(poly, 'points', None)
                or getattr(poly, '_points', None)
                or ()
            )
            coords = []
            for point in pts:
                if hasattr(point, 'x'):
                    coords.append((float(point.x), float(point.y)))
                else:
                    coords.append((float(point[0]), float(point[1])))
            for start, end in zip(coords, coords[1:]):
                tangents.append(_dir(start[0], start[1], end[0], end[1]))
        for arc in (getattr(sketch, '_arcs', None) or {}).values():
            if id(arc) in skip:
                continue
            start = float(getattr(arc, 'start_angle', 0.0)
                          or getattr(arc, '_start_rad', 0.0))
            sweep = float(getattr(arc, 'sweep_angle', 0.0)
                          or getattr(arc, '_sweep_rad', 0.0))
            last = SAMPLE_COUNT - 1
            for index in range(SAMPLE_COUNT):
                angle = start + sweep * (index / last)
                # Tangent of a circle in UV: (-R sin θ, R cos θ).
                tangents.append(_dir(
                    math.cos(angle), math.sin(angle),
                    math.cos(angle) - math.sin(angle) * 1e-3,
                    math.sin(angle) + math.cos(angle) * 1e-3,
                ))
        plane_normal = None
        if has_arc:
            from kenforma.geometry.sketch_frame import sketch_plane_frame
            from kenforma.sketch._base import SketchPlane

            frame = (
                sketch_plane_frame(plane_obj)
                if plane_obj is not None else None
            )
            if frame is not None:
                plane_normal = frame.normal
            else:
                plane = (
                    getattr(plane_obj, 'plane', SketchPlane.XY)
                    if plane_obj else SketchPlane.XY
                )
                if plane == SketchPlane.XZ:
                    plane_normal = (0.0, 1.0, 0.0)
                elif plane == SketchPlane.YZ:
                    plane_normal = (1.0, 0.0, 0.0)
                else:
                    plane_normal = (0.0, 0.0, 1.0)
        return tuple(tangents), plane_normal

    def _check_sweep_binormal(self, path_kind, path_node, spine_sk,
                              orientation, binormal, stored):
        from kenforma.geometry.sweep_path import (
            HELIX_AXIS, binormal_check_tangents, helix_sample_tangents,
            polyline_sample_tangents,
        )

        resolved = stored.get('orientation')
        if resolved != 'binormal' and orientation != 'binormal':
            return
        direction = stored.get('binormal') or binormal or HELIX_AXIS
        plane_normal = None
        if path_kind == 'helix' and path_node is not None:
            params = path_node.params or {}
            tangents = helix_sample_tangents(
                params['radius_si'], params['pitch_si'], params['turns'],
                params['hand'], params.get('end_radius_si'),
            )
        elif path_kind == 'polyline' and path_node is not None:
            tangents = polyline_sample_tangents(
                (path_node.params or {}).get('points_si') or ())
        elif path_kind == 'sketch' and spine_sk is not None:
            tangents, plane_normal = self._sketch_path_tangents(spine_sk)
        else:
            tangents = ((0.0, 0.0, 1.0),)
        binormal_check_tangents(direction, tangents, plane_normal)

    def _sweep_thin_si(self, thin, thin_dir, *, _method: str):
        """``(thin_si, thin_dir, display)``. All None when ``thin`` is None."""
        if thin is None:
            return None, 'both', None
        thin_si = self._to_si_length(thin, _method=_method, _arg_name='thin')
        direction = 'both' if thin_dir is None else str(thin_dir)
        return thin_si, direction, thin

    def _resolve_sweep_guide(self, ref):
        sk = self._resolve_sketch_ref(
            ref, _method='Part.sweep', _arg_name='guides')
        try:
            return self._require_path(
                sk, _method='Part.sweep', _arg_name='guides')
        except ValueError:
            curves = getattr(sk, '_curves', None) or {}
            if curves and not getattr(sk, '_circles', None) and not getattr(
                    sk, '_ellipses', None):
                return sk
            raise

    def _sweep_guide_names(
            self, feature_name, profile, guides,
            path_kind, path_node, spine_sk):
        from kenforma.geometry.sweep_path import (
            GUIDE_EMPTY, GUIDE_MULTI_EDGE, GUIDE_NOT_TOUCHING, GUIDE_TOO_MANY,
            POINT_GAP_M, spine_edge_count,
        )

        if guides is None:
            return []
        refs = self._flatten_loft_guides(guides)
        pairs = []
        for ref in refs:
            sk = self._resolve_sweep_guide(ref)
            pairs.append((sk.name, sk))
        if len(pairs) > 1:
            raise ValueError(
                GUIDE_TOO_MANY.format(name=feature_name, n=len(pairs)))
        names = [name for name, _sk in pairs]
        if names and spine_edge_count(
                path_kind=path_kind, path_node=path_node,
                spine_sk=spine_sk) > 1:
            raise ValueError(GUIDE_MULTI_EDGE.format(name=feature_name))
        for name, guide in pairs:
            guide_pts = self._loft_path_points_m(guide)
            if (
                    not guide_pts
                    or self._polyline_length_m(guide_pts) <= POINT_GAP_M):
                raise ValueError(GUIDE_EMPTY.format(g=name))
            if not self._sweep_guide_touches_profile(guide, profile):
                raise ValueError(GUIDE_NOT_TOUCHING.format(g=name))
        return names

    def _sweep_guide_touches_profile(self, guide, profile) -> bool:
        from kenforma.geometry.sweep_path import GUIDE_TOUCH_M

        guide_pts = self._loft_path_points_m(guide)
        if not guide_pts:
            return False
        return self._sweep_point_to_profile_m(
            guide_pts[0], profile) <= GUIDE_TOUCH_M

    @staticmethod
    def _polyline_length_m(pts) -> float:
        total = 0.0
        for a, b in zip(pts, pts[1:]):
            total += (
                (b[0] - a[0]) ** 2
                + (b[1] - a[1]) ** 2
                + (b[2] - a[2]) ** 2
            ) ** 0.5
        return total

    def _sweep_profile_plane_on(self, plane):
        """``(origin, normal)`` of a sketch plane, in metres."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane) if plane is not None else None
        if frame is not None:
            return frame.origin, frame.normal
        offset = float(getattr(plane, 'offset', 0.0)) if plane else 0.0
        kind = (
            getattr(plane, 'plane', SketchPlane.XY) if plane else SketchPlane.XY
        )
        if kind == SketchPlane.XZ:
            return (0.0, offset, 0.0), (0.0, 1.0, 0.0)
        if kind == SketchPlane.YZ:
            return (offset, 0.0, 0.0), (1.0, 0.0, 0.0)
        return (0.0, 0.0, offset), (0.0, 0.0, 1.0)

    def _sweep_point_to_profile_m(self, point, profile) -> float:
        """Metres from ``point`` to the profile curves in the profile plane.

        The in-plane gap to the curve and the out-of-plane offset are
        combined as ``hypot``. A circle uses the circle, not the sphere
        through its centre.
        """
        plane = self._plane_for_sketch(profile)
        origin, normal = self._sweep_profile_plane_on(plane)
        px, py, pz = point
        out = (
            (px - origin[0]) * normal[0]
            + (py - origin[1]) * normal[1]
            + (pz - origin[2]) * normal[2]
        )
        proj = (
            px - out * normal[0],
            py - out * normal[1],
            pz - out * normal[2],
        )
        circles = list((getattr(profile, '_circles', None) or {}).values())
        if len(circles) == 1:
            circ = circles[0]
            center = self._loft_xy_to_m(
                plane, float(circ.center.x), float(circ.center.y))
            radius = float(circ.radius)
            rho = (
                (proj[0] - center[0]) ** 2
                + (proj[1] - center[1]) ** 2
                + (proj[2] - center[2]) ** 2
            ) ** 0.5
            return (abs(rho - radius) ** 2 + out * out) ** 0.5
        pts = self._loft_section_points_m(profile)
        if pts:
            return (
                self._point_to_polyline_m(proj, pts) ** 2 + out * out
            ) ** 0.5
        from kenforma.sketch._spline_loop import construction_entity_ids
        skip = construction_entity_ids(profile)
        lines = [
            ln for ln in (getattr(profile, '_lines', None) or {}).values()
            if id(ln) not in skip
        ]
        if len(lines) == 1:
            ln = lines[0]
            return (
                self._point_to_polyline_m(proj, [
                    self._loft_xy_to_m(
                        plane, float(ln.start.x), float(ln.start.y)),
                    self._loft_xy_to_m(
                        plane, float(ln.end.x), float(ln.end.y)),
                ]) ** 2 + out * out
            ) ** 0.5
        return float('inf')

    def _sweep_profile_inradius_si(self, sketch):
        circles = list((getattr(sketch, '_circles', None) or {}).values())
        if len(circles) == 1:
            return float(circles[0].radius)
        # Span in the sketch's own 2D frame: a world x/y box is wrong
        # (and float-noise thin) for a section off the XY plane.
        polys = list((getattr(sketch, '_polylines', None) or {}).values())
        if len(polys) == 1 and polys[0].points_si:
            pts = [
                (float(x), float(y), 0.0)
                for x, y in polys[0].points_si
            ]
        else:
            pts = self._loft_section_points_m(sketch) or []
        if len(pts) < 3:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        width = max(xs) - min(xs)
        height = max(ys) - min(ys)
        span = min(width, height)
        if span <= 0.0:
            return None
        return 0.5 * span

    def _refuse_sweep_thin_too_thick(
            self, feature_name, profile, thin_si, thin_dir, thin_display):
        from kenforma.geometry.sweep_path import THIN_TOO_THICK

        if thin_si is None:
            return
        inward = float(thin_si)
        if thin_dir == 'outside':
            return
        if thin_dir == 'both':
            inward = float(thin_si) * 0.5
        inradius = self._sweep_profile_inradius_si(profile)
        if inradius is None:
            return
        if inward >= inradius - 1e-12:
            shown = thin_display if thin_display is not None else (
                f'{float(thin_si) * 1000.0:g} mm')
            raise ValueError(
                THIN_TOO_THICK.format(name=feature_name, t=shown))

    # ``sweep``, ``cut_sweep``, and ``cut_revolve`` are registered as ``@register_feature``
    # plugins in ``kenforma/features/``.

    def _current_z_offset(self) -> float:
        """Current Z stacking position in SI meters."""
        return getattr(self, '_z_stack', 0.0)

    def _advance_z_stack(self, delta_si: float) -> None:
        """Advance the Z stacking position by delta_si meters."""
        self._z_stack = getattr(self, '_z_stack', 0.0) + delta_si

    # ``revolve``, ``loft``, ``boundary``, ``import_step``, ``import_iges``, ``shell``, and ``draft`` are
    # registered as ``@register_feature`` plugins in ``kenforma/features/``.

    def draft_analysis(self, pull='Z', angle=None):
        """Classify named faces against a mould pull. Read-only.

        ``pull`` is the same vocabulary :meth:`draft` uses (``'Z'``,
        ``'+Z'``, a 3-vector, or a :class:`ReferenceAxis`). ``angle``
        is the required draft, an angle Quantity (``1 * deg``).

        Returns a :class:`~kenforma.analysis.draft.DraftReport` whose
        faces are ``positive``, ``negative``, ``requires-draft``,
        ``straddle``, or ``unknown``. Classification samples B-rep
        normals (OCC) and is never inferred from the analytic type
        alone. This is not a feature: nothing is registered and the
        save format does not change. The viewport colour overlay is
        a compiler opt-in from that report.

            report = part.draft_analysis(pull='Z', angle=1 * deg)
            assert report.kind_of('Boss.top') == 'positive'
        """
        from kenforma.analysis.draft import analyze_draft

        angle_si = self._to_si_angle(
            angle, _method='Part.draft_analysis', _arg_name='angle')
        if angle_si is None:
            raise TypeError(
                "Part.draft_analysis(angle=...) requires an angle Quantity "
                "(e.g. 1 * deg)."
            )
        if angle_si < 0.0:
            raise ValueError(
                "Part.draft_analysis(angle=...) needs a non-negative "
                "required draft."
            )
        try:
            return analyze_draft(self, pull=pull, angle=angle_si)
        except ValueError as exc:
            raise ValueError(
                f"Part.draft_analysis(pull=...) {exc}."
            ) from exc

    # ``thicken`` and ``offset_face`` are registered as ``@register_feature``
    # plugins in ``kenforma/features/``.

    # ``delete_face``, ``move_face``, and ``rotate_face`` are registered as
    # ``@register_feature`` plugins in ``kenforma/features/``.

    # ``wrap`` is registered as a ``@register_feature`` plugin in
    # ``kenforma/features/wrap.py``.

    def _rotate_face_axis(self, axis, *, label: str):
        """``(origin_si, unit direction)`` for ``Part.rotate_face``."""
        from kenforma.part.face_ops import ZERO_AXIS

        if isinstance(axis, (list, tuple)) and len(axis) == 2:
            origin, direction = axis
            origin_si = self._point3(
                origin, method='Part.rotate_face', arg='axis')
            return origin_si, self._rotate_face_direction(
                direction, label=label)

        if isinstance(axis, str):
            axis = self.named_edge(axis)
        try:
            direction, point, _named = self._axis_placement(axis)
        except TypeError as exc:
            raise TypeError(
                "Part.rotate_face(axis=...) needs (origin, direction) "
                "of a point and a vector, a straight named edge, or "
                f"part.axis.X/Y/Z, got {type(axis).__name__}."
            ) from exc
        origin_si = point or (0.0, 0.0, 0.0)
        mag = math.sqrt(sum(c * c for c in direction))
        if mag == 0.0 or not math.isfinite(mag):
            raise ValueError(ZERO_AXIS.format(name=label))
        return (
            tuple(float(c) for c in origin_si),
            tuple(float(c) / mag for c in direction),
        )

    def _rotate_face_direction(self, direction, *, label: str):
        """Unit 3-vector; Quantities or bare numbers."""
        from kenforma.part.face_ops import ZERO_AXIS
        from kenforma.units import meter

        if not (isinstance(direction, (list, tuple)) and len(direction) == 3):
            raise TypeError(
                "Part.rotate_face(axis=...) direction must be a "
                f"3-vector, got {type(direction).__name__}."
            )
        comps = []
        for raw in direction:
            if hasattr(raw, 'to'):
                try:
                    comps.append(float(raw.to(meter).magnitude))
                except pint.errors.DimensionalityError:
                    comps.append(float(raw.magnitude))
            else:
                try:
                    comps.append(float(raw))
                except (TypeError, ValueError) as exc:
                    raise TypeError(
                        "Part.rotate_face(axis=...) direction must be "
                        "a 3-vector of numbers or Quantities, got "
                        f"{type(raw).__name__}."
                    ) from exc
        if not all(math.isfinite(c) for c in comps):
            raise ValueError(ZERO_AXIS.format(name=label))
        mag = math.sqrt(sum(c * c for c in comps))
        if mag == 0.0:
            raise ValueError(ZERO_AXIS.format(name=label))
        return tuple(comps)

    # ── Angled datum planes and wrapped sections ─────────────────────────────

    _RESERVED_PLANE_NAMES = frozenset({'XY_plane', 'XZ_plane', 'YZ_plane'})
    _RESERVED_AXIS_NAMES = frozenset({'X', 'Y', 'Z'})

    def _claim_geometry_name(self, name: str, error_cls) -> None:
        """One namespace for planes, wraps, features, and XY/XZ/YZ."""
        if (name in self._RESERVED_PLANE_NAMES
                or name in self._RESERVED_AXIS_NAMES
                or name in self._feature_index
                or name in getattr(self, '_datum_planes', {})
                or name in getattr(self, '_datum_axes', {})
                or name in getattr(self, '_datum_points', {})
                or name in getattr(self, '_datum_csys', {})):
            raise error_cls(
                f"'{name}' is already used by a plane, a feature, or a "
                f"wrapped section.",
                code='duplicate_name')

    def _lookup_wrapped(self, ref):
        """A ``WrappedSection`` from the object, its node, or its name."""
        from kenforma.geometry.wrap_sketch import WrappedSection

        if isinstance(ref, WrappedSection):
            return ref
        node = ref if isinstance(ref, FeatureNode) else None
        if isinstance(ref, str):
            node = self._feature_index.get(ref)
        if node is None or getattr(node, 'kind', None) != 'wrapped_section':
            return None
        params = node.params or {}
        return WrappedSection(
            name=node.name,
            sketch_name=params.get('sketch') or '',
            surface=params.get('surface') or 'cylinder',
            radius=float(params.get('radius') or 0.0),
            half_angle=params.get('half_angle'),
            axis=tuple(params.get('axis') or (0.0, 0.0, 1.0)),
            origin=tuple(params.get('origin') or (0.0, 0.0, 0.0)),
            carrier=params.get('carrier'),
        )

    def _refuse_wrapped(self, ref, *, feature: str, verb: str) -> None:
        section = self._lookup_wrapped(ref)
        if section is None:
            return
        from kenforma.geometry.wrap_sketch import (
            WrapLoftError, planar_refusal,
        )
        raise WrapLoftError(planar_refusal(feature, section.sketch_name, verb))

    def _point3(self, point, *, method: str, arg: str) -> tuple:
        if isinstance(point, (list, tuple)) and len(point) == 3:
            return tuple(self._to_si_length(component, _method=method, _arg_name=arg)
                         for component in point)
        raise TypeError(
            f"{method}({arg}=...) needs a point of three length "
            f"Quantities, got {type(point).__name__}.")

    def _axis_placement(self, axis):
        """``(direction, point_on_axis or None, named_edge)``."""
        from kenforma.geometry.datum_plane import PlaneConstructionError
        from kenforma.geometry.edge import EdgeFrame

        if isinstance(axis, ReferenceAxis):
            direction = tuple(float(c) for c in axis.direction)
            origin = tuple(float(c) for c in getattr(
                axis, 'origin', (0.0, 0.0, 0.0)))
            # Principal X/Y/Z through the world origin keep the
            # shipped (direction, None, False) form so
            # plane_through_axis frames stay bit-identical.
            if (axis.name in ('X', 'Y', 'Z')
                    and origin == (0.0, 0.0, 0.0)):
                return direction, None, False
            return direction, origin, True
        if isinstance(axis, EdgeFrame):
            frame = axis
        else:
            raw = getattr(axis, 'frame', None)
            # NamedEdge.frame is a method; EdgeFrame is an attribute.
            frame = raw() if callable(raw) else raw
        if isinstance(frame, EdgeFrame):
            if frame.kind != 'line' or frame.direction is None:
                raise PlaneConstructionError(
                    'named edge is not a line.', code='not_a_line')
            return (tuple(float(c) for c in frame.direction),
                    tuple(float(c) for c in frame.point), True)
        raise TypeError(
            "Part.plane_through_axis(axis=...) needs part.axis.X/Y/Z, "
            "a user reference axis, or a straight named edge, got "
            f"{type(axis).__name__}.")

    def _store_datum(self, frame, placement: str, name: str) -> ReferencePlane:
        from kenforma.geometry.sketch_frame import sketch_plane_enum_for_frame

        enum_name = sketch_plane_enum_for_frame(frame) or 'XY'
        offset = sum(o * n for o, n in zip(frame.origin, frame.normal))
        plane = ReferencePlane(
            name=name,
            plane=SketchPlane(enum_name),
            offset=offset,
            frame=frame,
            placement=placement,
        )
        self._datum_planes[name] = plane
        return plane

    def plane_through_axis(
        self,
        axis,
        angle,
        *,
        name: Optional[str] = None,
        origin=None,
    ) -> ReferencePlane:
        """Right-handed datum plane through an axis at ``angle``."""
        from kenforma.geometry.datum_plane import (
            PlaneConstructionError,
            default_axis_origin,
            distance_to_axis,
            frame_through_axis,
        )

        plane_name = name or self._auto_name('Datum')
        self._claim_geometry_name(plane_name, PlaneConstructionError)
        direction, point_on_axis, named_edge = self._axis_placement(axis)
        angle_rad = self._to_si_angle(
            angle, _method='Part.plane_through_axis', _arg_name='angle')
        if named_edge:
            anchor = point_on_axis
        else:
            anchor = point_on_axis or (0.0, 0.0, 0.0)
        if origin is None:
            origin_si = default_axis_origin(
                direction, point_on_axis=point_on_axis, named_edge=named_edge)
        else:
            origin_si = self._point3(
                origin, method='Part.plane_through_axis', arg='origin')
            if distance_to_axis(origin_si, anchor, direction) > 1e-9:
                raise PlaneConstructionError(
                    'origin is more than 1e-9 m off the axis.',
                    code='point_off_axis')
        frame = frame_through_axis(direction, angle_rad, origin_si)
        return self._store_datum(frame, 'through_axis', plane_name)

    def plane_through_points(
        self,
        p1,
        p2,
        p3,
        *,
        name: Optional[str] = None,
    ) -> ReferencePlane:
        """Datum plane through three points. Origin is ``p1``."""
        from kenforma.geometry.datum_plane import (
            PlaneConstructionError, frame_through_points,
        )

        plane_name = name or self._auto_name('Datum')
        self._claim_geometry_name(plane_name, PlaneConstructionError)
        frame = frame_through_points(
            self._point3(p1, method='Part.plane_through_points', arg='p1'),
            self._point3(p2, method='Part.plane_through_points', arg='p2'),
            self._point3(p3, method='Part.plane_through_points', arg='p3'),
        )
        return self._store_datum(frame, 'through_points', plane_name)

    def _sketch_holding(self, entity):
        for feature in self._features:
            if feature.kind != 'sketch':
                continue
            sketch = (feature.params or {}).get('sketch')
            if sketch is None:
                continue
            for collection in ('_lines', '_polylines', '_arcs', '_circles',
                               '_curves', '_ellipses', '_style_splines', '_texts'):
                for item in (getattr(sketch, collection, None) or {}).values():
                    if item is entity:
                        return sketch, (feature.params or {}).get('plane_obj')
        return None, None

    def _curve_parameter(self, curve, at, kind: str):
        """``(mode, t or point)``. A bare float is the parameter ``t``."""
        from kenforma.geometry.datum_plane import PlaneConstructionError

        if isinstance(at, bool):
            raise TypeError(
                "Part.plane_normal_to_curve(at=...) needs a parameter "
                "in [0, 1] or a point, got bool.")
        if isinstance(at, (int, float)):
            return 't', float(at)
        if hasattr(at, '_x_si') and hasattr(at, '_y_si'):
            return 'point', (float(at._x_si), float(at._y_si))
        if isinstance(at, (list, tuple)) and len(at) in (2, 3):
            return 'point', tuple(
                self._to_si_length(
                    component, _method='Part.plane_normal_to_curve',
                    _arg_name='at')
                for component in at[:2])
        if hasattr(at, 'to'):
            try:
                magnitude = float(at.to('').magnitude)
            except Exception:
                magnitude = None
            if magnitude is not None and getattr(at, 'dimensionless', False):
                return 't', magnitude
        raise TypeError(
            "Part.plane_normal_to_curve(at=...) needs a parameter in "
            f"[0, 1] or a point, got {type(at).__name__}.")

    def plane_normal_to_curve(
        self,
        curve,
        at,
        *,
        name: Optional[str] = None,
    ) -> ReferencePlane:
        """Datum plane whose normal is the curve tangent at ``at``."""
        from kenforma.geometry.datum_plane import (
            PlaneConstructionError,
            arc_at,
            frame_normal_to_tangent,
            lift_point,
            lift_tangent,
            line_at,
            nearest_on_arc,
            nearest_on_segments,
            polyline_at,
        )
        from kenforma.geometry.sketch_frame import sketch_plane_frame

        plane_name = name or self._auto_name('Datum')
        self._claim_geometry_name(plane_name, PlaneConstructionError)
        sketch, plane_obj = self._sketch_holding(curve)
        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is None:
            raise PlaneConstructionError(
                'curve is not a line, polyline, or arc on a sketch plane.',
                code='curve_kind')

        mode, payload = self._curve_parameter(curve, at, 'curve')
        if hasattr(curve, '_points_si'):
            points = list(curve._points_si)
            if mode == 'point':
                t, distance = nearest_on_segments(points, payload, closed=True)
                if distance > 1e-9:
                    raise PlaneConstructionError(
                        'point is more than 1e-9 m off the curve.',
                        code='point_off_curve')
            else:
                t = payload
            point_xy, tangent_xy = polyline_at(points, t, closed=True)
        elif hasattr(curve, '_sweep_rad') and hasattr(curve, '_radius_si'):
            center = (float(curve._center._x_si), float(curve._center._y_si))
            if mode == 'point':
                t, distance = nearest_on_arc(
                    center, curve._radius_si, curve.start_angle,
                    curve.sweep_angle, payload)
                if distance > 1e-9:
                    raise PlaneConstructionError(
                        'point is more than 1e-9 m off the curve.',
                        code='point_off_curve')
            else:
                t = payload
            point_xy, tangent_xy = arc_at(
                center, curve._radius_si, curve.start_angle,
                curve.sweep_angle, t)
        elif hasattr(curve, '_start') and hasattr(curve, '_end'):
            start = (float(curve._start._x_si), float(curve._start._y_si))
            end = (float(curve._end._x_si), float(curve._end._y_si))
            if mode == 'point':
                t, distance = nearest_on_segments(
                    (start, end), payload, closed=False)
                if distance > 1e-9:
                    raise PlaneConstructionError(
                        'point is more than 1e-9 m off the curve.',
                        code='point_off_curve')
            else:
                t = payload
            located, tangent_xy = line_at(start, end, t)
            point_xy = (located[0], located[1])
        else:
            raise PlaneConstructionError(
                'curve is not a line, polyline, or arc.',
                code='curve_kind')

        origin = lift_point(point_xy, frame)
        tangent = lift_tangent(tangent_xy, frame)
        placed = frame_normal_to_tangent(origin, tangent)
        return self._store_datum(placed, 'normal_to_curve', plane_name)

    def _sketch_samples(self, sketch) -> list:
        samples = []
        for polyline in (getattr(sketch, '_polylines', None) or {}).values():
            samples.extend(list(getattr(polyline, '_points_si', None) or ()))
        for line in (getattr(sketch, '_lines', None) or {}).values():
            samples.append((float(line._start._x_si), float(line._start._y_si)))
            samples.append((float(line._end._x_si), float(line._end._y_si)))
        return samples

    def wrap_section(
        self,
        sketch,
        *,
        radius=None,
        axis=None,
        origin=None,
        carrier=None,
        name: Optional[str] = None,
    ):
        """Wrap ``sketch`` onto a cylinder or a cone. No section-type argument."""
        import math

        from kenforma.geometry.datum_plane import (
            angle0_basis, closest_point_on_axis, distance_to_axis,
        )
        from kenforma.geometry.wrap_sketch import (
            WrapSketchError,
            WrappedSection,
            cone_radius,
            read_carrier,
        )

        section_name = name or self._auto_name('Wrap')
        self._claim_geometry_name(section_name, WrapSketchError)
        sk = self._resolve_sketch(sketch)
        if sk is None:
            raise TypeError(
                "Part.wrap_section(sketch=...) needs a Sketch or a sketch "
                f"function, got {type(sketch).__name__}.")
        self.refuse_spline_on_wrap(sk)

        surface = 'cylinder'
        half_angle = None
        axis_raw = (0.0, 0.0, 1.0)
        anchor = (0.0, 0.0, 0.0)
        apex = None
        carrier_axis = None
        carrier_radius = None
        carrier_id = None
        if isinstance(carrier, str):
            carrier_id = carrier
        elif hasattr(carrier, 'identifier'):
            carrier_id = carrier.identifier
        elif isinstance(carrier, dict):
            carrier_id = carrier.get('carrier')

        if carrier is not None:
            info = read_carrier(carrier, self)
            surface = info['surface']
            axis_raw = info['axis']
            anchor = info['point']
            apex = info['apex']
            half_angle = info['half_angle']
            carrier_axis = info['axis']
            carrier_radius = info['radius']

        if axis is None:
            _u0, _v0, axis_vec = angle0_basis(axis_raw)
        else:
            direction, _point, _named = self._axis_placement(axis)
            _u0, _v0, axis_vec = angle0_basis(direction)
            if carrier_axis is not None:
                _cu, _cv, carrier_vec = angle0_basis(carrier_axis)
                if 1.0 - sum(a * b for a, b in zip(axis_vec, carrier_vec)) > 1e-9:
                    raise WrapSketchError(
                        'axis does not match the carrier axis.',
                        code='axis_disagrees')

        if origin is None:
            origin_si = closest_point_on_axis(anchor, axis_vec)
        else:
            origin_si = self._point3(
                origin, method='Part.wrap_section', arg='origin')
            if distance_to_axis(origin_si, anchor, axis_vec) > 1e-9:
                raise WrapSketchError(
                    'origin is more than 1e-9 m off the axis.',
                    code='point_off_axis')

        if radius is not None:
            radius_m = self._to_si_length(
                radius, _method='Part.wrap_section', _arg_name='radius')
        elif surface == 'cylinder' and carrier_radius is not None:
            radius_m = float(carrier_radius)
        elif surface == 'cone' and apex is not None and half_angle is not None:
            along = sum((origin_si[i] - apex[i]) * axis_vec[i] for i in range(3))
            radius_m = along * math.tan(float(half_angle))
        else:
            raise TypeError(
                "Part.wrap_section(radius=...) needs a length Quantity.")

        if radius_m <= 0.0:
            code = 'cone_radius_collapsed' if surface == 'cone' else 'non_positive_radius'
            raise WrapSketchError(
                'wrap radius must be positive.', code=code)

        if surface == 'cone' and half_angle is not None:
            for s_coord, z_coord in self._sketch_samples(sk):
                if cone_radius(radius_m, half_angle, z_coord) <= 0.0:
                    raise WrapSketchError(
                        'cone radius collapsed at a vertex.',
                        code='cone_radius_collapsed')

        section = WrappedSection(
            name=section_name,
            sketch_name=sk.name,
            surface=surface,
            radius=float(radius_m),
            half_angle=None if half_angle is None else float(half_angle),
            axis=axis_vec,
            origin=origin_si,
            carrier=carrier_id,
        )
        node = FeatureNode(
            name=section_name,
            kind='wrapped_section',
            params={
                'sketch': sk.name,
                'surface': section.surface,
                'radius': section.radius,
                'half_angle': section.half_angle,
                'axis': section.axis,
                'origin': section.origin,
                'carrier': section.carrier,
            },
        )
        self._register_feature(node)
        return section

    def _loft_section(self, ref, *, index: int):
        """``('wrapped', section)`` or ``('planar', sketch)``."""
        from kenforma.geometry.wrap_sketch import (
            WrapLoftError, profile_kind_refusal, profile_vertices,
        )

        wrapped = self._lookup_wrapped(ref)
        if wrapped is not None:
            sketch_node = self._feature_index.get(wrapped.sketch_name)
            sketch = None
            if sketch_node is not None and sketch_node.kind == 'sketch':
                sketch = (sketch_node.params or {}).get('sketch')
            # A curve-only source still fails here, before profile_kind.
            self._require_profile(
                sketch, _method='Part.loft', _arg_name=f'sketches[{index}]')
            if profile_vertices(sketch) is None:
                raise WrapLoftError(
                    profile_kind_refusal(
                        getattr(self, '_loft_feature_name', 'Loft'),
                        wrapped.sketch_name),
                    code='profile_kind')
            return 'wrapped', wrapped, sketch
        sketch = self._require_profile(
            self._resolve_sketch(ref),
            _method='Part.loft',
            _arg_name=f'sketches[{index}]',
        )
        if sketch is None:
            raise TypeError(
                f"Part.loft(sketches[{index}]=...) needs a Sketch or a "
                f"sketch function, got {type(ref).__name__}.")
        return 'planar', None, sketch

    def _check_wrapped_loft(self, feature_name: str, resolved) -> None:
        """Vertex count and world winding, only when a section is wrapped."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.geometry.wrap_sketch import (
            WrapLoftError,
            lift_planar,
            profile_vertices,
            vertex_count_refusal,
            winding_refusal,
            windings_oppose,
            world_points_of_section,
        )

        worlds = []
        labels = []
        counts = []
        for kind, section, sketch in resolved:
            uv = profile_vertices(sketch)
            count = 0 if uv is None else len(uv)
            if kind == 'wrapped':
                worlds.append(world_points_of_section(section, sketch))
                labels.append(section.sketch_name)
            else:
                if uv is None:
                    worlds.append(None)
                else:
                    plane_obj = None
                    for feature in self._features:
                        if (feature.kind == 'sketch'
                                and (feature.params or {}).get('sketch') is sketch):
                            plane_obj = (feature.params or {}).get('plane_obj')
                            break
                    frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
                    worlds.append(None if frame is None else lift_planar(frame, uv))
                labels.append(sketch.name)
            counts.append(count)
        for index in range(len(counts) - 1):
            if counts[index] != counts[index + 1]:
                raise WrapLoftError(
                    vertex_count_refusal(
                        feature_name, counts[index], counts[index + 1],
                        labels[index], labels[index + 1]),
                    code='vertex_count')
        for index in range(len(worlds) - 1):
            left, right = worlds[index], worlds[index + 1]
            if not left or not right:
                continue
            if windings_oppose(left, right):
                raise WrapLoftError(
                    winding_refusal(
                        feature_name, labels[index], labels[index + 1]),
                    code='winding')

    # ── Reference plane creation ───────────────────────────────────────────────

    def offset_plane(
        self,
        from_plane: ReferencePlane,
        offset:     Union[float, object],
        *,
        name:       Optional[str] = None,
        flip:       bool = False,
    ) -> ReferencePlane:
        """Create a reference plane offset from an existing plane.

        ``flip=True`` reverses the inward cut sense used by
        ``thread_hole``, ``hole``, ``oring_groove`` and ``sae_port``.
        The plane still sits at ``offset`` along the source plane's
        normal; the hole helpers then travel the opposite way
        (``cut_extrude`` ``'+Z'`` instead of ``'-Z'``) so a face
        whose natural normal points away from the body can still be
        entered. ``flip=True`` on an already-flipped plane un-flips
        it. An explicit ``direction=`` on the helper overrides this.

        An offset of a framed datum keeps that tilt: origin moves by
        ``offset`` along the parent's normal. An offset of XY / XZ /
        YZ is still the principal plane at that distance.
        """
        plane_name = name or self._auto_name('Plane')
        offset_si  = self._to_si_length(offset, _method='Part.offset_plane', _arg_name='offset')
        inherited = bool(getattr(from_plane, 'flipped', False))
        from kenforma.geometry.sketch_frame import (
            SketchPlaneFrame, placed_sketch_frame,
        )

        frame = None
        placed = placed_sketch_frame(from_plane)
        # Only datums (a truthy placement tag) keep the frame.
        # Face and host offsets stay enum @ d, bit-identical to main.
        if placed is not None and getattr(from_plane, 'placement', None):
            ox, oy, oz = placed.origin
            nx, ny, nz = placed.normal
            frame = SketchPlaneFrame(
                (ox + offset_si * nx, oy + offset_si * ny, oz + offset_si * nz),
                placed.ax_x, placed.ax_y, placed.normal,
            )
            from kenforma.geometry.datum_plane import PlaneConstructionError

            plane = ReferencePlane(
                name     = plane_name,
                plane    = from_plane.plane,
                offset   = sum(o * n for o, n in zip(frame.origin, frame.normal)),
                flipped  = bool(flip) ^ inherited,
                frame    = frame,
                # placement means "the frame is the authority" (hash, pick, SDF).
                placement= getattr(from_plane, 'placement', None),
            )
            self._claim_geometry_name(plane_name, PlaneConstructionError)
            self._datum_planes[plane_name] = plane
            return plane
        return ReferencePlane(
            name     = plane_name,
            plane    = from_plane.plane,
            offset   = offset_si,
            flipped  = bool(flip) ^ inherited,
            frame    = None,
            placement= None,
        )

    def plane_from_face(
        self,
        face,
        name: Optional[str] = None,
    ) -> ReferencePlane:
        """A ``ReferencePlane`` sitting on a named planar face.

        ``face`` is a handle — ``'Boss.top'``, a user alias, or a
        ``NamedFace`` — not a guessed OCC id. Origin is on the face,
        normal is the face normal, and the X/Y axes come from the
        face's existing frame when it has one (a cap whose normal
        agrees with XY / XZ / YZ, including XZ's left-handed
        convention), otherwise a stable right-handed basis.

        ``@part.sketch`` takes a ``ReferencePlane``, not a face id.
        This is the constructor that turns the handle into one, so
        ``sk.line`` / ``sk.circle`` work the same way they do on XY.

        A cylinder or other non-planar surface raises
        :class:`~kenforma.export.step.FeatureBuildError`. Guessing a
        plane from an axis is worse than a named refusal.
        """
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.sketch_frame import (
            sketch_frame_from_face, sketch_plane_enum_for_frame,
        )

        handle = _as_context_handle(face)
        if handle is not None:
            return self._plane_from_host_handle(handle, name)

        if hasattr(face, 'identifier'):
            identifier = face.identifier
        else:
            identifier = str(face)

        # Resolve the handle the same way named_face does: aliases
        # work, a consumed face raises FaceNotActiveError, a miss is
        # KeyError. The geometry then says whether it is a plane.
        identifier = self.named_face(identifier).identifier

        face_frame = named_face_frame(self, identifier)
        if face_frame is None:
            # A suppress line sits before this sketch. The published
            # walk has dropped the face; the registration registry
            # still has it, which is what the sketch plane is built from.
            self._ensure_face_registry()
            registration = getattr(self, '_registration_registry', None)
            if registration is not None:
                face_frame = named_face_frame(
                    self, identifier, registry=registration)
        if face_frame is None:
            raise FeatureBuildError(
                f"{identifier} has no plane a sketch can sit on. "
                f"Name a planar face (Boss.top), not a guessed id."
            )
        if not getattr(face_frame, 'is_plane', False):
            kind = getattr(face_frame, 'kind', 'non-planar surface')
            raise FeatureBuildError(
                f"{identifier} is a {kind}, not a plane. A sketch "
                f"has to sit on a planar face — a cylinder has an "
                f"axis, not a plane."
            )

        placed = sketch_frame_from_face(face_frame)
        if placed is None:
            raise FeatureBuildError(
                f"{identifier} is not a flat face a sketch can sit on. "
                f"A cylinder has an axis, not a plane."
            )

        plane_name = name or self._auto_name('Plane')
        enum_name = sketch_plane_enum_for_frame(placed)
        sketch_plane = {
            'XY': SketchPlane.XY,
            'XZ': SketchPlane.XZ,
            'YZ': SketchPlane.YZ,
        }.get(enum_name, SketchPlane.XY)
        offset_si = (
            placed.origin[0] * placed.normal[0]
            + placed.origin[1] * placed.normal[1]
            + placed.origin[2] * placed.normal[2]
        )
        return ReferencePlane(
            name        = plane_name,
            plane       = sketch_plane,
            offset      = float(offset_si),
            frame       = placed,
            source_face = identifier,
        )

    def _plane_from_host_handle(self, handle, name: Optional[str]) -> ReferencePlane:
        """Resolve a ``ContextHandle`` against the live host Part (R2 / K4).

        Published registry only. The owning feature must be in
        ``active_feature_nodes``. Never ``_registration_registry``.
        ``name=`` is required so ``_auto_name('Plane')`` is not called.
        """
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.hashing import GeometryHashError, part_geometry_hash
        from kenforma.geometry.registry import FaceNotActiveError, FaceStatus
        from kenforma.geometry.sketch_frame import (
            sketch_frame_from_face, sketch_plane_enum_for_frame,
            sketch_plane_frame,
        )
        from kenforma.part.active import active_feature_nodes
        from kenforma.part.feature_names import lookup_face_source, split_selector

        if name is None:
            raise ValueError(
                'plane_from_face on a ContextHandle requires name= '
                '(the slot key).'
            )

        host = getattr(handle, 'host', None)
        instance_name = handle.instance_name
        stable_id = handle.stable_id
        kind = handle.kind
        part_name = getattr(handle, 'host_part_name', None) or getattr(
            host, 'name', instance_name,
        )
        prefix = f'{instance_name} ({part_name})'

        if host is None:
            raise ValueError(f'{prefix} has no face {stable_id}.')

        try:
            part_geometry_hash(host)
        except GeometryHashError:
            self._host_geometry_uncacheable = True

        if kind == 'plane':
            datum = (
                stable_id if str(stable_id).endswith('_plane')
                else f'{stable_id}_plane'
            )
            host_plane = getattr(host, datum, None)
            if host_plane is None:
                raise ValueError(f'{prefix} has no face {stable_id}.')
            placed = getattr(host_plane, 'frame', None)
            if placed is None:
                placed = sketch_plane_frame(
                    getattr(host_plane.plane, 'value', host_plane.plane),
                    getattr(host_plane, 'offset', 0.0) or 0.0,
                )
            if placed is not None:
                from kenforma.assembly import pose_frame
                placed = pose_frame(host, placed)
            enum_name = sketch_plane_enum_for_frame(placed) if placed else 'XY'
            sketch_plane = {
                'XY': SketchPlane.XY,
                'XZ': SketchPlane.XZ,
                'YZ': SketchPlane.YZ,
            }.get(enum_name, SketchPlane.XY)
            offset_si = getattr(host_plane, 'offset', 0.0) or 0.0
            return ReferencePlane(
                name=name,
                plane=sketch_plane,
                offset=float(offset_si),
                frame=placed,
                source_face=None,
                source_kind='host',
                source_instance=instance_name,
                source_id=stable_id,
                source_handle_kind='plane',
            )

        ensure_host = getattr(host, '_ensure_face_registry', None)
        if callable(ensure_host):
            ensure_host()
        registry = getattr(host, '_face_registry', None)
        published = registry.find(stable_id) if registry is not None else None
        from kenforma.assembly import _context_owner_id
        owner_id = _context_owner_id(host, stable_id, published)
        stem, _rest = split_selector(owner_id)
        owner = lookup_face_source(host, stem)
        active = active_feature_nodes(host)
        if owner is not None and not any(node is owner for node in active):
            from kenforma.assembly import _host_inactive_cause
            cause = _host_inactive_cause(host, owner) or 'is skipped'
            raise ValueError(
                f"{prefix}: Face '{stable_id}' is not on the solid; "
                f"feature '{getattr(owner, 'name', stem)}' {cause}."
            )

        if published is None:
            if owner is not None:
                from kenforma.assembly import _host_inactive_cause
                cause = _host_inactive_cause(host, owner)
                if cause is not None:
                    raise ValueError(
                        f"{prefix}: Face '{stable_id}' is not on the solid; "
                        f"feature '{getattr(owner, 'name', stem)}' {cause}."
                    )
            raise ValueError(f'{prefix} has no face {stable_id}.')

        if getattr(published, 'status', None) is not None and (
                published.status != FaceStatus.ACTIVE):
            try:
                registry.get_active(published.identifier)
            except FaceNotActiveError as exc:
                raise FaceNotActiveError(f'{prefix}: {exc}') from exc

        try:
            face_frame = named_face_frame(
                host, published.identifier, registry=registry,
            )
        except FaceNotActiveError as exc:
            raise FaceNotActiveError(f'{prefix}: {exc}') from exc
        if face_frame is None:
            raise FeatureBuildError(
                f"{prefix}: {stable_id} has no plane a sketch can sit on. "
                f"Name a planar face (Boss.top), not a guessed id."
            )
        if not getattr(face_frame, 'is_plane', False):
            surface = getattr(face_frame, 'kind', 'non-planar surface')
            raise FeatureBuildError(
                f"{prefix}: {stable_id} is a {surface}, not a plane. "
                f"A sketch has to sit on a planar face — a cylinder has "
                f"an axis, not a plane."
            )

        from kenforma.assembly import pose_frame
        posed = pose_frame(host, face_frame)
        placed = sketch_frame_from_face(posed)
        if placed is None:
            raise FeatureBuildError(
                f"{prefix}: {stable_id} is not a flat face a sketch "
                f"can sit on. A cylinder has an axis, not a plane."
            )

        enum_name = sketch_plane_enum_for_frame(placed)
        sketch_plane = {
            'XY': SketchPlane.XY,
            'XZ': SketchPlane.XZ,
            'YZ': SketchPlane.YZ,
        }.get(enum_name, SketchPlane.XY)
        offset_si = (
            placed.origin[0] * placed.normal[0]
            + placed.origin[1] * placed.normal[1]
            + placed.origin[2] * placed.normal[2]
        )
        return ReferencePlane(
            name=name,
            plane=sketch_plane,
            offset=float(offset_si),
            frame=placed,
            source_face=None,
            source_kind='host',
            source_instance=instance_name,
            source_id=stable_id,
            source_handle_kind=kind,
        )

    # ── User reference geometry (SW 2026 §23.7) ────────────────────────────────

    def _migrate_reference_geometry(self) -> None:
        """Fill missing save-format keys so a pre-2026-11 pickle loads."""
        data = self.__dict__
        data.setdefault('_datum_axes', {})
        data.setdefault('_datum_points', {})
        data.setdefault('_datum_csys', {})
        # Rebuild missing table entries from feature nodes so a pickle
        # that stored the tree but not the side tables still resolves.
        for node in data.get('_features') or ():
            kind = getattr(node, 'kind', None)
            params = getattr(node, 'params', None) or {}
            name = getattr(node, 'name', None)
            if not name:
                continue
            if kind == 'reference_axis' and name not in data['_datum_axes']:
                data['_datum_axes'][name] = ReferenceAxis(
                    name=name,
                    direction=tuple(params.get('direction') or (0.0, 0.0, 1.0)),
                    origin=tuple(params.get('origin_si') or (0.0, 0.0, 0.0)),
                    construction=params.get('construction'),
                )
            elif kind == 'reference_point' and name not in data['_datum_points']:
                data['_datum_points'][name] = ReferencePoint(
                    name=name,
                    point=tuple(params.get('point_si') or (0.0, 0.0, 0.0)),
                    construction=params.get('construction'),
                )
            elif kind == 'coordinate_system' and name not in data['_datum_csys']:
                data['_datum_csys'][name] = CoordinateSystem(
                    name=name,
                    origin=tuple(params.get('origin_si') or (0.0, 0.0, 0.0)),
                    x_dir=tuple(params.get('x_dir') or (1.0, 0.0, 0.0)),
                    y_dir=tuple(params.get('y_dir') or (0.0, 1.0, 0.0)),
                    z_dir=tuple(params.get('z_dir') or (0.0, 0.0, 1.0)),
                )

    def _unwrap_axis_name(self, axis):
        """``'Cyl'`` from a ``ReferenceAxis`` or ``\"ReferenceAxis('Cyl')\"``."""
        if isinstance(axis, ReferenceAxis):
            return axis.name
        if not isinstance(axis, str):
            return None
        text = axis.strip()
        if text.startswith('ReferenceAxis(') and text.endswith(')'):
            text = text[len('ReferenceAxis('):-1].strip().strip("'\"")
        if text.startswith('user:'):
            text = text[5:]
        return text

    def _datum_token(self, value):
        """Stable name/id for a datum, plane, or face argument."""
        if value is None:
            return None
        if isinstance(value, (ReferenceAxis, ReferencePoint, CoordinateSystem)):
            return value.name
        name = getattr(value, 'name', None)
        if name:
            return str(name)
        ident = getattr(value, 'identifier', None)
        if ident:
            return str(ident)
        if isinstance(value, str):
            return value
        if isinstance(value, (list, tuple)) and len(value) == 3:
            try:
                return [float(c) if not hasattr(c, 'to') else float(
                    self._to_si_length(c, _method='Part.reference_point',
                                      _arg_name='token'))
                        for c in value]
            except (TypeError, ValueError):
                return None
        return None

    def _pattern_axis_token(self, axis) -> str:
        """Save-form axis string. Every user axis is ``user:<name>``."""
        name = self._unwrap_axis_name(axis)
        if not name:
            name = str(axis)
        return f'user:{name}'

    def _replace_node_params(self, node, updates: dict) -> None:
        """Replace ``node.params`` keys via a copy (undo / hash stay put)."""
        current = dict(node.params or {})
        changed = False
        for key, value in updates.items():
            if current.get(key) != value:
                current[key] = value
                changed = True
        if changed:
            node.params = current

    def _assert_datum_deactivation_ok(
            self, feature, *, action: str, rollback_index=None) -> None:
        """Refuse suppress/delete/rollback that would stale an active pattern.

        Raises before any tree write, so there is no undo entry and the
        registry is unchanged.
        """
        from kenforma.geometry.reference import ReferenceGeometryError

        lost_axes = set()
        inactive_ids = set()
        if action == 'rollback':
            limit = rollback_index
            for i, node in enumerate(self._features):
                if limit is not None and i > limit:
                    inactive_ids.add(id(node))
                    if getattr(node, 'kind', None) == 'reference_axis':
                        lost_axes.add(node.name)
        elif feature is not None:
            inactive_ids.add(id(feature))
            if getattr(feature, 'kind', None) == 'reference_axis':
                lost_axes.add(feature.name)
            for axis_node in self._features:
                if getattr(axis_node, 'kind', None) != 'reference_axis':
                    continue
                if self._datum_depends_on(axis_node, feature):
                    lost_axes.add(axis_node.name)

        limit = (rollback_index if action == 'rollback'
                 else getattr(self, '_rollback_index', None))
        for i, node in enumerate(self._features):
            if id(node) in inactive_ids or getattr(node, 'suppressed', False):
                continue
            if limit is not None and i > limit:
                continue
            if getattr(node, 'kind', None) != 'pattern_circular':
                continue
            params = node.params or {}
            name = self._unwrap_axis_name(params.get('axis'))
            if not name or name in self._RESERVED_AXIS_NAMES:
                continue
            if 'axis_point' not in params and 'axis_dir' not in params:
                continue
            if name in lost_axes:
                raise ReferenceGeometryError(
                    f"pattern {node.name!r} axis {name!r} is suppressed, "
                    f"rolled back, or missing.",
                    code='stale_axis')

    def _datum_depends_on(self, datum_node, parent) -> bool:
        """True when ``datum_node`` is built from ``parent`` or its faces."""
        if parent is None:
            return False
        params = datum_node.params or {}
        parent_name = getattr(parent, 'name', None)
        if not parent_name:
            return False
        for key in ('face', 'edge', 'sketch', 'plane_a', 'plane_b'):
            ident = str(params.get(key) or '')
            if ident == parent_name or ident.startswith(parent_name + '.'):
                return True
        return False

    def _forget_reference_datum(self, node) -> None:
        name = getattr(node, 'name', None)
        kind = getattr(node, 'kind', None)
        if not name:
            return
        if kind == 'reference_axis':
            (getattr(self, '_datum_axes', {}) or {}).pop(name, None)
        elif kind == 'reference_point':
            (getattr(self, '_datum_points', {}) or {}).pop(name, None)
        elif kind == 'coordinate_system':
            (getattr(self, '_datum_csys', {}) or {}).pop(name, None)

    def _datum_node_is_active(self, name: str, kind: str) -> bool:
        """True when the datum node is not suppressed or rolled back."""
        for node in getattr(self, 'active_features', ()) or ():
            if node.name == name and node.kind == kind and not node.suppressed:
                return True
        return False

    def _datum_is_usable(self, name: str, kind: str) -> bool:
        """True when the named datum is active and in the live table."""
        if not self._datum_node_is_active(name, kind):
            return False
        if kind == 'reference_axis':
            return name in (getattr(self, '_datum_axes', {}) or {})
        if kind == 'reference_point':
            return name in (getattr(self, '_datum_points', {}) or {})
        if kind == 'coordinate_system':
            return name in (getattr(self, '_datum_csys', {}) or {})
        return True

    def _require_usable_axis(self, axis, *, method: str):
        from kenforma.geometry.reference import ReferenceGeometryError

        name = self._unwrap_axis_name(axis)
        if name is None:
            return
        if name in self._RESERVED_AXIS_NAMES:
            return
        if not self._datum_is_usable(name, 'reference_axis'):
            raise ReferenceGeometryError(
                f"{method} cannot use reference axis {name!r}: it is "
                f"suppressed, rolled back, or missing.",
                code='suppressed_axis')

    def _axis_from_occ_face(self, ident):
        """``(origin, direction, kind)`` from ``BRepAdaptor_Surface``, or None."""
        try:
            from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
            from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
            from OCC.Core.TopAbs import TopAbs_REVERSED
        except ImportError:
            return None
        try:
            occ = self.named_face(ident)._matched_occ_face()
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        if occ is None:
            return None
        try:
            surf = BRepAdaptor_Surface(occ, True)
            kind = surf.GetType()
            if kind == GeomAbs_Cylinder:
                ax = surf.Cylinder().Axis()
            elif kind == GeomAbs_Plane:
                ax = surf.Plane().Axis()
            else:
                return None
            loc, direction = ax.Location(), ax.Direction()
            px, py, pz = float(loc.X()), float(loc.Y()), float(loc.Z())
            vec = (direction.X(), direction.Y(), direction.Z())
            if kind == GeomAbs_Plane:
                if occ.Orientation() == TopAbs_REVERSED:
                    vec = (-vec[0], -vec[1], -vec[2])
                try:
                    from OCC.Core.BRepGProp import brepgprop
                    from OCC.Core.GProp import GProp_GProps
                    gprops = GProp_GProps()
                    brepgprop.SurfaceProperties(occ, gprops)
                    if gprops.Mass() > 0.0:
                        com = gprops.CentreOfMass()
                        cx, cy, cz = float(com.X()), float(com.Y()), float(com.Z())
                        sd = (cx - px) * vec[0] + (cy - py) * vec[1] + (cz - pz) * vec[2]
                        px = cx - sd * vec[0]
                        py = cy - sd * vec[1]
                        pz = cz - sd * vec[2]
                except Exception:
                    pass
            origin = (px * 1e-3, py * 1e-3, pz * 1e-3)
            return origin, vec, 'cylinder' if kind == GeomAbs_Cylinder else 'plane'
        except (RuntimeError, TypeError, ValueError):
            return None

    def _resolve_cylinder_axis(self, ident):
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.reference import (
            ReferenceGeometryError, axis_from_point_and_normal,
        )

        frame = named_face_frame(self, ident)
        occ = self._axis_from_occ_face(ident)
        if occ is not None and occ[2] == 'cylinder':
            origin, direction = occ[0], occ[1]
            # BRepAdaptor cylinder sense is not stable across OCC
            # builds (a lateral of an XY extrude can come back as
            # −Z). Honour the tree-predicted sign so a user axis
            # never opposes FaceFrame, and a circular pattern about
            # that axis keeps the same rotation sense with or
            # without OCC.
            predicted = getattr(frame, 'axis', None) if frame is not None else None
            if predicted is not None:
                if (direction[0] * predicted[0]
                        + direction[1] * predicted[1]
                        + direction[2] * predicted[2]) < 0.0:
                    direction = (
                        -direction[0], -direction[1], -direction[2])
            return origin, direction
        if frame is None or not getattr(frame, 'is_cylinder', False):
            raise ReferenceGeometryError(
                f'{ident!r} is not a cylindrical face.',
                code='not_a_cylinder')
        return axis_from_point_and_normal(frame.point, frame.axis)

    def _resolve_plane_normal(self, ident):
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.reference import ReferenceGeometryError, unit

        occ = self._axis_from_occ_face(ident)
        if occ is not None and occ[2] == 'plane':
            return occ[0], unit(occ[1], code='zero_normal')
        frame = named_face_frame(self, ident)
        if frame is None or not getattr(frame, 'is_plane', False):
            raise ReferenceGeometryError(
                f'{ident!r} is not a planar face.',
                code='not_a_plane')
        return frame.point, unit(frame.normal, code='zero_normal')

    def _refresh_reference_geometry(self) -> None:
        """Re-resolve user datums from their construction; restamp patterns."""
        import warnings
        from kenforma.geometry.reference import ReferenceGeometryError

        live_axes, live_points, live_csys = {}, {}, {}
        # Publish into the live tables as each node resolves so a
        # later point or CSYS in this same walk sees the new axis
        # (no one-rebuild lag).
        self._datum_axes = live_axes
        self._datum_points = live_points
        self._datum_csys = live_csys
        reasons = {}
        for node in getattr(self, '_features', ()) or ():
            kind = getattr(node, 'kind', None)
            name = getattr(node, 'name', None)
            params = getattr(node, 'params', None) or {}
            if not name or kind not in (
                    'reference_axis', 'reference_point', 'coordinate_system'):
                continue
            if not self._datum_node_is_active(name, kind):
                continue
            try:
                if kind == 'reference_axis':
                    origin, direction = self._axis_from_stored_params(params)
                    self._replace_node_params(node, {
                        'origin_si': [float(c) for c in origin],
                        'direction': [float(c) for c in direction],
                    })
                    live_axes[name] = ReferenceAxis(
                        name=name, direction=direction, origin=origin,
                        construction=params.get('construction'))
                elif kind == 'reference_point':
                    point = self._point_from_stored_params(params)
                    self._replace_node_params(node, {
                        'point_si': [float(c) for c in point],
                    })
                    live_points[name] = ReferencePoint(
                        name=name, point=point,
                        construction=params.get('construction'))
                else:
                    origin, x, y, z = self._csys_from_stored_params(params)
                    self._replace_node_params(node, {
                        'origin_si': [float(c) for c in origin],
                        'x_dir': [float(c) for c in x],
                        'y_dir': [float(c) for c in y],
                        'z_dir': [float(c) for c in z],
                    })
                    live_csys[name] = CoordinateSystem(
                        name=name, origin=origin, x_dir=x, y_dir=y, z_dir=z)
            except ReferenceGeometryError as exc:
                reasons[name] = f'{exc.code}: {exc}'
            except (TypeError, ValueError, KeyError) as exc:
                reasons[name] = f'{type(exc).__name__}: {exc}'
        self._datum_drop_reasons = reasons
        for dropped, why in reasons.items():
            warnings.warn(
                f'reference geometry {dropped!r} was dropped ({why})',
                UserWarning,
                stacklevel=2,
            )
        self._restamp_pattern_axes()

    def _axis_from_stored_params(self, params):
        from kenforma.geometry.reference import axis_from_two_points

        construction = params.get('construction')
        if construction == 'loaded':
            from kenforma.geometry.reference import ReferenceGeometryError
            real = params.get('loaded_construction')
            if real and real not in ('loaded', None):
                try:
                    trial = dict(params)
                    trial['construction'] = real
                    return self._axis_from_stored_params(trial)
                except (ReferenceGeometryError, TypeError, ValueError, KeyError):
                    pass
            return (
                tuple(params.get('origin_si') or (0.0, 0.0, 0.0)),
                tuple(params.get('direction') or (0.0, 0.0, 1.0)),
            )
        if construction == 'two_points':
            return axis_from_two_points(params['p1_si'], params['p2_si'])
        if construction == 'cylinder':
            return self._resolve_cylinder_axis(params['face'])
        if construction == 'point_normal':
            from kenforma.geometry.reference import axis_from_point_and_normal
            _origin, normal = self._resolve_plane_normal(params['face'])
            return axis_from_point_and_normal(params['point_si'], normal)
        if construction == 'two_planes':
            o1, n1 = self._plane_origin_normal(
                params.get('plane_a'), method='Part.reference_axis')
            o2, n2 = self._plane_origin_normal(
                params.get('plane_b'), method='Part.reference_axis')
            from kenforma.geometry.reference import axis_from_two_planes
            return axis_from_two_planes(o1, n1, o2, n2)
        if construction == 'edge':
            direction, origin, _named = self._axis_placement(
                self.named_edge(params['edge']))
            return (origin or (0.0, 0.0, 0.0)), direction
        return (
            tuple(params.get('origin_si') or (0.0, 0.0, 0.0)),
            tuple(params.get('direction') or (0.0, 0.0, 1.0)),
        )

    def _point_from_stored_params(self, params):
        from kenforma.geometry.reference import ReferenceGeometryError

        construction = params.get('construction')
        if construction == 'loaded':
            real = params.get('loaded_construction')
            if real and real not in ('loaded', None):
                try:
                    trial = dict(params)
                    trial['construction'] = real
                    return self._point_from_stored_params(trial)
                except (ReferenceGeometryError, TypeError, ValueError, KeyError):
                    pass
            return tuple(params.get('point_si') or (0.0, 0.0, 0.0))
        if construction == 'face_centroid':
            from kenforma.geometry.face_frame import named_face_frame
            ident = params.get('face')
            frame = named_face_frame(self, ident)
            if frame is None:
                raise ReferenceGeometryError(
                    f'{ident!r} has no predicted centroid.',
                    code='parent_missing')
            return frame.point
        if construction == 'arc_centre':
            from kenforma.geometry.datum_plane import lift_point
            from kenforma.geometry.sketch_frame import sketch_plane_frame
            sketch_name = params.get('sketch')
            arc_name = params.get('arc')
            sketch, plane_obj = None, None
            for feature in getattr(self, '_features', ()) or ():
                if getattr(feature, 'kind', None) != 'sketch':
                    continue
                if feature.name != sketch_name:
                    continue
                sketch = (feature.params or {}).get('sketch')
                plane_obj = (feature.params or {}).get('plane_obj')
                break
            if sketch is None:
                raise ReferenceGeometryError(
                    f'arc {arc_name!r} sketch {sketch_name!r} is missing.',
                    code='parent_missing')
            arc = None
            for collection in ('_arcs', '_circles'):
                arc = (getattr(sketch, collection, None) or {}).get(arc_name)
                if arc is not None:
                    break
            center = getattr(arc, 'center', None)
            if center is None:
                raise ReferenceGeometryError(
                    f'arc {arc_name!r} has no centre.',
                    code='parent_missing')
            frame = sketch_plane_frame(plane_obj)
            if frame is None:
                raise ReferenceGeometryError(
                    'arc sits on a plane that has no frame.',
                    code='no_plane')
            return lift_point((center.x, center.y), frame)
        if construction == 'intersection':
            return self._intersect_reference(
                params.get('item_a'), params.get('item_b'))
        if construction == 'projection':
            from kenforma.geometry.reference import (
                project_point_to_axis, project_point_to_plane,
            )
            source = params.get('source')
            if isinstance(source, str):
                src = self._resolve_ref_point(
                    source, method='Part.reference_point', arg='projection')
            else:
                raw = params.get('source_si') or source
                src = tuple(float(c) for c in raw)
            onto = params.get('onto')
            try:
                origin, normal = self._plane_origin_normal(
                    onto, method='Part.reference_point')
                return project_point_to_plane(src, origin, normal)
            except (TypeError, ReferenceGeometryError, KeyError):
                origin, direction = self._resolve_ref_axis(
                    onto, method='Part.reference_point')
                return project_point_to_axis(src, origin, direction)
        if construction == 'edge_offset':
            from kenforma.geometry.reference import offset_along_axis
            direction, origin, _named = self._axis_placement(
                self.named_edge(params['edge']))
            return offset_along_axis(
                origin or (0.0, 0.0, 0.0), direction,
                float(params.get('distance_si') or 0.0))
        return tuple(params.get('point_si') or (0.0, 0.0, 0.0))

    def _csys_from_stored_params(self, params):
        from kenforma.geometry.reference import orthonormal_frame

        origin_ref = params.get('origin_ref')
        if isinstance(origin_ref, str):
            origin = self._resolve_ref_point(
                origin_ref, method='Part.coordinate_system', arg='origin')
        elif isinstance(origin_ref, (list, tuple)) and len(origin_ref) == 3:
            origin = tuple(float(c) for c in origin_ref)
        else:
            origin = tuple(float(c) for c in (
                params.get('origin_si') or (0.0, 0.0, 0.0)))

        def _dir(key, stored):
            ref = params.get(key)
            if not ref:
                return tuple(stored) if stored else None
            if isinstance(ref, (list, tuple)) and len(ref) == 3:
                return tuple(float(c) for c in ref)
            found = (getattr(self, '_datum_axes', {}) or {}).get(ref)
            if found is not None:
                return tuple(float(c) for c in found.direction)
            if ref in self._RESERVED_AXIS_NAMES:
                return {
                    'X': (1.0, 0.0, 0.0),
                    'Y': (0.0, 1.0, 0.0),
                    'Z': (0.0, 0.0, 1.0),
                }[ref]
            try:
                _origin, direction = self._resolve_ref_axis(
                    ref, method='Part.coordinate_system')
                return direction
            except (TypeError, ValueError, KeyError):
                return tuple(stored) if stored else None

        x = _dir('x_axis_ref', params.get('x_dir'))
        y = _dir('y_axis_ref', params.get('y_dir'))
        z = _dir('z_axis_ref', params.get('z_dir'))
        if x is None and y is None and z is None:
            return (
                origin,
                tuple(params.get('x_dir') or (1.0, 0.0, 0.0)),
                tuple(params.get('y_dir') or (0.0, 1.0, 0.0)),
                tuple(params.get('z_dir') or (0.0, 0.0, 1.0)),
            )
        return orthonormal_frame(origin, x_dir=x, y_dir=y, z_dir=z)

    def _restamp_pattern_axes(self) -> None:
        from kenforma.geometry.reference import ReferenceGeometryError

        updates = []
        for node in getattr(self, 'active_features', None) or ():
            if getattr(node, 'kind', None) != 'pattern_circular':
                continue
            if getattr(node, 'suppressed', False):
                continue
            params = dict(node.params or {})
            name = self._unwrap_axis_name(params.get('axis'))
            if not name or name in self._RESERVED_AXIS_NAMES:
                continue
            if 'axis_point' not in params and 'axis_dir' not in params:
                continue
            axis = (getattr(self, '_datum_axes', {}) or {}).get(name)
            if axis is None or not self._datum_is_usable(name, 'reference_axis'):
                raise ReferenceGeometryError(
                    f"pattern {node.name!r} axis {name!r} is suppressed, "
                    f"rolled back, or missing.",
                    code='stale_axis')
            new_point = [float(c) for c in axis.origin]
            new_dir = [float(c) for c in axis.direction]
            if (params.get('axis_point') != new_point
                    or params.get('axis_dir') != new_dir):
                params['axis_point'] = new_point
                params['axis_dir'] = new_dir
                updates.append((node, params))
        for node, params in updates:
            node.params = params

    def _user_pattern_axis(self, axis):
        """``(origin, direction)`` for a user ``ReferenceAxis``, else None.

        Principal X/Y/Z stay on the shipped ``axis`` string so a file
        that patterned about ``part.axis.Z`` does not grow new keys.
        """
        name = self._unwrap_axis_name(axis)
        if name is not None:
            found = (getattr(self, '_datum_axes', {}) or {}).get(name)
            if found is not None:
                axis = found
        if not isinstance(axis, ReferenceAxis):
            return None
        if axis.name in self._RESERVED_AXIS_NAMES:
            origin = tuple(float(c) for c in getattr(
                axis, 'origin', (0.0, 0.0, 0.0)))
            if origin == (0.0, 0.0, 0.0):
                return None
        self._require_usable_axis(axis, method='Part.pattern_circular')
        origin = tuple(float(c) for c in getattr(
            axis, 'origin', (0.0, 0.0, 0.0)))
        direction = tuple(float(c) for c in axis.direction)
        return origin, direction

    def _face_identifier(self, face) -> str:
        if hasattr(face, 'identifier'):
            return self.named_face(face.identifier).identifier
        return self.named_face(str(face)).identifier

    def _plane_origin_normal(self, plane, *, method: str):
        """``(origin, unit normal)`` from a ReferencePlane or planar face."""
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.reference import ReferenceGeometryError, unit
        from kenforma.geometry.sketch_frame import (
            placed_sketch_frame, sketch_plane_frame,
        )

        if isinstance(plane, str) and plane in (
                'XY_plane', 'XZ_plane', 'YZ_plane'):
            plane = getattr(self, plane)
        elif isinstance(plane, str) and plane in getattr(
                self, '_datum_planes', {}):
            plane = self._datum_planes[plane]
        if (isinstance(plane, str) or hasattr(plane, 'identifier')) and not (
                isinstance(plane, ReferencePlane)):
            ident = self._face_identifier(plane)
            frame = named_face_frame(self, ident)
            if frame is None or not getattr(frame, 'is_plane', False):
                raise ReferenceGeometryError(
                    f'{ident!r} is not a planar face.',
                    code='not_a_plane')
            return frame.point, unit(frame.normal, code='zero_normal')
        placed = placed_sketch_frame(plane) or sketch_plane_frame(plane)
        if placed is None:
            raise TypeError(
                f"{method} needs a ReferencePlane or a planar face, "
                f"got {type(plane).__name__}.")
        return placed.origin, unit(placed.normal, code='zero_normal')

    def _resolve_ref_point(self, value, *, method: str, arg: str):
        """SI triple from a Quantity triple, a ReferencePoint, or a name."""
        from kenforma.geometry.reference import ReferenceGeometryError

        if isinstance(value, ReferencePoint):
            found = (getattr(self, '_datum_points', {}) or {}).get(value.name)
            if found is not None:
                value = found
            if not self._datum_is_usable(value.name, 'reference_point'):
                raise ReferenceGeometryError(
                    f"{method}({arg}=...) cannot use reference point "
                    f"{value.name!r}: it is suppressed, rolled back, "
                    f"or missing.",
                    code='suppressed_point')
            return tuple(float(c) for c in value.point)
        if isinstance(value, str):
            found = (getattr(self, '_datum_points', {}) or {}).get(value)
            if found is None or not self._datum_is_usable(
                    value, 'reference_point'):
                raise ReferenceGeometryError(
                    f"{method}({arg}=...) has no reference point {value!r}.",
                    code='unknown_point')
            return tuple(float(c) for c in found.point)
        return self._point3(value, method=method, arg=arg)

    def _resolve_ref_axis(self, value, *, method: str):
        """``(origin, direction)`` from a ReferenceAxis, name, or edge."""
        if isinstance(value, str):
            name = self._unwrap_axis_name(value)
            found = (getattr(self, '_datum_axes', {}) or {}).get(name or value)
            if found is not None:
                value = found
            else:
                value = self.named_edge(value)
        if isinstance(value, ReferenceAxis):
            found = (getattr(self, '_datum_axes', {}) or {}).get(value.name)
            if found is not None:
                value = found
            self._require_usable_axis(value, method=method)
            return (
                tuple(float(c) for c in getattr(
                    value, 'origin', (0.0, 0.0, 0.0))),
                tuple(float(c) for c in value.direction),
            )
        direction, point, _named = self._axis_placement(value)
        return (point or (0.0, 0.0, 0.0)), direction

    def _register_reference_feature(self, name: str, kind: str, params: dict):
        from kenforma.geometry.reference import ReferenceGeometryError

        self._claim_geometry_name(name, ReferenceGeometryError)
        node = FeatureNode(name=name, kind=kind, params=params)
        return self._register_feature(node)

    # reference_axis, reference_point, and coordinate_system are
    # registered as @register_feature plugins in kenforma/features/.

    def _intersect_reference(self, a, b):
        from kenforma.geometry.reference import (
            ReferenceGeometryError,
            intersect_axis_plane,
            intersect_two_axes,
        )

        def as_plane(item):
            try:
                return self._plane_origin_normal(
                    item, method='Part.reference_point')
            except (TypeError, ReferenceGeometryError, KeyError):
                return None

        def as_axis(item):
            try:
                return self._resolve_ref_axis(
                    item, method='Part.reference_point')
            except (TypeError, KeyError, ValueError):
                return None

        pa, pb = as_plane(a), as_plane(b)
        if pa is not None and pb is not None:
            raise ReferenceGeometryError(
                'the intersection of two planes is a line, not a point. '
                'Pass an axis and a plane, or two axes.',
                code='ambiguous_point')
        aa, ab = as_axis(a), as_axis(b)
        if pa is not None and ab is not None:
            return intersect_axis_plane(ab[0], ab[1], pa[0], pa[1])
        if pb is not None and aa is not None:
            return intersect_axis_plane(aa[0], aa[1], pb[0], pb[1])
        if aa is not None and ab is not None:
            return intersect_two_axes(aa[0], aa[1], ab[0], ab[1])
        raise TypeError(
            "Part.reference_point(intersection=...) needs two axes "
            "or planes.")

    def load_reference_geometry(self, payload) -> None:
        """Restore :meth:`to_dict` ``reference_geometry``. Missing is a no-op.

        Old files and old pickles have no such key. They keep the
        empty tables ``_init_reference_geometry`` already built. A
        full ``to_dict`` dump is also accepted; ``min_reader`` newer
        than this reader is refused.
        """
        if not payload:
            return
        import warnings
        from kenforma.geometry.reference import (
            ReferenceGeometryError, as_vec3, frame_is_orthonormal, unit,
        )

        require_min_reader(payload)
        if 'reference_geometry' in payload or (
                'min_reader' in payload and 'axes' not in payload):
            payload = payload.get('reference_geometry') or {}
            if not payload:
                return

        for rec in payload.get('axes') or ():
            name = rec.get('name')
            if not name:
                raise ReferenceGeometryError(
                    'reference axis is missing a name.',
                    code='malformed')
            if name in self._feature_index:
                raise ReferenceGeometryError(
                    f'{name!r} is already used by a feature.',
                    code='duplicate_name')
            axis = ReferenceAxis(
                name=name,
                direction=unit(as_vec3(
                    rec.get('direction') or (0.0, 0.0, 1.0),
                    what='axis direction')),
                origin=as_vec3(
                    rec.get('origin') or (0.0, 0.0, 0.0),
                    what='axis origin'),
                construction=rec.get('construction'),
            )
            stored = dict(rec.get('params') or {})
            stored.update({
                'construction': 'loaded',
                'origin_si': list(axis.origin),
                'direction': list(axis.direction),
                'loaded_construction': axis.construction,
            })
            self._register_reference_feature(name, 'reference_axis', stored)
            self._datum_axes[name] = axis
        for rec in payload.get('points') or ():
            name = rec.get('name')
            if not name:
                raise ReferenceGeometryError(
                    'reference point is missing a name.',
                    code='malformed')
            if name in self._feature_index:
                raise ReferenceGeometryError(
                    f'{name!r} is already used by a feature.',
                    code='duplicate_name')
            point = ReferencePoint(
                name=name,
                point=as_vec3(rec.get('point') or (0.0, 0.0, 0.0),
                              what='reference point'),
                construction=rec.get('construction'),
            )
            stored = dict(rec.get('params') or {})
            stored.update({
                'construction': 'loaded',
                'point_si': list(point.point),
                'loaded_construction': point.construction,
            })
            self._register_reference_feature(name, 'reference_point', stored)
            self._datum_points[name] = point
        for rec in payload.get('coordinate_systems') or ():
            name = rec.get('name')
            if not name:
                raise ReferenceGeometryError(
                    'coordinate system is missing a name.',
                    code='malformed')
            if name in self._feature_index:
                raise ReferenceGeometryError(
                    f'{name!r} is already used by a feature.',
                    code='duplicate_name')
            x = tuple(rec.get('x_dir') or (1.0, 0.0, 0.0))
            y = tuple(rec.get('y_dir') or (0.0, 1.0, 0.0))
            z = tuple(rec.get('z_dir') or (0.0, 0.0, 1.0))
            if not frame_is_orthonormal(x, y, z):
                warnings.warn(
                    f'coordinate system {name!r} is not orthonormal; skipped.',
                    UserWarning,
                    stacklevel=2,
                )
                continue
            csys = CoordinateSystem(
                name=name,
                origin=tuple(rec.get('origin') or (0.0, 0.0, 0.0)),
                x_dir=x, y_dir=y, z_dir=z,
            )
            stored = dict(rec.get('params') or {})
            stored.update({
                'origin_si': list(csys.origin),
                'x_dir': list(csys.x_dir),
                'y_dir': list(csys.y_dir),
                'z_dir': list(csys.z_dir),
            })
            self._register_reference_feature(name, 'coordinate_system', stored)
            self._datum_csys[name] = csys

    def _reference_geometry_dict(self) -> dict:
        """Save-format payload. Empty tables stay empty lists."""
        skip = {'origin_si', 'direction', 'point_si', 'x_dir', 'y_dir',
                'z_dir', 'construction'}

        def construction_params(name):
            node = self.get_feature(name)
            if node is None:
                return {}
            return {
                key: value for key, value in dict(node.params or {}).items()
                if key not in skip
            }

        return {
            'axes': [
                {
                    'name': axis.name,
                    'origin': list(axis.origin),
                    'direction': list(axis.direction),
                    'construction': axis.construction,
                    'params': construction_params(axis.name),
                }
                for axis in (getattr(self, '_datum_axes', {}) or {}).values()
            ],
            'points': [
                {
                    'name': point.name,
                    'point': list(point.point),
                    'construction': point.construction,
                    'params': construction_params(point.name),
                }
                for point in (getattr(self, '_datum_points', {}) or {}).values()
            ],
            'coordinate_systems': [
                {
                    'name': csys.name,
                    'origin': list(csys.origin),
                    'x_dir': list(csys.x_dir),
                    'y_dir': list(csys.y_dir),
                    'z_dir': list(csys.z_dir),
                    'params': construction_params(csys.name),
                }
                for csys in (getattr(self, '_datum_csys', {}) or {}).values()
            ],
        }

    # ── Utility methods ────────────────────────────────────────────────────────

    def _resolve_sketch(
        self,
        sketch_or_func: Union[Sketch, Callable],
    ) -> Optional[Sketch]:
        """Resolve a sketch argument — may be a Sketch or a callable.

        A wrapper that already registered its sketch is reused so
        Extruded Boss/Base can write ``part.extrude(<func>, ...)``
        after the sketch is already on the tree. Reuse is the
        exact ``func._last_sketch`` object in ``self._features``,
        not a function or sketch name (#3235). A miss calls the
        wrapper; a second call of the wrapper still raises on a
        duplicate name.
        """
        if isinstance(sketch_or_func, Sketch):
            return sketch_or_func
        if callable(sketch_or_func):
            existing = self._existing_sketch_for_wrapper(sketch_or_func)
            if existing is not None:
                return existing
            result = sketch_or_func()
            if isinstance(result, Sketch):
                return result
        return None

    def _existing_sketch_for_wrapper(self, func):
        """The Sketch this wrapper already registered, or None.

        Reuse only when ``func._last_sketch`` is the exact
        ``params['sketch']`` of one live node in ``self._features``.
        A miss, or two matches, returns None so the wrapper is
        called (#3235). Names are not consulted.
        """
        last = getattr(func, '_last_sketch', None)
        if last is None:
            return None
        matches = []
        for feature in self._features:
            if getattr(feature, 'kind', None) != 'sketch':
                continue
            params = getattr(feature, 'params', None) or {}
            if params.get('sketch') is last:
                matches.append(last)
        if len(matches) == 1:
            return matches[0]
        return None

    @staticmethod
    def _as_ref_list(value):
        """``None`` → ``[]``; one ref → ``[ref]``; a list stays a list."""
        if value is None:
            return []
        if isinstance(value, (list, tuple)):
            return list(value)
        return [value]

    @staticmethod
    def _flatten_loft_guides(value):
        """One guide name, or a nested list of names, as a flat list."""
        if value is None:
            return []
        if isinstance(value, (list, tuple)):
            names = []
            for item in value:
                names.extend(Part._flatten_loft_guides(item))
            return names
        return [value]

    _LOFT_CONNECTOR_TOL_M = 1e-6

    def _normalize_loft_connectors(self, connectors, resolved):
        """SI ``[[x, y], ...]`` per connector, one point per section."""
        n = len(resolved)
        if not isinstance(connectors, (list, tuple)):
            raise ValueError(
                f"loft connector needs one point per profile "
                f"(1 given, {n} profiles)."
            )
        stored = []
        for conn in connectors:
            if not isinstance(conn, (list, tuple)):
                raise ValueError(
                    f"loft connector needs one point per profile "
                    f"(1 given, {n} profiles)."
                )
            if len(conn) != n:
                raise ValueError(
                    f"loft connector needs one point per profile "
                    f"({len(conn)} given, {n} profiles)."
                )
            row = []
            for i, pt in enumerate(conn):
                xy = self._loft_connector_xy_si(pt)
                sketch = resolved[i][2]
                if not self._loft_point_on_profile(sketch, xy):
                    raise ValueError(
                        f"loft connector point is not on profile {i + 1}."
                    )
                row.append([float(xy[0]), float(xy[1])])
            stored.append(row)
        return stored

    @staticmethod
    def _loft_connector_xy_si(pt):
        """Sketch point or ``(x, y)`` to SI metres."""
        if (not isinstance(pt, (list, tuple))
                and hasattr(pt, 'x') and hasattr(pt, 'y')):
            return (float(pt.x), float(pt.y))
        if isinstance(pt, (list, tuple)) and len(pt) == 2:
            return (
                Part._loft_coord_si(pt[0]),
                Part._loft_coord_si(pt[1]),
            )
        raise TypeError(
            "Part.loft(...) connectors= needs a sketch point or "
            f"(x, y), got {type(pt).__name__}."
        )

    @staticmethod
    def _loft_coord_si(val):
        if isinstance(val, pint.Quantity):
            return float(val.to('meter').magnitude)
        return float(val)

    def _loft_point_on_profile(self, sketch, xy) -> bool:
        """True when ``xy`` (SI) lies on the section wire within 1e-6 m."""
        if sketch is None:
            return False
        tol = self._LOFT_CONNECTOR_TOL_M
        x, y = float(xy[0]), float(xy[1])
        for circle in (getattr(sketch, '_circles', None) or {}).values():
            cx = float(circle._center._x_si)
            cy = float(circle._center._y_si)
            radius = float(circle._radius_si)
            if abs(math.hypot(x - cx, y - cy) - radius) <= tol:
                return True
        for poly in (getattr(sketch, '_polylines', None) or {}).values():
            pts = [(float(px), float(py)) for px, py in (poly.points_si or ())]
            if self._xy_on_closed_polyline((x, y), pts, tol):
                return True
        for ln in (getattr(sketch, '_lines', None) or {}).values():
            if self._xy_seg_dist(
                    (x, y),
                    (float(ln.start.x), float(ln.start.y)),
                    (float(ln.end.x), float(ln.end.y))) <= tol:
                return True
        for arc in (getattr(sketch, '_arcs', None) or {}).values():
            if self._xy_on_arc((x, y), arc, tol):
                return True
        return False

    @staticmethod
    def _xy_seg_dist(pt, a, b) -> float:
        ax, ay = a
        bx, by = b
        px, py = pt
        vx, vy = bx - ax, by - ay
        span = vx * vx + vy * vy
        if span <= 0.0:
            return math.hypot(px - ax, py - ay)
        t = ((px - ax) * vx + (py - ay) * vy) / span
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        return math.hypot(px - (ax + t * vx), py - (ay + t * vy))

    @classmethod
    def _xy_on_closed_polyline(cls, pt, pts, tol) -> bool:
        if len(pts) < 2:
            return False
        ring = list(pts)
        if (abs(ring[0][0] - ring[-1][0]) > tol
                or abs(ring[0][1] - ring[-1][1]) > tol):
            ring.append(ring[0])
        for a, b in zip(ring, ring[1:]):
            if cls._xy_seg_dist(pt, a, b) <= tol:
                return True
        return False

    @staticmethod
    def _xy_on_arc(pt, arc, tol) -> bool:
        cx = float(arc._center._x_si)
        cy = float(arc._center._y_si)
        radius = abs(float(arc._radius_si))
        if abs(math.hypot(pt[0] - cx, pt[1] - cy) - radius) > tol:
            return False
        start = arc.start_point
        end = arc.end_point
        if (math.hypot(pt[0] - float(start.x), pt[1] - float(start.y)) <= tol
                or math.hypot(pt[0] - float(end.x), pt[1] - float(end.y)) <= tol):
            return True
        for i in range(17):
            sample = arc.point_at(i / 16.0)
            if math.hypot(pt[0] - float(sample.x),
                          pt[1] - float(sample.y)) <= tol:
                return True
        return False

    @staticmethod
    def _xy_in_polygon(pt, pts) -> bool:
        x, y = pt
        inside = False
        n = len(pts)
        if n < 3:
            return False
        j = n - 1
        for i in range(n):
            xi, yi = float(pts[i][0]), float(pts[i][1])
            xj, yj = float(pts[j][0]), float(pts[j][1])
            if ((yi > y) != (yj > y)
                    and x < (xj - xi) * (y - yi) / (yj - yi + 0.0) + xi):
                inside = not inside
            j = i
        return inside

    def _profile_contains_xy(self, sketch, xy) -> bool:
        if self._loft_point_on_profile(sketch, xy):
            return True
        if sketch is None:
            return False
        tol = self._LOFT_CONNECTOR_TOL_M
        x, y = float(xy[0]), float(xy[1])
        for circle in (getattr(sketch, '_circles', None) or {}).values():
            cx = float(circle._center._x_si)
            cy = float(circle._center._y_si)
            radius = float(circle._radius_si)
            if math.hypot(x - cx, y - cy) <= radius + tol:
                return True
        for poly in (getattr(sketch, '_polylines', None) or {}).values():
            pts = [(float(px), float(py)) for px, py in (poly.points_si or ())]
            if len(pts) >= 3 and self._xy_in_polygon((x, y), pts):
                return True
        return False

    def _normalize_loft_centerline(self, centerline, resolved):
        """Sketch name of one open curve that crosses every profile."""
        sk = self._require_path(
            self._resolve_sketch_ref(
                centerline, _method='Part.loft', _arg_name='centerline'),
            _method='Part.loft',
            _arg_name='centerline',
        )
        name = sk.name
        for i, (_kind, _section, sketch) in enumerate(resolved):
            if sketch is None:
                continue
            if not self._centerline_passes_profile(sk, sketch):
                raise ValueError(
                    f"loft centerline {name} does not pass through "
                    f"profile {i + 1}."
                )
        return name

    def _centerline_passes_profile(self, centerline_sk, section_sk) -> bool:
        plane = self._plane_for_sketch(section_sk)
        hits = self._centerline_plane_hits_m(centerline_sk, plane)
        if not hits:
            return False
        for hit in hits:
            uv = self._world_m_to_sketch_xy(plane, hit)
            if self._profile_contains_xy(section_sk, uv):
                return True
        return False

    def _centerline_plane_hits_m(self, sketch, plane_obj):
        """World-metre intersections of the centerline with ``plane_obj``."""
        path = self._loft_centerline_points_m(sketch)
        if len(path) < 2:
            return []
        origin, normal = self._plane_origin_normal_m(plane_obj)
        hits = []
        for a, b in zip(path, path[1:]):
            hit = self._segment_plane_hit_m(a, b, origin, normal)
            if hit is not None:
                hits.append(hit)
        return hits

    def _loft_centerline_points_m(self, sketch):
        """World-metre polyline of a centerline, sampling an arc."""
        from kenforma.sketch._spline_loop import construction_entity_ids

        plane = self._plane_for_sketch(sketch)
        skip = construction_entity_ids(sketch)
        polylines = [
            poly for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sketch, '_lines', None) or {}).values()
            if id(ln) not in skip
        ]
        arcs = [
            arc for arc in (getattr(sketch, '_arcs', None) or {}).values()
            if id(arc) not in skip
        ]
        if len(polylines) == 1 and not lines and not arcs:
            return [
                self._loft_xy_to_m(plane, float(x), float(y))
                for x, y in (polylines[0].points_si or ())
            ]
        if len(lines) == 1 and not polylines and not arcs:
            ln = lines[0]
            return [
                self._loft_xy_to_m(plane, float(ln.start.x), float(ln.start.y)),
                self._loft_xy_to_m(plane, float(ln.end.x), float(ln.end.y)),
            ]
        if len(arcs) == 1 and not polylines and not lines:
            arc = arcs[0]
            pts = []
            for i in range(33):
                sample = arc.point_at(i / 32.0)
                pts.append(self._loft_xy_to_m(
                    plane, float(sample.x), float(sample.y)))
            return pts
        return self._loft_path_points_m(sketch)

    @staticmethod
    def _plane_origin_normal_m(plane_obj):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            return frame.origin, frame.normal
        offset = float(getattr(plane_obj, 'offset', 0.0)) if plane_obj else 0.0
        plane = (
            getattr(plane_obj, 'plane', SketchPlane.XY)
            if plane_obj else SketchPlane.XY
        )
        if plane == SketchPlane.XZ:
            return (0.0, offset, 0.0), (0.0, 1.0, 0.0)
        if plane == SketchPlane.YZ:
            return (offset, 0.0, 0.0), (1.0, 0.0, 0.0)
        return (0.0, 0.0, offset), (0.0, 0.0, 1.0)

    @staticmethod
    def _world_m_to_sketch_xy(plane_obj, point):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            dx = point[0] - o[0]
            dy = point[1] - o[1]
            dz = point[2] - o[2]
            return (
                dx * ax[0] + dy * ax[1] + dz * ax[2],
                dx * ay[0] + dy * ay[1] + dz * ay[2],
            )
        plane = (
            getattr(plane_obj, 'plane', SketchPlane.XY)
            if plane_obj else SketchPlane.XY
        )
        if plane == SketchPlane.XZ:
            return (point[0], point[2])
        if plane == SketchPlane.YZ:
            return (point[1], point[2])
        return (point[0], point[1])

    @staticmethod
    def _segment_plane_hit_m(a, b, origin, normal):
        vx, vy, vz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        denom = vx * normal[0] + vy * normal[1] + vz * normal[2]
        if abs(denom) <= 1e-15:
            # Segment parallel to the plane: keep an endpoint that sits
            # on it so a centerline that starts in the profile still
            # counts as passing through.
            da = ((a[0] - origin[0]) * normal[0]
                  + (a[1] - origin[1]) * normal[1]
                  + (a[2] - origin[2]) * normal[2])
            if abs(da) <= 1e-9:
                return a
            return None
        t = (((origin[0] - a[0]) * normal[0]
              + (origin[1] - a[1]) * normal[1]
              + (origin[2] - a[2]) * normal[2]) / denom)
        if t < -1e-9 or t > 1.0 + 1e-9:
            return None
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        return (a[0] + t * vx, a[1] + t * vy, a[2] + t * vz)

    @staticmethod
    def _loft_too_many_guides_message(name, n):
        return (
            f"'{name}': Part.loft(...) takes at most two guide "
            f"curves; '{name}' was given {n}."
        )

    _LOFT_GUIDE_TOUCH_MM = 1e-4
    _LOFT_ON_STATION_GAP_MM = 1e-4

    def _check_multi_loft_guides(self, feature_name, resolved, guide_pairs):
        seen = set()
        for name, sketch in guide_pairs:
            if name in seen:
                raise ValueError(
                    f"'{feature_name}': guide '{name}' is listed "
                    f"more than once."
                )
            seen.add(name)
            if self._loft_guide_is_closed(sketch):
                raise ValueError(
                    f"'{feature_name}': guide '{name}' is a "
                    f"closed curve."
                )
            if self._loft_guide_is_unsupported_chain(sketch):
                raise ValueError(
                    f"'{feature_name}': guide '{name}' is a "
                    f"line+arc chain; a two-guide loft does not "
                    f"support mixed chains (issue #3332)."
                )
        section_sketches = [
            sketch for kind, _section, sketch in resolved
            if kind != 'wrapped' and sketch is not None
        ]
        if len(section_sketches) != 2:
            raise ValueError(
                f"'{feature_name}': a loft with "
                f"{len(guide_pairs)} guides needs two sections, "
                f"got {len(section_sketches)}."
            )
        spline_sides = [
            self._loft_two_spline_sides_m(sketch)
            for sketch in section_sketches
        ]
        if all(sides is not None for sides in spline_sides):
            self._check_two_spline_loft_guides(
                feature_name, section_sketches, spline_sides, guide_pairs)
            return
        if any(sides is not None for sides in spline_sides):
            for sketch, sides in zip(section_sketches, spline_sides):
                if sides is not None:
                    raise ValueError(
                        f"'{feature_name}': a loft with 2 guides needs "
                        f"polygon sections; section '{sketch.name}' is a "
                        f"spline (issue #3332)."
                    )
        for sketch in section_sketches:
            kind = self._loft_authoring_section_kind(sketch)
            if kind != 'polygon':
                raise ValueError(
                    f"'{feature_name}': a loft with 2 guides needs "
                    f"polygon sections; section '{sketch.name}' is a "
                    f"{kind} (issue #3332)."
                )
            if not self._loft_section_points_m(sketch):
                raise ValueError(
                    f"'{feature_name}': a loft with 2 guides needs "
                    f"single-polyline sections; '{sketch.name}' is "
                    f"not one (issue #3332)."
                )
        counts = [
            len(self._loft_section_points_m(sk)) for sk in section_sketches
        ]
        if counts[0] != counts[1] or counts[0] < 3:
            raise ValueError(
                f"'{feature_name}': loft guides need matching vertex "
                f"counts on '{section_sketches[0].name}' and "
                f"'{section_sketches[1].name}'."
            )
        first_pts = self._loft_section_points_m(section_sketches[0])
        last_pts = self._loft_section_points_m(section_sketches[1])
        for name, guide in guide_pairs:
            for section in section_sketches:
                if self._loft_guide_meets_section(guide, section):
                    continue
                raise ValueError(
                    f"'{feature_name}': guide '{name}' does not "
                    f"meet section '{section.name}'."
                )
            guide_pts = self._loft_path_points_m(guide)
            if guide_pts and first_pts and last_pts:
                if self._loft_guide_is_reversed(
                        guide_pts, first_pts, last_pts):
                    raise ValueError(
                        f"'{feature_name}': guide '{name}' runs from "
                        f"'{section_sketches[1].name}' toward "
                        f"'{section_sketches[0].name}'; draw it from "
                        f"the first section to the last."
                    )

    def _check_two_spline_loft_guides(
            self, feature_name, section_sketches, spline_sides, guide_pairs):
        counts = [tuple(sorted(len(s) for s in sides)) for sides in spline_sides]
        if counts[0] != counts[1] or min(counts[0]) < 2:
            raise ValueError(
                f"'{feature_name}': loft guides need matching vertex "
                f"counts on '{section_sketches[0].name}' and "
                f"'{section_sketches[1].name}'.")
        first_pts = self._loft_spline_junctions_m(spline_sides[0])
        last_pts = self._loft_spline_junctions_m(spline_sides[1])
        for name, guide in guide_pairs:
            for section, sides in zip(section_sketches, spline_sides):
                if not self._loft_guide_meets_spline_le_te(guide, sides):
                    raise ValueError(self._loft_spline_le_te_message(
                        feature_name, section.name))
            guide_pts = self._loft_path_points_m(guide)
            if not (guide_pts and first_pts and last_pts):
                continue
            if self._loft_guide_is_reversed(guide_pts, first_pts, last_pts):
                raise ValueError(
                    f"'{feature_name}': guide '{name}' runs from "
                    f"'{section_sketches[1].name}' toward "
                    f"'{section_sketches[0].name}'; draw it from "
                    f"the first section to the last.")

    @staticmethod
    def _loft_spline_le_te_message(name, section):
        return (
            f"'{name}': a two-guide spline loft needs the rails at "
            f"the LE and TE vertices of '{section}' (issue #3332).")

    @staticmethod
    def _loft_spline_junctions_m(sides):
        return [sides[0][0], sides[0][-1]] if sides else []

    def _loft_guide_meets_spline_le_te(self, guide, sides) -> bool:
        guide_pts = self._loft_path_points_m(guide)
        if not guide_pts or not sides:
            return True
        limit_m = self._LOFT_GUIDE_TOUCH_MM * 1e-3
        junctions, interiors, seen = [], [], set()
        for side in sides:
            last = len(side) - 1
            for index, point in enumerate(side):
                if index in (0, last):
                    key = tuple(round(c, 10) for c in point)
                    if key not in seen:
                        seen.add(key)
                        junctions.append(point)
                else:
                    interiors.append(point)
        if not junctions:
            return False
        gap = self._point_to_polyline_m
        best_j = min(gap(pt, guide_pts) for pt in junctions)
        if best_j > limit_m:
            return False
        return not (interiors and min(gap(pt, guide_pts)
                                      for pt in interiors) + 1e-12 < best_j)

    def _loft_two_spline_sides_m(self, sketch):
        from kenforma.sketch._spline_loop import two_open_spline_nodes_si
        sides = two_open_spline_nodes_si(sketch)
        if sides is None:
            return None
        plane = self._plane_for_sketch(sketch)
        return tuple(
            [self._loft_xy_to_m(plane, float(x), float(y)) for x, y in side]
            for side in sides)

    def _plane_for_sketch(self, sketch):
        if sketch is None:
            return None
        wanted = getattr(sketch, 'name', None)
        for feature in self._features:
            if getattr(feature, 'kind', '') != 'sketch':
                continue
            params = getattr(feature, 'params', None) or {}
            sk = params.get('sketch')
            if sk is sketch or (
                    sk is not None and getattr(sk, 'name', None) == wanted):
                return params.get('plane_obj')
        return None

    @staticmethod
    def _loft_guide_is_closed(sketch) -> bool:
        """True when the path returns to its start (a loop, not a rail)."""
        from kenforma.sketch._spline_loop import (
            construction_entity_ids, lines_form_closed_cycle,
        )

        skip = construction_entity_ids(sketch)
        polylines = [
            poly for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        if len(polylines) == 1:
            pts = list(polylines[0].points_si or ())
            if len(pts) >= 3:
                dx = float(pts[0][0]) - float(pts[-1][0])
                dy = float(pts[0][1]) - float(pts[-1][1])
                if dx * dx + dy * dy <= 1e-18:
                    return True
        return bool(lines_form_closed_cycle(sketch))

    def _loft_guide_meets_section(self, guide, section) -> bool:
        """True when a section vertex lies on the guide within 1e-4 mm."""
        guide_pts = self._loft_path_points_m(guide)
        section_pts = self._loft_section_points_m(section)
        if not guide_pts or not section_pts:
            return True
        limit_m = self._LOFT_GUIDE_TOUCH_MM * 1e-3
        for point in section_pts:
            if self._point_to_polyline_m(point, guide_pts) <= limit_m:
                return True
        return False

    @staticmethod
    def _loft_authoring_section_kind(sketch) -> str:
        if getattr(sketch, '_circles', None):
            return 'circle'
        if getattr(sketch, '_ellipses', None):
            return 'ellipse'
        if getattr(sketch, '_curves', None):
            return 'spline'
        return 'polygon'

    @staticmethod
    def _loft_guide_is_reversed(guide_pts, first_pts, last_pts) -> bool:
        start, end = guide_pts[0], guide_pts[-1]
        d0f = Part._point_to_polyline_m(start, first_pts)
        d0l = Part._point_to_polyline_m(start, last_pts)
        d1f = Part._point_to_polyline_m(end, first_pts)
        d1l = Part._point_to_polyline_m(end, last_pts)
        return (d0l + d1f) + 1e-9 < (d0f + d1l)

    @staticmethod
    def _loft_guide_is_unsupported_chain(sketch) -> bool:
        """True for a mixed line+arc (or multi-arc) guide sketch."""
        from kenforma.sketch._spline_loop import construction_entity_ids

        skip = construction_entity_ids(sketch)
        n_poly = sum(
            1 for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        )
        n_lines = sum(
            1 for ln in (getattr(sketch, '_lines', None) or {}).values()
            if id(ln) not in skip
        )
        n_arcs = sum(
            1 for arc in (getattr(sketch, '_arcs', None) or {}).values()
            if id(arc) not in skip
        )
        kinds = (n_poly > 0) + (n_lines > 0) + (n_arcs > 0)
        return kinds > 1 or n_arcs > 1

    @staticmethod
    def _loft_is_knee(a, b, c) -> bool:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - b[0], c[1] - b[1], c[2] - b[2]
        ul = (ux * ux + uy * uy + uz * uz) ** 0.5
        vl = (vx * vx + vy * vy + vz * vz) ** 0.5
        if ul < 1e-15 or vl < 1e-15:
            return False
        cx = (uy / ul) * (vz / vl) - (uz / ul) * (vy / vl)
        cy = (uz / ul) * (vx / vl) - (ux / ul) * (vz / vl)
        cz = (ux / ul) * (vy / vl) - (uy / ul) * (vx / vl)
        return (cx * cx + cy * cy + cz * cz) ** 0.5 > 1e-3

    @classmethod
    def _loft_guide_knee_off_station(cls, pts, *, unit_mm=False,
                                    n_int=None) -> bool:
        """True when a knee's arc-length is more than 1e-4 mm from a station.

        Authoring (``n_int is None``) uses k/10. The evaluator passes
        the loft's intermediate-station count so knee and postcheck
        share the station set the solid actually used. ``pts`` are
        metres unless ``unit_mm`` is set (evaluator wires).
        """
        if len(pts) < 3:
            return False
        segs = []
        total = 0.0
        for a, b in zip(pts, pts[1:]):
            d = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
                 + (b[2] - a[2]) ** 2) ** 0.5
            segs.append(d)
            total += d
        if total < 1e-15:
            return False
        scale = 1.0 if unit_mm else 1000.0
        steps = 10 if n_int is None else int(n_int) + 1
        acc = 0.0
        for i, d in enumerate(segs[:-1], start=1):
            acc += d
            if not cls._loft_is_knee(pts[i - 1], pts[i], pts[i + 1]):
                continue
            nearest = round((acc / total) * steps) / float(steps)
            gap_mm = abs(acc - nearest * total) * scale
            if gap_mm > cls._LOFT_ON_STATION_GAP_MM:
                return True
        return False

    def _loft_path_points_m(self, sketch):
        """World-metre polyline of an open guide sketch."""
        from kenforma.sketch._spline_loop import construction_entity_ids

        plane = self._plane_for_sketch(sketch)
        skip = construction_entity_ids(sketch)
        polylines = [
            poly for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        lines = [
            ln for ln in (getattr(sketch, '_lines', None) or {}).values()
            if id(ln) not in skip
        ]
        arcs = [
            arc for arc in (getattr(sketch, '_arcs', None) or {}).values()
            if id(arc) not in skip
        ]
        if len(polylines) == 1 and not lines and not arcs:
            return [
                self._loft_xy_to_m(plane, float(x), float(y))
                for x, y in (polylines[0].points_si or ())
            ]
        if len(lines) == 1 and not polylines and not arcs:
            ln = lines[0]
            return [
                self._loft_xy_to_m(plane, float(ln.start.x), float(ln.start.y)),
                self._loft_xy_to_m(plane, float(ln.end.x), float(ln.end.y)),
            ]
        if len(arcs) == 1 and not polylines and not lines:
            arc = arcs[0]
            start, end = arc.start_point, arc.end_point
            return [
                self._loft_xy_to_m(plane, float(start.x), float(start.y)),
                self._loft_xy_to_m(plane, float(end.x), float(end.y)),
            ]
        return []

    def _loft_section_points_m(self, sketch):
        """World-metre vertices of a polygon or spline loft section."""
        from kenforma.sketch._spline_loop import construction_entity_ids

        plane = self._plane_for_sketch(sketch)
        skip = construction_entity_ids(sketch)
        polylines = [
            poly for poly in (getattr(sketch, '_polylines', None) or {}).values()
            if id(poly) not in skip
        ]
        if len(polylines) == 1:
            return [
                self._loft_xy_to_m(plane, float(x), float(y))
                for x, y in (polylines[0].points_si or ())
            ]
        return []

    @staticmethod
    def _loft_xy_to_m(plane_obj, x, y):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._base import SketchPlane

        frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
        if frame is not None:
            o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
            return (
                o[0] + x * ax[0] + y * ay[0],
                o[1] + x * ax[1] + y * ay[1],
                o[2] + x * ax[2] + y * ay[2],
            )
        offset = float(getattr(plane_obj, 'offset', 0.0)) if plane_obj else 0.0
        plane = getattr(plane_obj, 'plane', SketchPlane.XY) if plane_obj else SketchPlane.XY
        if plane == SketchPlane.XZ:
            return (x, offset, y)
        if plane == SketchPlane.YZ:
            return (offset, x, y)
        return (x, y, offset)

    @staticmethod
    def _point_to_polyline_m(point, poly):
        """Distance in metres from ``point`` to a polyline of world points."""
        if not poly:
            return float('inf')
        best = float('inf')
        px, py, pz = point
        for vertex in poly:
            dx = px - vertex[0]
            dy = py - vertex[1]
            dz = pz - vertex[2]
            best = min(best, (dx * dx + dy * dy + dz * dz) ** 0.5)
        for a, b in zip(poly, poly[1:]):
            vx, vy, vz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            span = vx * vx + vy * vy + vz * vz
            if span <= 0.0:
                continue
            t = ((px - a[0]) * vx + (py - a[1]) * vy + (pz - a[2]) * vz) / span
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            dx = px - (a[0] + t * vx)
            dy = py - (a[1] + t * vy)
            dz = pz - (a[2] + t * vz)
            best = min(best, (dx * dx + dy * dy + dz * dz) ** 0.5)
        return best

    def _resolve_sketch_ref(
        self,
        ref,
        *,
        _method: str,
        _arg_name: str,
    ) -> Optional[Sketch]:
        """Sketch, sketch function, or the name of a sketch on this part."""
        if isinstance(ref, str):
            if not ref:
                raise ValueError(
                    f"{_method}({_arg_name}=...) needs a non-empty "
                    f"sketch name."
                )
            from kenforma.part.feature_names import lookup_sketch
            node = lookup_sketch(self, ref)
            if node is not None and node.kind == 'sketch':
                sk = (node.params or {}).get('sketch')
                if sk is not None:
                    return sk
            for feature in self._features:
                if feature.kind != 'sketch':
                    continue
                sk = (feature.params or {}).get('sketch')
                if sk is not None and (
                        feature.name == ref
                        or getattr(sk, 'name', None) == ref):
                    return sk
            raise ValueError(
                f"{_method}({_arg_name}=...) got {ref!r}, which is "
                f"not a sketch in this part."
            )
        return self._resolve_sketch(ref)

    #: Open path a loft guide or sweep spine may be. A circle or
    #: ellipse is a section, not a path — those stay on
    #: :meth:`_require_profile`.
    _PATH_COLLECTIONS = ('_lines', '_polylines', '_arcs')

    #: Closed profiles that are not paths. Used to refuse a guide
    #: that is really a loft section.
    _PROFILE_ONLY_COLLECTIONS = ('_circles', '_ellipses', '_texts')

    #: Sketch collections that can form a profile boundary. Points and
    #: construction geometry are deliberately absent: they position and
    #: constrain a profile, they are not one.
    _BOUNDARY_COLLECTIONS = ('_lines', '_polylines', '_circles',
                             '_ellipses', '_arcs', '_curves',
                             '_style_splines', '_texts')

    #: Of those, the kinds a builder actually consumes.
    #: ``export/step.py::_sketch_to_face`` takes a closed loop of lines
    #: and arcs, a polyline, a circle, an ellipse, sketch text glyph
    #: outlines, or nested and disjoint combinations of those.
    #: ``ui/gl/compiler.py`` reads a polyline (lathed walk / cylinder),
    #: arcs, and a circular revolve section (``sdf_torus``, #1492). A
    #: free curve is still not a profile: a sketch made only of curves
    #: builds no solid.
    _BUILDABLE_COLLECTIONS = (
        '_lines', '_polylines', '_circles', '_ellipses', '_arcs',
        '_style_splines', '_texts',
    )

    #: What is left over, spelled for the error message.
    _UNBUILDABLE_COLLECTIONS = {'_curves': 'curve'}

    def _require_profile(self, sketch, *, _method: str, _arg_name: str):
        """Reject a sketch nothing can be swept from.

        Two refusals, one rule: **a feature must not name faces that its
        solid will not have.**

        *Nothing at all.* A sketch holding only points and constraints has
        no boundary, so the feature built from it produces no geometry —
        but it still registered its named faces, so the registry described
        faces that no solid has. examples/spur_gear.kenforma shipped that
        way: its ``key_profile`` places and constrains four corner points
        and never joins them, and ``KeyCut`` contributed two names and no
        keyway (docs/face-binding-status.md section 4, "Empty sketches").

        *Nothing a builder reads.* A boundary made only of free curves
        is the same failure wearing a profile. Measured on the tree before
        this guard: all four curve constructors, revolved or extruded,
        give **volume 0.0, zero OCC faces and an empty shader with no
        warning**, while the registry still names ``Body.lateral``. The
        API offered four curve constructors that could not make a solid,
        and said nothing. A closed loop of arcs is a profile now, the
        same as a closed loop of lines.
        ``examples/starfighter_fuselage.kenforma`` already carries the
        workaround in a comment: sample the curve into a polyline of
        chords, which is what its ogive nose does.

        Sound rather than complete, deliberately. It refuses only what is
        *provably* unbuildable — a sketch whose boundary is only free
        curves. A closed loop of arcs is a profile, the same as a closed
        loop of lines. It does not check topology, so a single open
        ``sk.line`` or a single open arc still reaches the builders;
        closing that needs loop analysis, not a kind test, and a guard
        that guesses at topology would refuse valid profiles.

        Failing here, where the author can see which sketch is at fault,
        is the whole point — the alternative is a part that builds,
        exports and draws while quietly missing a feature.

        A closed points-form curve, and a mixed line-and-spline loop,
        are profiles: the exporter builds one B-spline edge per
        points-form curve. An open spline plus lines is kept only when
        :func:`kenforma.sketch._spline_loop.walk_closed_spline_loop`
        reports one cycle; a stray line raises. A points curve beside
        another closed loop still raises rather than dropping either
        loop. Any other non-construction boundary entity left beside
        that loop — a slot of lines and arcs, leftover arcs, an extra
        open spline, or a stray line — is the same refusal. Callable
        curve forms stay refused.
        """
        if sketch is None:
            return sketch

        from kenforma.sketch._catmull import (
            callable_boundary_message, extra_spline_geometry_message,
            multi_loop_message, open_points_boundary_message, points_to_si,
            stray_spline_line_message, validate_points_curve,
        )
        from kenforma.sketch._spline_loop import (
            consumed_spline_profile_ids, has_closed_loop_besides_points_curves,
            leftover_boundary_records, leftover_is_other_closed_loop,
            profile_open_spline_line_edges, profile_curves,
            walk_closed_spline_loop,
        )

        points, callables = profile_curves(sketch)
        for curve in points:
            scale = curve._length_to_si(1.0)
            validate_points_curve(
                points_to_si(curve._points, scale),
                curve._closed, curve._name,
            )

        name = getattr(sketch, 'name', '?')
        other_loop = has_closed_loop_besides_points_curves(sketch)
        closed_points = [curve for curve in points if curve._closed]
        # A closed spline beside another closed loop (a polyline, a
        # circle, an ellipse, a closed line cycle, or a second closed
        # spline) is refused. An open points curve beside one of those
        # loops is the same refusal: the loop must not silently drop
        # the spline. One open spline plus lines that are not themselves
        # a cycle is a single mixed loop and is kept.
        if (len(closed_points) > 1) or (points and other_loop):
            curve = closed_points[0] if closed_points else points[0]
            raise ValueError(multi_loop_message(
                _method, _arg_name, name, curve._name,
            ))

        def _refuse_unconsumed(curve, consumed_ids):
            leftover = leftover_boundary_records(sketch, consumed_ids)
            if not leftover:
                return
            if leftover_is_other_closed_loop(leftover):
                raise ValueError(multi_loop_message(
                    _method, _arg_name, name, curve._name,
                ))
            raise ValueError(extra_spline_geometry_message(
                _method, _arg_name, name, curve._name,
            ))

        if closed_points:
            _refuse_unconsumed(
                closed_points[0],
                consumed_spline_profile_ids(
                    sketch, closed_curve=closed_points[0]),
            )
            return sketch
        if points:
            if getattr(sketch, '_lines', None):
                edges = profile_open_spline_line_edges(sketch, points)
                walked = walk_closed_spline_loop(edges)
                if walked is None:
                    raise ValueError(stray_spline_line_message(
                        _method, _arg_name, name, points[0]._name,
                    ))
                _refuse_unconsumed(
                    points[0],
                    consumed_spline_profile_ids(sketch, walked=walked),
                )
                return sketch
            if _method == 'Part.loft':
                from kenforma.sketch._spline_loop import two_open_spline_loop
                found = two_open_spline_loop(sketch)
                if found is not None:
                    _opened, walked = found
                    _refuse_unconsumed(
                        points[0],
                        consumed_spline_profile_ids(sketch, walked=walked),
                    )
                    return sketch
            raise ValueError(open_points_boundary_message(
                _method, _arg_name, name, points[0]._name,
            ))

        texts = getattr(sketch, '_texts', None) or {}
        if any(
            (not getattr(item, 'construction', False))
            and getattr(item, 'profile_loops', None)
            for item in texts.values()
        ):
            return sketch

        if any(getattr(sketch, coll, None) for coll in
               self._BUILDABLE_COLLECTIONS if coll != '_texts'):
            return sketch

        if callables:
            forms = sorted({curve._form for curve in callables})
            form = forms[0] if len(forms) == 1 else ' and '.join(
                f"'{item}'" for item in forms)
            raise ValueError(callable_boundary_message(
                _method, _arg_name, name, form,
            ))

        present = [word for coll, word in self._UNBUILDABLE_COLLECTIONS.items()
                   if getattr(sketch, coll, None)]
        if present:
            raise ValueError(
                f"{_method}({_arg_name}=...) got sketch '{name}', whose "
                f"boundary is only {' and '.join(sorted(present))} "
                f"geometry. Neither the solid modeller nor the shader "
                f"compiler reads a free curve: kenforma.export.step's "
                f"_sketch_to_face takes a closed loop of lines and arcs, "
                f"a polyline, a circle, an ellipse, or nested and "
                f"disjoint combinations of those, and the GLSL compiler "
                f"reads sk._polylines. This feature would produce no "
                f"geometry while still naming faces that no solid has. "
                f"Sample it into a polyline of chords instead — "
                f"examples/starfighter_fuselage.kenforma does exactly "
                f"that for its ogive nose."
            )

        # Every Sketch carries at least its origin point, so the count is
        # never zero and the useful thing to say is what is *missing*.
        n_points = len(getattr(sketch, '_points', None) or {})
        raise ValueError(
            f"{_method}({_arg_name}=...) got sketch "
            f"'{name}', which has no profile to "
            f"sweep: {n_points} point(s) and no line, polyline, circle, "
            f"arc, ellipse or curve joining them. A feature built from it "
            f"would produce no geometry while still naming faces that no "
            f"solid has."
        )

    def refuse_spline_on_wrap(self, sketch):
        """Refuse a ``curve_points`` spline on a wrapped section.

        T5's ``wrap_section`` is not on this tree. When it lands it
        calls this before building on-surface edges. A points-form
        spline raises ``ValueError`` until the spline-wrap follow-up.
        A sketch with no profile spline is returned unchanged.
        """
        from kenforma.sketch._catmull import wrap_spline_message
        from kenforma.sketch._spline_loop import profile_curves

        if sketch is None:
            return sketch
        points, _callables = profile_curves(sketch)
        if not points:
            return sketch
        raise ValueError(wrap_spline_message(
            getattr(sketch, 'name', '?'), points[0]._name,
        ))

    def _require_path(self, sketch, *, _method: str, _arg_name: str):
        """Reject a sketch that is not an open guide / spine.

        A loft guide and a sweep spine are paths: a line, a chain of
        lines, a polyline, an arc, or an open mix of lines and arcs.
        A circle or ellipse is a loft section, not a path. An empty
        sketch would name a guide the solid will not follow.
        """
        if sketch is None:
            raise TypeError(
                f"{_method}({_arg_name}=...) needs a Sketch, a sketch "
                f"function, or a sketch name."
            )
        from kenforma.sketch._spline_loop import construction_entity_ids

        name = getattr(sketch, 'name', '?')
        skip = construction_entity_ids(sketch)
        has_path = any(
            any(id(ent) not in skip
                for ent in (getattr(sketch, coll, None) or {}).values())
            for coll in self._PATH_COLLECTIONS
        )
        real_profile = [
            ent
            for coll in self._PROFILE_ONLY_COLLECTIONS
            for ent in (getattr(sketch, coll, None) or {}).values()
            if id(ent) not in skip
        ]
        if has_path and not real_profile:
            return sketch
        if real_profile:
            offender = real_profile[0]
            ent_name = (
                getattr(offender, 'name', None)
                or getattr(offender, '_name', None)
                or type(offender).__name__
            )
            raise ValueError(
                f"{_method}({_arg_name}=...) got sketch '{name}', "
                f"which contains closed circle or ellipse '{ent_name}'. "
                f"A loft guide or sweep spine is an open curve, not a section."
            )
        n_points = len(getattr(sketch, '_points', None) or {})
        raise ValueError(
            f"{_method}({_arg_name}=...) got sketch '{name}', which "
            f"has no path: {n_points} point(s) and no line, polyline "
            f"or arc. An empty guide or spine is refused."
        )

    def _require_entry_plane(self, plane, *, _method: str, _what: str):
        """Reject a missing ``plane=`` on a helper that cuts into a face.

        These helpers remove material from the named face *inward*, along
        that plane's negative normal. They used to default to
        ``self.XY_plane``, which is the wrong face for the ordinary part —
        one extruded +Z from the XY plane has its material entirely on the
        *positive* side, so the tool travelled away from the body and the
        feature removed nothing at all, silently. That is what left
        examples/tapped_flange.kenforma exporting as a plain disc for
        months. The entry face is now the caller's to name. To enter
        from the opposite side, pass ``direction='+Z'`` or
        ``offset_plane(..., flip=True)``.
        """
        if plane is None:
            raise TypeError(
                f"{_method}(plane=...) is required: name the face {_what}. "
                f"Material is removed from that face inward, along the "
                f"plane's negative normal, so part.XY_plane on a part "
                f"extruded +Z from it aims the tool away from the body and "
                f"removes nothing. For a slab built up from the XY plane, "
                f"the face you want is "
                f"part.offset_plane(part.XY_plane, offset=THICKNESS). "
                f"To enter from the opposite side, pass direction='+Z' "
                f"or offset_plane(..., flip=True)."
            )
        return plane

    def _entry_cut_direction(self, plane, direction=None) -> str:
        """World-axis string the face-cutting helpers pass to cut_extrude.

        Default ``'-Z'`` is ``cut_extrude``'s default: along the plane's
        negative normal. ``offset_plane(..., flip=True)`` or an explicit
        ``direction=`` aims the tool the other way so a face whose
        natural normal points away from the body can still be entered.
        An explicit ``direction=`` wins over ``flip``.
        """
        if direction is not None:
            if not isinstance(direction, str) or not direction.strip():
                raise TypeError(
                    "direction= must be a cut_extrude direction string "
                    "(e.g. '+Z' or '-Z')."
                )
            return direction.strip()
        if getattr(plane, 'flipped', False):
            return '+Z'
        return '-Z'

    def _extract_center(self, center, *, _method: str = '?') -> tuple[float, float]:
        """Extract ``center`` 2-tuple as ambient floats.

        Accepts:
          - ``None`` → (0.0, 0.0) at the part axis (the default)
          - ``(qx, qy)`` — tuple of pint Quantities (length-dimensional)
          - ``[qx, qy]`` — same with list
          - ``(x, y) * inch`` — pint Quantity of shape (2,)
        """
        # Default — at the part axis.
        if center is None:
            return 0.0, 0.0

        # Whole-tuple Quantity (form `(x, y) * inch` produces shape-(2,) Quantity)
        if isinstance(center, pint.Quantity):
            mag = center.magnitude
            unit = center.units
            x_amb = float((float(mag[0]) * unit).to(self._units.length).magnitude)
            y_amb = float((float(mag[1]) * unit).to(self._units.length).magnitude)
            return x_amb, y_amb

        # Tuple/list — each component must be a Quantity
        cx_raw, cy_raw = center[0], center[1]

        def _comp(v, comp_name):
            if not isinstance(v, pint.Quantity):
                raise TypeError(
                    f"{_method}(center=({comp_name},...)) requires a length "
                    f"Quantity (e.g. 1.0 * inch), got {type(v).__name__}."
                )
            return float(v.to(self._units.length).magnitude)

        return _comp(cx_raw, 'cx'), _comp(cy_raw, 'cy')

    # ── Fillets and chamfers (Phase K1) ───────────────────────────────────────

    # ``fillet``, ``chamfer``, and ``fillet_variable`` are registered as
    # ``@register_feature`` plugins in ``kenforma/features/``.

    def _round_edges_of_face(self, face, *, size, name, kind,
                             size_arg, size_key, prefix, method,
                             later_features_ok: bool = False,
                             sets=None, tangent_chain=None,
                             distance2=None, angle=None, flip=False,
                             call_frame=None):
        """Shared body of :meth:`fillet` and :meth:`chamfer`.

        The two differ only in the node kind, the name of their size
        argument and the auto-name prefix, so the validation — which is
        the part with the failure modes — is written once.

        The face (or the face half of each edge identifier) is
        resolved **now**, at authoring time, so a typo is an error
        where the author can see it rather than a surprise at export.
        What is *stored* is still the identifier string: resolving the
        edges eagerly would bake in whatever the current tier could
        see, which is the failure the outline warns about.
        """
        import math

        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry.edge import NamedEdge
        from kenforma.geometry.face import NamedFace
        from kenforma.geometry.rounding_select import (
            identifier_of, is_edge_identifier, parse_edge_identifier,
        )
        from kenforma.part.flex import refuse_face_op_after_flex

        refuse_face_op_after_flex(self, kind)

        def _refuse_line():
            from kenforma.geometry.rounding_select import authoring_call_lineno
            return authoring_call_lineno(call_frame, kind)

        angle_rad = None
        distance2_si = None
        if kind == 'chamfer':
            if distance2 is not None and angle is not None:
                raise TypeError(
                    f"{method} takes distance2= or angle=, not both."
                )
            if angle is not None:
                angle_rad = self._to_si_angle(
                    angle, _arg_name='angle', _method=method)
                if not (0.0 < angle_rad < math.pi / 2.0):
                    raise ValueError(
                        f"{method}(angle=...) must be inside (0°, 90°), "
                        f"got {angle}."
                    )
            if distance2 is not None and size is None:
                raise TypeError(
                    f"{method} requires distance= together with distance2=."
                )
            if angle is not None and size is None:
                raise TypeError(
                    f"{method} requires distance= together with angle=."
                )
            if distance2 is not None:
                distance2_si = self._to_si_length(
                    distance2, _arg_name='distance2', _method=method)
                if not math.isfinite(distance2_si) or distance2_si <= 0.0:
                    raise ValueError(
                        f"{method}(distance2=...) must be positive, "
                        f"got {distance2}."
                    )
            if flip and distance2 is None and angle is None:
                raise TypeError(
                    f"{method}(flip=True) needs distance2= or angle=. "
                    f"Equal distance has no second side to flip."
                )

        if sets is not None:
            if kind == 'fillet' and self._fillet_radius_is_law(size):
                raise TypeError(
                    "Part.fillet cannot combine a two-radius pair "
                    "(radius=(r0, r1)) with sets="
                )
            if face is not None or size is not None:
                raise TypeError(
                    f"{method} takes a whole face or sets=, not both "
                    f"in one call."
                )
            if kind != 'fillet':
                raise TypeError(
                    f"{method} has one mode and no sets=."
                )
            if not isinstance(sets, (list, tuple)) or not sets:
                raise TypeError(
                    f"{method}(sets=...) needs a non-empty list of "
                    f"(radius, edges) pairs."
                )

        set_groups = None
        if sets is not None:
            set_groups = []
            for group in sets:
                if (not isinstance(group, (list, tuple)) or len(group) != 2
                        or isinstance(group, str)):
                    raise TypeError(
                        f"{method}(sets=...) needs (radius, edges) pairs."
                    )
                radius, edges = group
                if kind == 'fillet' and self._fillet_radius_is_law(radius):
                    raise TypeError(
                        "Part.fillet cannot put a two-radius pair inside "
                        "sets=; a two-radius pair applies to one named edge"
                    )
                if isinstance(edges, str) or not isinstance(
                        edges, (list, tuple)) or not edges:
                    raise TypeError(
                        f"{method}(sets=...) needs a non-empty edge list "
                        f"in each set."
                    )
                radius_si = self._to_si_length(
                    radius, _arg_name='radius', _method=method)
                if not math.isfinite(radius_si) or radius_si <= 0.0:
                    raise ValueError(
                        f"{method}(sets=...) radii must be positive, "
                        f"got {radius}."
                    )
                set_groups.append((radius_si, list(edges)))
        else:
            set_groups = None

        if set_groups is None:
            items = (list(face)
                     if isinstance(face, (list, tuple, set))
                     else [face])
            if not items:
                raise TypeError(
                    f"{method} needs a named face, a named edge, or a "
                    f"non-empty list of named edges."
                )
        else:
            items = [item for _radius, group in set_groups for item in group]

        raw_edge_faces = []
        for item in items:
            raw_ident = item if isinstance(item, str) else None
            if raw_ident is None:
                continue
            if is_edge_identifier(raw_ident):
                face_name, _index = parse_edge_identifier(raw_ident)
                if face_name not in raw_edge_faces:
                    raw_edge_faces.append(face_name)
        if len(raw_edge_faces) > 1:
            subject = name or f'{kind.title()} at line {_refuse_line()}'
            raise FeatureBuildError(
                f"{subject} names more than one face: "
                f"{', '.join(raw_edge_faces)}.",
                faces=tuple(raw_edge_faces),
                feature=name,
            )

        edge_ids = []
        face_ids = []
        for item in items:
            if isinstance(item, (list, tuple, set)):
                raise TypeError(
                    f"{method} takes faces or edges, not a nested "
                    f"collection of {len(item)}."
                )
            if isinstance(item, NamedEdge):
                ident = item.identifier
            elif isinstance(item, NamedFace):
                ident = item.identifier
            elif isinstance(item, str):
                ident = item
            else:
                try:
                    ident = identifier_of(item)
                except TypeError:
                    raise TypeError(
                        f"{method} requires a NamedFace, a NamedEdge, "
                        f"or an identifier string, got "
                        f"{type(item).__name__}."
                    ) from None

            if is_edge_identifier(ident):
                face_name, _index = parse_edge_identifier(ident)
                named = self.named_face(face_name)
                # Fillet and chamfer of Imported.* are the S1
                # native-op rounding slice. This helper is only
                # those two kinds; cut_extrude, shell, draft,
                # cut_revolve, and cut_sweep are allowed elsewhere.
                edge_ids.append(f'{named.identifier}.edge_{_index}')
            else:
                named = self.named_face(ident)
                face_ids.append(named.identifier)

        if edge_ids and face_ids:
            raise TypeError(
                f"{method} takes a face *or* named edges, not both in "
                f"one call. Whole-face rounds every edge of one face; "
                f"pass the face alone, or pass only edge identifiers."
            )
        if len(face_ids) > 1:
            raise TypeError(
                f"{method} takes one face, not a collection of "
                f"{len(face_ids)}. Whole-face rounds every edge of a "
                f"single named face; call it once per face, or pass "
                f"named edges to select a subset."
            )

        radius_end_si = None
        if (
            kind == 'fillet'
            and set_groups is None
            and self._fillet_radius_is_law(size)
        ):
            if tangent_chain is not None:
                raise TypeError(
                    "Part.fillet cannot combine a two-radius pair "
                    "(radius=(r0, r1)) with tangent_chain="
                )
            size_si, radius_end_si = self._parse_fillet_two_radius(size)
            if face_ids:
                raise TypeError(
                    "Part.fillet(radius=...) a two-radius fillet is a "
                    "named-edge fillet, not a whole-face fillet"
                )
            unique_preview = []
            seen_preview = set()
            for ident in edge_ids:
                if ident not in seen_preview:
                    seen_preview.add(ident)
                    unique_preview.append(ident)
            if len(unique_preview) != 1:
                raise TypeError(
                    "Part.fillet(radius=...) a two-radius pair applies "
                    "to one named edge"
                )
        elif set_groups is None:
            if size is None:
                raise TypeError(
                    f"{method} requires {size_arg}=, e.g. "
                    f"{size_arg}=2.0 * mm."
                )
            size_si = self._to_si_length(
                size, _arg_name=size_arg, _method=method)
            if not math.isfinite(size_si):
                raise ValueError(
                    f"{method}({size_arg}=...) must be a finite length"
                )
            if size_si <= 0.0:
                raise ValueError(
                    f"{method}({size_arg}=...) must be positive, got {size}."
                )
        else:
            size_si = None
            # Re-slice the resolved edge ids back onto each set. The
            # resolver appended them in set order.
            resolved_sets = []
            offset = 0
            for radius_si, raw in set_groups:
                count = len(raw)
                resolved_sets.append(
                    (radius_si, edge_ids[offset:offset + count]))
                offset += count
            set_groups = resolved_sets

        if edge_ids:
            faces_named = []
            for ident in edge_ids:
                parsed = parse_edge_identifier(ident)
                if parsed is None:
                    continue
                if parsed[0] not in faces_named:
                    faces_named.append(parsed[0])
            if len(faces_named) > 1:
                subject = name or f'{kind.title()} at line {_refuse_line()}'
                raise FeatureBuildError(
                    f"{subject} names more than one face: "
                    f"{', '.join(faces_named)}.",
                    faces=tuple(faces_named),
                    feature=name,
                )

        if face_ids:
            params = {
                'selector':      face_ids[0],
                'selector_kind': 'face',
                'whole_face':    True,
            }
            if size_si is not None:
                params[size_key] = size_si
            elif set_groups is not None and not edge_ids:
                # A face written inside sets= keeps that set and its
                # radius. It is still the whole face; it is not a
                # fillet with the radius dropped.
                stored = []
                for radius_si, raw in set_groups:
                    stored.append({
                        'radius_si': radius_si,
                        'edges': [face_ids[0]] * len(raw) or [face_ids[0]],
                    })
                params['sets'] = stored
                if len(stored) == 1:
                    params['radius_si'] = stored[0]['radius_si']
        else:
            unique = []
            seen = set()
            for ident in edge_ids:
                if ident not in seen:
                    seen.add(ident)
                    unique.append(ident)
            params = {
                'selector':      unique[0],
                'selectors':     unique,
                'selector_kind': 'edge' if len(unique) == 1 else 'edges',
                'whole_face':    False,
            }
            if size_si is not None:
                params[size_key] = size_si
            if set_groups is not None:
                params['sets'] = [
                    {'radius_si': radius_si, 'edges': list(group)}
                    for radius_si, group in set_groups
                ]
        if radius_end_si is not None:
            params['radius_end_si'] = radius_end_si
        if later_features_ok:
            params['later_features_ok'] = True
        if tangent_chain is not None:
            params['tangent_chain'] = bool(tangent_chain)
        if distance2_si is not None:
            params['distance2_si'] = distance2_si
        if angle_rad is not None:
            params['angle_rad'] = angle_rad
        if flip:
            params['flip'] = True

        node = FeatureNode(
            name   = name or self._auto_name(prefix),
            kind   = kind,
            params = params,
        )
        return self._register_feature(node)

    @staticmethod
    def _fillet_radius_is_law(size) -> bool:
        """True when ``radius=`` is a two-radius candidate, not a Quantity."""
        # A list is True here only so the parser can refuse it with
        # the 2-tuple sentence; a two-radius pair must be a tuple.
        if isinstance(size, (tuple, list)):
            return True
        magnitude = getattr(size, 'magnitude', None)
        if magnitude is None or isinstance(magnitude, (str, bytes)):
            return False
        shape = getattr(magnitude, 'shape', None)
        if shape is not None:
            try:
                return len(shape) > 0
            except TypeError:
                return False
        return isinstance(magnitude, (list, tuple))

    def _parse_fillet_two_radius(self, size) -> tuple[float, Optional[float]]:
        """Return ``(start_si, end_si_or_None)`` for a two-radius ``radius=``.

        Equal ends (12 significant digits) collapse: ``end_si`` is None
        and the node stores only ``radius_si``.
        """
        magnitude = getattr(size, 'magnitude', None)
        if (
            magnitude is not None
            and not isinstance(size, (tuple, list))
            and self._fillet_radius_is_law(size)
        ):
            raise TypeError(
                "Part.fillet(radius=...) two-radius is a 2-tuple of "
                "length Quantities, start then end, e.g. "
                "radius=(1*mm, 3*mm); got an array Quantity."
            )
        if not isinstance(size, tuple) or len(size) != 2:
            raise TypeError(
                "Part.fillet(radius=...) two-radius is a 2-tuple of "
                "length Quantities, start then end"
            )
        ends = []
        for val in size:
            if isinstance(val, (tuple, list)):
                raise TypeError(
                    "Part.fillet(radius=...) each end of the two-radius "
                    "pair requires a length Quantity"
                )
            if not hasattr(val, 'to'):
                raise TypeError(
                    "Part.fillet(radius=...) each end of the two-radius "
                    "pair requires a length Quantity"
                )
            try:
                si = float(val.to(meter).magnitude)
            except (pint.errors.DimensionalityError, ValueError, TypeError):
                raise TypeError(
                    "Part.fillet(radius=...) each end of the two-radius "
                    "pair requires a length Quantity"
                ) from None
            if not math.isfinite(si):
                raise ValueError(
                    "Part.fillet(radius=...) must be a finite length"
                )
            if si <= 0.0:
                raise ValueError(
                    f"Part.fillet(radius=...) must be positive, got {val}."
                )
            ends.append(si)
        start_si, end_si = ends
        if format(start_si, '.12g') == format(end_si, '.12g'):
            return start_si, None
        return start_si, end_si

    def _to_si_length(self, val, *, _arg_name: str = '?',
                       _method: str = '?') -> Optional[float]:
        """Convert ambient or explicit length to SI meters.

        Every dimensional value in a .kenforma file is an explicit
        pint Quantity. A bare float / int raises TypeError. The
        ``_arg_name`` and ``_method`` kwargs name the calling site
        for clear error messages.
        """
        if val is None:
            return None
        if not hasattr(val, 'to'):
            raise TypeError(
                f"{_method}({_arg_name}=...) requires a length Quantity "
                f"(e.g. 1.0 * inch), got {type(val).__name__}."
            )
        return float(val.to(meter).magnitude)

    def _to_si_angle(self, val, *, _arg_name: str = '?',
                      _method: str = '?') -> Optional[float]:
        """Convert an angle Quantity to SI radians.

        A bare float / int raises TypeError, as does a Quantity with
        non-angle dimensionality.
        """
        if val is None:
            return None
        from kenforma.units import radian
        if not hasattr(val, 'to'):
            raise TypeError(
                f"{_method}({_arg_name}=...) requires an angle Quantity "
                f"(e.g. 360 * degree), got {type(val).__name__}."
            )
        try:
            return float(val.to(radian).magnitude)
        except pint.errors.DimensionalityError:
            raise TypeError(
                f"{_method}({_arg_name}=...) requires an angle Quantity "
                f"(e.g. 360 * degree), got a Quantity with non-angle "
                f"dimensionality."
            )

    # ── Standards methods (thread, thread_hole, thread_bolt, oring_groove,
    #   oring_groove_radial, sae_port, flange), fastening (snap_hook, lip_groove),
    #   import_step, and import_iges are provided by the mixins imported above. See
    #   kenforma/part/_threads.py, _oring.py, _sae_port.py, _flange.py,
    #   _fastening.py, _import_step.py, _import_iges.py.

    # ── Feature tree inspection ────────────────────────────────────────────────

    def feature_tree_summary(self) -> str:
        """Human-readable feature tree listing."""
        names = self.configurations
        active = self.active_configuration
        listed = ', '.join(names)
        lines = [
            f"Part: '{self._name}'",
            f"  Material: {self._material.name}",
            f"  Units: {self._units}",
            f"  Configurations: {listed} (active {active})",
            f"  Features ({self.n_features}):",
        ]
        for i, node in enumerate(self._features):
            status_icon = {
                FeatureStatus.PENDING:  '○',
                FeatureStatus.COMPUTED: '●',
                FeatureStatus.DIRTY:    '◐',
                FeatureStatus.ERROR:    '✗',
            }.get(node.status, '?')
            lines.append(f"    {i+1:3d}. {status_icon} [{node.kind:15s}] {node.name}")
        return '\n'.join(lines)

    def to_semantic_graph(
        self,
        *,
        with_occ: bool = False,
        track_history: bool = False,
    ) -> dict:
        """Return a versioned semantic feature/sketch/face graph for AI agents.

        Delegates lazily to
        :func:`kenforma.geometry.semantic_graph.to_semantic_graph` so
        ``kenforma.part`` never imports OpenCASCADE at module load time.
        """
        from kenforma.geometry.semantic_graph import to_semantic_graph
        return to_semantic_graph(
            self, with_occ=with_occ, track_history=track_history
        )

    def to_dict(self) -> dict:
        """Serialize part metadata to dict.

        ``reference_geometry`` is omitted when every table is empty so
        a part without user datums serializes the same as before this
        API. ``min_reader`` is a reader-gate on this dump, not a
        Part JSON reload: it is the max of the feature readers
        used. ``8`` when ``fillet_variable`` is present, ``7``
        when a sketch holds ``infinite_line`` or
        ``close_to_model``, ``5`` is a refusal marker for older
        readers when ``derived_sketch`` is present (this reader
        does not rebuild a Part from that JSON), ``4`` when a
        sketch carries a picture, ``3`` when a sketch carries
        replace-entity aliases, ``2`` when ``sketch_3d``,
        ``snap_hook``, ``lip_groove``, ``mounting_boss``, or
        ``vent`` is present, ``1`` when
        the dump carries user datums or a circular pattern on a
        user axis, omitted otherwise. This reader refuses a dump
        whose ``min_reader`` exceeds
        :data:`PART_READER_VERSION`. Already-released readers do not
        see the key on files without those features. A dump that
        carries ``sketch_3d`` writes ``min_reader`` 2 so those
        readers refuse. A dump that carries replacements writes
        ``min_reader`` 3 so those readers refuse. A dump that
        carries a sketch picture writes ``min_reader`` 4 so those
        readers refuse. A dump that carries ``derived_sketch``
        writes ``min_reader`` 5. A dump that carries an
        external reference writes ``min_reader`` 6. A dump that
        carries ``infinite_line`` or ``close_to_model`` writes
        ``min_reader`` 7 so those readers refuse. A dump that
        carries ``fillet_variable`` writes ``min_reader`` 8 so
        those readers refuse.

        ``property_format`` / ``properties`` are omitted when the
        custom-property table is empty so a part that never called
        ``set_prop`` serializes the same as before A14. A reader that
        sees ``property_format`` greater than
        :data:`PROPERTY_FORMAT` refuses. Missing is format 0.
        """
        dumped = {
            'name':     self._name,
            'material': self._material.name,
            'n_features': self.n_features,
            'features': [f.to_dict() for f in self._features],
            'configurations': list(self.configurations),
            'active_configuration': self.active_configuration,
            'configuration_table': self.configuration_table(),
        }
        self._attach_properties_dump(dumped)
        geo = self._reference_geometry_dict()
        if geo['axes'] or geo['points'] or geo['coordinate_systems']:
            dumped['reference_geometry'] = geo
        from kenforma.assembly.external import dump_part_external_references
        refs = dump_part_external_references(self)
        if refs:
            dumped['external_references'] = refs
        needed = dump_min_reader(self)
        if needed is not None:
            dumped['min_reader'] = needed
        freeze = self.freeze_table()
        if freeze:
            dumped['freeze'] = freeze
        display = self.display_state_table()
        if display:
            dumped['display_states'] = display
        library = self.library_feature_table()
        if library:
            dumped['library_features'] = library
        return dumped

    # ------------------------------------------------------------------
    # Class-A surfacing & B-Rep surface helpers (lazy OCC delegation)
    # ------------------------------------------------------------------
    @staticmethod
    def surface_loft(sections, guides=None, continuity='G2', ruled=False):
        """Build an open/closed surface loft (delegates to ``kenforma.geometry.class_a``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.class_a import build_surface_loft
        return build_surface_loft(sections, guides=guides, continuity=continuity, ruled=ruled)

    @staticmethod
    def surface_fill(boundary_edges, adjacent_faces=None, continuity='G1', interior_points=None):
        """Build an N-sided fill patch (delegates to ``kenforma.geometry.class_a``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.class_a import build_surface_fill
        return build_surface_fill(
            boundary_edges, adjacent_faces=adjacent_faces,
            continuity=continuity, interior_points=interior_points,
        )

    @staticmethod
    def project_curve(curve_or_wire, target_shape, direction=None):
        """Project a curve/wire onto a target B-Rep surface (delegates to ``kenforma.geometry.surface_ops``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.surface_ops import project_curve_onto_surface
        return project_curve_onto_surface(curve_or_wire, target_shape, direction=direction)

    @staticmethod
    def split_face(shape_or_face, split_curves, direction=None, on_surface_tol=1e-2):
        """Split a B-Rep face/shell by curves (delegates to ``kenforma.geometry.surface_ops``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.surface_ops import split_face_by_curves
        return split_face_by_curves(
            shape_or_face, split_curves, direction=direction, on_surface_tol=on_surface_tol,
        )

    @staticmethod
    def mirror_surface(shape, plane_origin=(0, 0, 0), plane_normal=(0, 1, 0), stitch=True, tol_deg=1.0):
        """Mirror a surface symmetrically and measure continuity (delegates to ``kenforma.geometry.surface_ops``).

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.surface_ops import mirror_surface_symmetric
        return mirror_surface_symmetric(
            shape, plane_origin=plane_origin, plane_normal=plane_normal,
            stitch=stitch, tol_deg=tol_deg,
        )

    @staticmethod
    def curvature_diagnostics(face, nu=20, nv=20, light_dir=(0, 0, 1), stripe_freq=8.0):
        """Evaluate Gaussian/mean/principal curvatures and zebra stripes on a TopoDS_Face.

        Geometry helper on raw OCC shapes in model millimetres, not a
        feature-tree feature: nothing is recorded, saved or undoable.
        """
        from kenforma.geometry.surface_diagnostics import surface_curvature_diagnostics
        return surface_curvature_diagnostics(
            face, nu=nu, nv=nv, light_dir=light_dir, stripe_freq=stripe_freq,
        )

    def __repr__(self) -> str:
        return (f"Part('{self._name}', "
                f"material='{self._material.name}', "
                f"features={self.n_features})")


def _attach_feature_plugins() -> None:
    """Attach registered feature plugin methods onto ``Part`` and ``_PUBLIC_PART_METHODS``."""
    global _PUBLIC_PART_METHODS
    from kenforma.features.registry import discover_features

    extra_methods: set[str] = set()
    for spec in discover_features().values():
        if spec.part_method:
            extra_methods.add(spec.part_method)
            if spec.part_builder is not None and not hasattr(Part, spec.part_method):
                setattr(Part, spec.part_method, spec.part_builder)
    if extra_methods:
        _PUBLIC_PART_METHODS = _PUBLIC_PART_METHODS | frozenset(extra_methods)


_attach_feature_plugins()

from kenforma.part.configurations import (  # noqa: E402
    ConfigurationSpec,
    DesignTable,
    LightweightComponentRef,
    ResolvedAssemblyConfig,
    resolve_assembly_configuration,
)
