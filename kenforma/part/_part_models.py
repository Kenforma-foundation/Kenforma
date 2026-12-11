"""Core data models (Material, ReferencePlane, FeatureStatus, FeatureNode) extracted from kenforma.part."""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from kenforma.part._part_history_containers import (
    _FEATURE_NODE_COW_SKIP,
    _HistoryAwareChildren,
    _HistoryAwareParams,
    _feature_node_owner,
)
from kenforma.sketch import SketchPlane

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

