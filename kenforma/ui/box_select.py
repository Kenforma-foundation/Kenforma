"""
kenforma.ui.box_select
======================
What a left-drag rubber-band selects, and how a 3-D target is tested
against it.

No Qt import, and no OpenGL: this is the policy half of box-select, so
the rules can be asserted on the cloud tier. The widget half — drawing
the band, which button starts it, what the window does with the hit
list — lives in ``kenforma.ui.gl.viewport`` and
``kenforma.ui.mainwindow``. Applying the hit list is
:func:`kenforma.ui.selection.apply_box`: one selection message and
one chrome undo step on mouse-up, not one per object.

The picking model this serves
-----------------------------
A click still selects a **named face** (``FaceSelection``) and tints
its parent instance. Box-select does not invent a second model; it
picks the thing that model already has a store for, given what is on
screen:

* an **assembly** (an instance table) — instances, by projected AABB,
  unless the filter bar says otherwise. **Auto** (the default) is
  #533: faces of the one already-selected instance, instances
  otherwise. **Instances** always grabs components. **Faces** grabs
  named-face extents of every instance in the box — no need to
  pre-select one.
* a **part run** (one body, no instance table) — named faces, by
  projected extent. That is the same payload a click would have
  produced, for every face whose screen box meets the rectangle.
  The origin is still recorded (a click's frame); the box is what
  the rubber-band tests. The filter bar does not change a part run.

Hidden and occluded
-------------------
Projected AABBs include everything in the frustum, including what
the 3-D view is not showing. Hidden instances and inactive faces
are dropped from the target list the way they already were:

* an **instance** that is not drawn — no part, ``visible`` is
  False, or ``transparency`` ≤ 0 (``set_transparency(0)`` is a
  hidden shell). Sketch-eye ``FeatureNode.visible`` is an overlay
  and does not hide a solid.
* a **face** that is not ACTIVE — suppressed and consumed faces
  leave ``named_faces()``, the same set a click names.

What is *on screen* is then a pick-buffer when the viewport can
read one, otherwise the AABB form:

* **Pick-buffer** (``hits(..., visible=PickVisible(...))``) —
  keep a target only when that instance or face wrote at least
  one pixel inside the rubber-band. A peek that is still covered
  at every pixel drops; a part visible through a hole stays.
* **AABB fallback** (``visible is None``) — a target **fully
  behind** another of the same kind: the front target's screen
  AABB contains this one, and the two AABBs do not overlap in
  camera-space depth. A peek, or a depth overlap, stays. Cloud
  tests and a part run (no instance pick pass) use this.

Window vs crossing
------------------
NX / SolidWorks: drag **left-to-right** is a window (the object must
sit entirely inside); drag **right-to-left** is crossing (the object
need only intersect). Faces and instances both have extent, so the
two directions differ for both. A face whose extent cannot be
formed is still a point at the frame origin. A lasso uses the same
split: window requires the whole projected rectangle in the stroke
(a concave notch through the interior is not containment); a
zero-width or zero-height target is a line or a point, and the
whole span must sit in the fill, not only its endpoints. Crossing
includes a true edge intersection, not only a contained vertex or
box corner. Shared boundaries are closed — a touch counts as
crossing, the way :func:`aabb_intersects_rect` counts a shared
edge, and a touch does not itself break window containment.

Coordinates
-----------
The rectangle is widget pixels, Qt convention (origin top-left, y
down). World points are SI metres. Projection mirrors the fragment
shader's ray — the same basis ``kenforma.gpu.culling`` and
``kenforma.gpu.face_pick.camera_ray`` use — so a target that is on
screen for the raymarcher is on screen here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence, Tuple

from kenforma.ui.selection import FaceKey


# ── The rubber-band ───────────────────────────────────────────────────────────

def is_crossing(x0: float, x1: float) -> bool:
    """True when the drag ran right-to-left — NX / SolidWorks crossing."""
    return float(x1) < float(x0)


def normalize_rect(x0: float, y0: float, x1: float, y1: float
                   ) -> Tuple[float, float, float, float]:
    """``(xmin, ymin, xmax, ymax)`` of a drag, regardless of direction."""
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def point_in_rect(x: float, y: float,
                  rect: Tuple[float, float, float, float]) -> bool:
    xmin, ymin, xmax, ymax = rect
    return xmin <= x <= xmax and ymin <= y <= ymax


def aabb_inside_rect(box: Tuple[float, float, float, float],
                     rect: Tuple[float, float, float, float]) -> bool:
    """True when ``box`` sits entirely inside ``rect`` (window test)."""
    bx0, by0, bx1, by1 = box
    rx0, ry0, rx1, ry1 = rect
    return rx0 <= bx0 and by0 >= ry0 and bx1 <= rx1 and by1 <= ry1


def aabb_intersects_rect(box: Tuple[float, float, float, float],
                         rect: Tuple[float, float, float, float]) -> bool:
    """True when ``box`` and ``rect`` overlap (crossing test)."""
    bx0, by0, bx1, by1 = box
    rx0, ry0, rx1, ry1 = rect
    return bx0 <= rx1 and bx1 >= rx0 and by0 <= ry1 and by1 >= ry0


def aabb_matches(box: Tuple[float, float, float, float],
                 rect: Tuple[float, float, float, float],
                 *, crossing: bool) -> bool:
    """Window or crossing, in one place so the two callers cannot drift."""
    if crossing:
        return aabb_intersects_rect(box, rect)
    return aabb_inside_rect(box, rect)


#: Chrome modes for the box-select filter bar. ``auto`` is #533.
FILTER_AUTO = 'auto'
FILTER_INSTANCES = 'instances'
FILTER_FACES = 'faces'
FILTER_EDGES = 'edges'
FILTERS = (FILTER_AUTO, FILTER_INSTANCES, FILTER_FACES, FILTER_EDGES)


def normalize_filter(value) -> str:
    """One of :data:`FILTERS`, or ``auto`` when the value is unknown."""
    if value in FILTERS:
        return value
    if isinstance(value, str):
        key = value.strip().lower()
        if key in FILTERS:
            return key
    return FILTER_AUTO


def selects_faces(instance_count, selected_instance_count,
                  box_filter=None) -> bool:
    """Whether the rubber-band names faces rather than instances.

    A part run (no instance table) always grabs faces. An assembly
    follows the filter bar:

    * ``auto`` (the default, #533) — faces when exactly one instance
      is already selected, instances otherwise.
    * ``faces`` — faces of every instance, without first selecting
      one.
    * ``instances`` — components, even if one is already selected.

    The count is how many the window holds, not the one the 3-D view
    tints.
    """
    try:
        n_inst = int(instance_count)
        n_sel = int(selected_instance_count)
    except (TypeError, ValueError):
        return False
    if n_inst <= 0:
        return True
    mode = normalize_filter(box_filter)
    if mode == FILTER_EDGES:
        return False
    if mode == FILTER_FACES:
        return True
    if mode == FILTER_INSTANCES:
        return False
    return n_sel == 1


def selects_edges(box_filter=None) -> bool:
    """Whether the gesture names edges rather than faces or bodies."""
    return normalize_filter(box_filter) == FILTER_EDGES


# ── Projection (shader UV, widget pixels) ─────────────────────────────────────

def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def _unit3_or_none(vec):
    try:
        values = [float(v) for v in vec]
    except (TypeError, ValueError):
        return None
    if len(values) != 3:
        return None
    length = math.sqrt(values[0] ** 2 + values[1] ** 2 + values[2] ** 2)
    if length <= 1e-12:
        return None
    return [v / length for v in values]


def _basis(cam_pos, cam_target, up=None):
    """(forward, right, up) — the shader's, including its handedness.

    Duplicated from ``kenforma.gpu.culling._basis`` rather than imported
    so this module stays free of the GPU package. The numbers must
    agree; ``tests/test_ui_box_select.py`` pins the round-trip against
    ``camera_ray``.

    ``up`` None is world +Z. A sketch passes the camera's derived
    up so the screen box sits where the picture does. A reference
    parallel to the look falls through ``+Y`` then ``+X``, the same
    order as the shader.
    """
    eye = [float(v) for v in cam_pos]
    tgt = [float(v) for v in cam_target]
    fwd = [tgt[i] - eye[i] for i in range(3)]
    n = math.sqrt(fwd[0] * fwd[0] + fwd[1] * fwd[1] + fwd[2] * fwd[2])
    if n <= 1e-12:
        fwd = [0.0, 0.0, -1.0]
    else:
        fwd = [v / n for v in fwd]
    reference = _unit3_or_none(up) if up is not None else None
    if reference is None:
        reference = [0.0, 0.0, 1.0]
    right = _cross(fwd, reference)
    rn = math.sqrt(right[0] ** 2 + right[1] ** 2 + right[2] ** 2)
    if rn < 1e-9:
        right = _cross(fwd, [0.0, 1.0, 0.0])
        rn = math.sqrt(right[0] ** 2 + right[1] ** 2 + right[2] ** 2)
        if rn < 1e-9:
            right = _cross(fwd, [1.0, 0.0, 0.0])
            rn = math.sqrt(right[0] ** 2 + right[1] ** 2 + right[2] ** 2)
    if rn < 1e-9:
        right = [1.0, 0.0, 0.0]
    else:
        right = [v / rn for v in right]
    up_axis = [right[1] * fwd[2] - right[2] * fwd[1],
               right[2] * fwd[0] - right[0] * fwd[2],
               right[0] * fwd[1] - right[1] * fwd[0]]
    return fwd, right, up_axis


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def project_point(world, cam_pos, cam_target, fov_deg: float,
                  width: float, height: float, up=None
                  ) -> Optional[Tuple[float, float]]:
    """A world point as widget pixels (Qt, origin top-left), or None.

    None when the point is behind the camera, the camera has no
    direction, or the widget has no size. The arithmetic inverts
    ``camera_ray``'s UV, including the ``height - 1 - py`` flip
    ``pick_at`` uses between Qt and GL.
    """
    width = float(width)
    height = float(height)
    if width <= 0.0 or height <= 0.0:
        return None
    try:
        fwd, right, up_axis = _basis(cam_pos, cam_target, up)
    except (TypeError, ValueError):                         # pragma: no cover
        return None
    eye = [float(v) for v in cam_pos]
    offset = [float(world[i]) - eye[i] for i in range(3)]
    depth = _dot(offset, fwd)
    if depth <= 1e-9:
        return None
    k = math.tan(math.radians(float(fov_deg)) / 2.0)
    if k <= 0.0 or not math.isfinite(k):
        return None
    uv_x = _dot(offset, right) / (depth * k)
    uv_y = _dot(offset, up_axis) / (depth * k)
    px = uv_x * height + width * 0.5
    py_gl = uv_y * height + height * 0.5
    return (px, (height - 1.0) - py_gl)


def project_edge_box(bbox_min, bbox_max, cam_pos, cam_target, fov_deg: float,
                     width: float, height: float
                     ) -> Optional[Tuple[float, float, float, float]]:
    """Projected screen box of an edge, or None when a corner is unproven.

    :func:`project_aabb` drops corners behind the eye and returns the
    rest, which shrinks the box. An edge with any corner behind the
    eye is unproven, so the caller sets ``screen_box_known`` False.
    """
    try:
        lo = [float(v) for v in bbox_min]
        hi = [float(v) for v in bbox_max]
    except (TypeError, ValueError):
        return None
    xs, ys = [], []
    for ix in (lo[0], hi[0]):
        for iy in (lo[1], hi[1]):
            for iz in (lo[2], hi[2]):
                p = project_point((ix, iy, iz), cam_pos, cam_target,
                                  fov_deg, width, height)
                if p is None:
                    return None
                xs.append(p[0])
                ys.append(p[1])
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def project_aabb(bbox_min, bbox_max, cam_pos, cam_target, fov_deg: float,
                 width: float, height: float, up=None
                 ) -> Optional[Tuple[float, float, float, float]]:
    """Projected screen AABB of a world-space box, or None.

    Eight corners. Those behind the camera are dropped; if any remain,
    their screen min/max is the box. A camera that sits *inside* the
    world box fills the widget — the same "it occupies the screen"
    answer ``projected_radius_px`` gives — so a window around part of
    the view still grabs it (it is not a miss).
    """
    lo = [float(v) for v in bbox_min]
    hi = [float(v) for v in bbox_max]
    eye = [float(v) for v in cam_pos]
    inside = all(lo[i] <= eye[i] <= hi[i] for i in range(3))
    if inside:
        return (0.0, 0.0, float(width), float(height))

    xs, ys = [], []
    for ix in (lo[0], hi[0]):
        for iy in (lo[1], hi[1]):
            for iz in (lo[2], hi[2]):
                p = project_point((ix, iy, iz), cam_pos, cam_target,
                                  fov_deg, width, height, up)
                if p is None:
                    continue
                xs.append(p[0])
                ys.append(p[1])
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def camera_depth(world, cam_pos, cam_target) -> Optional[float]:
    """Metres along the shader's forward, or None when behind the eye."""
    try:
        fwd, _, _ = _basis(cam_pos, cam_target)
    except (TypeError, ValueError):                         # pragma: no cover
        return None
    eye = [float(v) for v in cam_pos]
    offset = [float(world[i]) - eye[i] for i in range(3)]
    depth = _dot(offset, fwd)
    if depth <= 1e-9:
        return None
    return depth


def aabb_depth_range(bbox_min, bbox_max, cam_pos, cam_target):
    """``(near, far)`` camera-space depths of a world AABB, or None.

    Eight corners. Those behind the camera are dropped; if any remain,
    the min/max along the shader's forward is the range the occlusion
    test uses. None when the whole box is behind the eye.
    """
    lo = [float(v) for v in bbox_min]
    hi = [float(v) for v in bbox_max]
    depths = []
    for ix in (lo[0], hi[0]):
        for iy in (lo[1], hi[1]):
            for iz in (lo[2], hi[2]):
                d = camera_depth((ix, iy, iz), cam_pos, cam_target)
                if d is None:
                    continue
                depths.append(d)
    if not depths:
        return None
    return (min(depths), max(depths))


# ── Drawn vs hidden ───────────────────────────────────────────────────────────

def instance_is_drawn(instance) -> bool:
    """False when the 3-D view would not paint this instance.

    The viewport already knows this: no part, ``visible`` is False
    (the hide hook; instance hide is not a tree eye yet), or
    ``transparency`` ≤ 0 (``set_transparency(0)`` is a hidden
    shell). Sketch-eye ``FeatureNode.visible`` is not this — that
    overlay does not hide a solid.
    """
    if instance is None:
        return False
    if getattr(instance, 'part', None) is None:
        return False
    if bool(getattr(instance, 'suppressed', False)):
        return False
    if getattr(instance, 'visible', True) is False:
        return False
    if bool(getattr(instance, 'hidden', False)):
        return False
    try:
        alpha = float(getattr(instance, 'transparency', 1.0))
    except (TypeError, ValueError, AttributeError):
        return True
    return alpha > 0.0


def face_is_drawn(part, identifier) -> bool:
    """False when a click could not name this face.

    ACTIVE faces only — the same set ``named_faces()`` and the pick
    resolver use. A suppressed feature's faces leave that set. The
    tree-eye on a sketch does not hide a solid face.
    """
    if part is None or not identifier:
        return False
    registry = getattr(part, '_face_registry', None)
    if registry is not None:
        try:
            face = registry.find(identifier)
        except (TypeError, AttributeError):
            face = None
        created_by = getattr(face, 'created_by', None) if face is not None else None
        getter = getattr(part, 'get_feature', None)
        node = getter(created_by) if getter is not None and created_by else None
        if node is not None and getattr(node, 'suppressed', False):
            return False
    try:
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.registry import FaceNotActiveError
    except ImportError:                                     # pragma: no cover
        return False
    try:
        frame = named_face_frame(part, identifier)
    except FaceNotActiveError:
        return False
    except (TypeError, ValueError, AttributeError):
        return False
    return frame is not None and getattr(frame, 'point', None) is not None


# ── Targets and the hit list ──────────────────────────────────────────────────

@dataclass(frozen=True)
class FaceTarget:
    """A named face, already placed in widget pixels.

    ``x, y`` is the frame origin. ``x_min..y_max`` is the projected
    extent; omitted means the face is still a point at the origin
    (a face we could not bound). Window and crossing then agree, the
    way they did before extents shipped.
    """

    instance_name: Optional[str]
    identifier: str
    x: float
    y: float
    x_min: Optional[float] = None
    y_min: Optional[float] = None
    x_max: Optional[float] = None
    y_max: Optional[float] = None
    depth_near: Optional[float] = None
    depth_far: Optional[float] = None
    world_min: Optional[tuple] = None
    world_max: Optional[tuple] = None

    @property
    def key(self) -> FaceKey:
        return (self.instance_name, str(self.identifier))

    @property
    def box(self) -> Tuple[float, float, float, float]:
        if self.x_min is None or self.y_min is None \
                or self.x_max is None or self.y_max is None:
            return (self.x, self.y, self.x, self.y)
        return (self.x_min, self.y_min, self.x_max, self.y_max)


@dataclass(frozen=True)
class InstanceTarget:
    """An assembly instance, as its projected AABB in widget pixels."""

    index: int
    name: Optional[str]
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    depth_near: Optional[float] = None
    depth_far: Optional[float] = None
    world_min: Optional[tuple] = None
    world_max: Optional[tuple] = None

    @property
    def box(self) -> Tuple[float, float, float, float]:
        return (self.x_min, self.y_min, self.x_max, self.y_max)


@dataclass(frozen=True)
class EdgeTarget:
    """A named edge, as its projected screen box.

    Visibility is the pick buffer: :func:`visible_edge_keys` decides
    whether the edge was seen. The screen box decides window versus
    crossing. ``samples`` is unused by that path.
    """

    instance_name: Optional[str]
    identifier: str
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    samples: tuple = ()
    #: False when no world box could be projected. Window then drops
    #: the edge (there is no proof the whole curve is inside). Crossing
    #: still keeps a buffer-named edge.
    screen_box_known: bool = True

    @property
    def key(self) -> FaceKey:
        return (self.instance_name, str(self.identifier))

    @property
    def box(self) -> Tuple[float, float, float, float]:
        return (self.x_min, self.y_min, self.x_max, self.y_max)


@dataclass(frozen=True)
class BoxHit:
    """What the rubber-band selected.

    One of the two tuples is populated, matching the picking model
    and the filter bar: faces on a part run, on an assembly with
    the Faces filter, or on Auto with exactly one instance already
    selected; instances otherwise. Both empty is a miss — the
    window treats that like a click on empty space.
    """

    faces: Tuple[FaceKey, ...] = ()
    instances: Tuple[Tuple[int, Optional[str]], ...] = ()
    edges: Tuple[FaceKey, ...] = ()
    crossing: bool = False

    @property
    def empty(self) -> bool:
        return not self.faces and not self.instances and not self.edges


def face_targets(entries: Iterable,
                 cam_pos, cam_target, fov_deg: float,
                 width: float, height: float, up=None) -> list:
    """Project ``(instance_name, identifier, world_point[, bbox])`` rows.

    ``bbox`` is optional ``(bbox_min, bbox_max)`` in world metres —
    the face's extent. When present, the target carries a projected
    screen AABB so window and crossing can see past the origin. When
    absent, the target is the origin: a point, the way a click is.

    A face that will not project is dropped rather than refused: a
    face behind the camera is not in the box, and saying so as a
    refusal would turn a drag that missed into an error.
    """
    out = []
    for row in entries:
        bbox = None
        if len(row) == 4:
            instance_name, identifier, world, bbox = row
        else:
            instance_name, identifier, world = row[:3]
        xy = project_point(world, cam_pos, cam_target, fov_deg,
                           width, height, up)
        box = None
        lo = hi = None
        if bbox is not None:
            try:
                lo, hi = bbox
            except (TypeError, ValueError):
                lo = hi = None
            if lo is not None:
                box = project_aabb(lo, hi, cam_pos, cam_target, fov_deg,
                                   width, height, up)
        if xy is None and box is None:
            continue
        if xy is None:
            xy = ((box[0] + box[2]) * 0.5, (box[1] + box[3]) * 0.5)
        depth = None
        if lo is not None:
            depth = aabb_depth_range(lo, hi, cam_pos, cam_target)
        if depth is None:
            d = camera_depth(world, cam_pos, cam_target)
            if d is not None:
                depth = (d, d)
        near, far = (depth if depth is not None else (None, None))
        world_min = world_max = None
        if lo is not None and hi is not None:
            world_min = tuple(float(v) for v in lo)
            world_max = tuple(float(v) for v in hi)
        if box is None:
            out.append(FaceTarget(instance_name, str(identifier),
                                  xy[0], xy[1],
                                  depth_near=near, depth_far=far,
                                  world_min=world_min, world_max=world_max))
        else:
            out.append(FaceTarget(instance_name, str(identifier),
                                  xy[0], xy[1], *box,
                                  depth_near=near, depth_far=far,
                                  world_min=world_min, world_max=world_max))
    return out


def instance_targets(entries: Iterable,
                     cam_pos, cam_target, fov_deg: float,
                     width: float, height: float, up=None) -> list:
    """Project ``(index, name, bbox_or_None)`` rows.

    ``bbox`` is ``(bbox_min, bbox_max)`` in world metres. None, or a
    box that will not project, is dropped — same reason as a face
    behind the camera.
    """
    out = []
    for index, name, bbox in entries:
        if bbox is None:
            continue
        try:
            lo, hi = bbox
        except (TypeError, ValueError):
            continue
        box = project_aabb(lo, hi, cam_pos, cam_target, fov_deg,
                           width, height, up)
        if box is None:
            continue
        depth = aabb_depth_range(lo, hi, cam_pos, cam_target)
        near, far = (depth if depth is not None else (None, None))
        out.append(InstanceTarget(int(index), name, *box,
                                  depth_near=near, depth_far=far,
                                  world_min=tuple(lo), world_max=tuple(hi)))
    return out


def occludes(front, back) -> bool:
    """True when ``front`` fully covers ``back`` and sits entirely closer.

    Same kind only (a face does not occlude an instance). Both need
    a camera-space depth range. The front screen box must contain
    the back one, and the two ranges must not overlap: the front
    farthest point is still closer than the back nearest. Anything
    less — a peek, a depth overlap — is not a proof, so it stays.
    Overlap is not enough: a large plate behind a small bolt would
    otherwise become unselectable. This is the bounded AABB fallback
    used when no pick buffer was read.
    """
    if type(front) is not type(back):
        return False
    fn, ff = getattr(front, 'depth_near', None), getattr(front, 'depth_far', None)
    bn, _bf = getattr(back, 'depth_near', None), getattr(back, 'depth_far', None)
    if None in (fn, ff, bn):
        return False
    if float(ff) >= float(bn):
        return False
    return aabb_inside_rect(back.box, front.box)


def drop_occluded(targets: Sequence) -> list:
    """Targets that are not fully behind another of the same kind."""
    kept = []
    items = list(targets)
    for i, t in enumerate(items):
        hidden = False
        for j, other in enumerate(items):
            if i == j:
                continue
            if occludes(other, t):
                hidden = True
                break
        if not hidden:
            kept.append(t)
    return kept


@dataclass(frozen=True)
class PickVisible:
    """What a pick-buffer readback saw inside the rubber-band.

    Empty collections mean the buffer was read and nothing was
    visible — that is a miss, not a fallback. Passing ``None``
    to :func:`hits` (no readback) is the AABB form.
    """

    instances: frozenset = frozenset()
    faces: frozenset = frozenset()
    edges: frozenset = frozenset()


def drop_invisible(targets: Sequence, visible: PickVisible) -> list:
    """Keep targets that wrote at least one pick-buffer pixel.

    :class:`InstanceTarget` matches ``visible.instances`` by index.
    :class:`FaceTarget` matches ``visible.faces`` by :class:`FaceKey`.
    :class:`EdgeTarget` matches ``visible.edges`` the same way.
    """
    inst_ids = visible.instances
    face_keys = visible.faces
    edge_keys = visible.edges
    kept = []
    for t in targets:
        if isinstance(t, FaceTarget):
            if t.key not in face_keys:
                continue
        elif isinstance(t, EdgeTarget):
            if t.key not in edge_keys:
                continue
        elif isinstance(t, InstanceTarget):
            if t.index not in inst_ids:
                continue
        kept.append(t)
    return kept


def _corners(lo, hi):
    for ix in (lo[0], hi[0]):
        for iy in (lo[1], hi[1]):
            for iz in (lo[2], hi[2]):
                yield (ix, iy, iz)


def entirely_discarded(world_min, world_max, plane) -> bool:
    """True when every corner of the world box is on the discarded side.

    The kept half-space is ``dot(p, n) <= offset``, matching
    ``scene_clipped``. A box that straddles the plane stays. A missing
    box is not a proof, so the caller leaves it.
    """
    try:
        lo = tuple(float(v) for v in world_min)
        hi = tuple(float(v) for v in world_max)
        nx, ny, nz, offset = (float(v) for v in plane)
    except (TypeError, ValueError):
        return False
    for point in _corners(lo, hi):
        if point[0] * nx + point[1] * ny + point[2] * nz <= offset:
            return False
    return True


def drop_clipped(targets: Sequence, plane) -> list:
    """Drop targets whose world box is entirely on the discarded side.

    Select-through does not call a different function. Clipped geometry
    stays gone either way.
    """
    if plane is None:
        return list(targets)
    kept = []
    for t in targets:
        lo = getattr(t, 'world_min', None)
        hi = getattr(t, 'world_max', None)
        if lo is not None and hi is not None and entirely_discarded(lo, hi, plane):
            continue
        kept.append(t)
    return kept


def point_in_polygon(x: float, y: float, polygon) -> bool:
    """Even-odd test. ``polygon`` is ``(x, y)`` widget pixels."""
    try:
        pts = [(float(p[0]), float(p[1])) for p in polygon]
    except (TypeError, ValueError, IndexError):
        return False
    if len(pts) < 3:
        return False
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if ((yi > y) != (yj > y)) and (
                x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-30) + xi):
            inside = not inside
        j = i
    return inside


def _aabb_corners(box):
    x0, y0, x1, y1 = box
    return ((x0, y0), (x0, y1), (x1, y0), (x1, y1))


# Widget-pixel rounding, not a screen-pixel hit slop.
# Length tests use max(1e-12, 64 ulps of the largest |coordinate|):
# the floor matches the previous unit-scale threshold, and the ulp
# term keeps collinearity closed after a pan. Orientation is length²
# (|AB| × perpendicular distance). Parameter t is dimensionless.
_LEN_EPS_FLOOR = 1e-12
_ULP_PAD = 64.0


def _len_eps(*values):
    mag = 0.0
    for v in values:
        av = abs(v)
        if av > mag:
            mag = av
    return max(_LEN_EPS_FLOOR, _ULP_PAD * math.ulp(mag if mag > 0.0 else 1.0))


def _area_eps(ax, ay, bx, by, *rest):
    lab = math.hypot(bx - ax, by - ay)
    le = _len_eps(ax, ay, bx, by, *rest)
    return max(le * lab, le * le)


def _polygon_xy(polygon):
    """Parse ``(x, y)`` vertices, or None when the stroke is unreadable."""
    try:
        pts = [(float(p[0]), float(p[1])) for p in polygon]
    except (TypeError, ValueError, IndexError):
        return None
    if any(not math.isfinite(x) or not math.isfinite(y) for x, y in pts):
        return None
    return pts


def _norm_aabb(box):
    x0, y0, x1, y1 = (float(v) for v in box)
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    return (x0, y0, x1, y1)


def _aabb_edges(box):
    x0, y0, x1, y1 = box
    return (
        ((x0, y0), (x1, y0)),
        ((x1, y0), (x1, y1)),
        ((x1, y1), (x0, y1)),
        ((x0, y1), (x0, y0)),
    )


def _closed_edges(pts):
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        if math.hypot(bx - ax, by - ay) <= _len_eps(ax, ay, bx, by):
            continue
        yield (ax, ay), (bx, by)


def _orient(ax, ay, bx, by, cx, cy) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _point_on_segment(px, py, a, b) -> bool:
    ax, ay = a
    bx, by = b
    le = _len_eps(px, py, ax, ay, bx, by)
    if abs(_orient(ax, ay, bx, by, px, py)) > _area_eps(
            ax, ay, bx, by, px, py):
        return False
    return (min(ax, bx) - le <= px <= max(ax, bx) + le and
            min(ay, by) - le <= py <= max(ay, by) + le)


def _point_on_polygon_boundary(x, y, pts) -> bool:
    return any(_point_on_segment(x, y, a, b) for a, b in _closed_edges(pts))


def _corner_in_lasso(x, y, pts) -> bool:
    """Even-odd fill, or on an edge so a shared boundary counts."""
    return point_in_polygon(x, y, pts) or _point_on_polygon_boundary(x, y, pts)


def _project_t(px, py, a, b) -> float:
    ax, ay = a
    bx, by = b
    abx = bx - ax
    aby = by - ay
    lab2 = abx * abx + aby * aby
    if lab2 <= 0.0:
        return 0.0
    t = ((px - ax) * abx + (py - ay) * aby) / lab2
    if t < 0.0:
        return 0.0
    if t > 1.0:
        return 1.0
    return t


def _segment_meet_ts(a, b, c, d):
    """Parameters t on closed ab where it shares a point with closed cd."""
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    abx = bx - ax
    aby = by - ay
    cdx = dx - cx
    cdy = dy - cy
    lab = math.hypot(abx, aby)
    lcd = math.hypot(cdx, cdy)
    le = _len_eps(ax, ay, bx, by, cx, cy, dx, dy)
    area = max(le * lab, le * lcd, le * le)
    if lab <= le and lcd <= le:
        if abs(ax - cx) <= le and abs(ay - cy) <= le:
            return (0.0,)
        return ()
    if lab <= le:
        return (0.0,) if _point_on_segment(ax, ay, c, d) else ()
    if lcd <= le:
        return (_project_t(cx, cy, a, b),) if _point_on_segment(
            cx, cy, a, b) else ()
    cross = abx * cdy - aby * cdx
    acx = cx - ax
    acy = cy - ay
    t_eps = le / lab
    u_eps = le / lcd
    if abs(cross) > area:
        t = (acx * cdy - acy * cdx) / cross
        u = (acx * aby - acy * abx) / cross
        if -t_eps <= t <= 1.0 + t_eps and -u_eps <= u <= 1.0 + u_eps:
            if t < 0.0:
                t = 0.0
            elif t > 1.0:
                t = 1.0
            return (t,)
        return ()
    if abs(abx * acy - aby * acx) > area:
        return ()
    ts = []
    if _point_on_segment(cx, cy, a, b):
        ts.append(_project_t(cx, cy, a, b))
    if _point_on_segment(dx, dy, a, b):
        ts.append(_project_t(dx, dy, a, b))
    if _point_on_segment(ax, ay, c, d):
        ts.append(0.0)
    if _point_on_segment(bx, by, c, d):
        ts.append(1.0)
    return tuple(ts)


def _segments_intersect(a, b, c, d) -> bool:
    """Closed segments: a proper crossing or a shared point/overlap."""
    return bool(_segment_meet_ts(a, b, c, d))


def _strict_inside_aabb(x, y, box, le) -> bool:
    x0, y0, x1, y1 = box
    return x0 + le < x < x1 - le and y0 + le < y < y1 - le


def _clip_segment_to_aabb(px, py, qx, qy, box, le):
    """Liang–Barsky overlap of a segment with the closed rectangle, or None."""
    x0, y0, x1, y1 = box
    dx = qx - px
    dy = qy - py
    t0 = 0.0
    t1 = 1.0
    for p, q in (
            (-dx, px - x0),
            (dx, x1 - px),
            (-dy, py - y0),
            (dy, y1 - py),
    ):
        if abs(p) <= le:
            if q < -le:
                return None
            continue
        r = q / p
        if p < 0.0:
            if r > t1:
                return None
            if r > t0:
                t0 = r
        else:
            if r < t0:
                return None
            if r < t1:
                t1 = r
    if t0 > t1:
        return None
    return t0, t1


def _segment_cuts_aabb_interior(a, b, box) -> bool:
    """True when the segment meets the open rectangle.

    A chord through the box, or a vertex strictly inside, is a cut.
    Collinear contact along a box edge is not: that is a shared
    boundary, and window containment still holds. A zero-area box
    has no interior; line containment samples the span instead.
    """
    x0, y0, x1, y1 = box
    ax, ay = a
    bx, by = b
    le = _len_eps(x0, y0, x1, y1, ax, ay, bx, by)
    if (x1 - x0) <= 2.0 * le or (y1 - y0) <= 2.0 * le:
        return False
    if _strict_inside_aabb(ax, ay, box, le) or _strict_inside_aabb(
            bx, by, box, le):
        return True
    clipped = _clip_segment_to_aabb(ax, ay, bx, by, box, le)
    if clipped is None:
        return False
    t0, t1 = clipped
    span = math.hypot(bx - ax, by - ay)
    t_eps = le / span if span > le else 1.0
    if t1 - t0 <= t_eps:
        return False
    tm = 0.5 * (t0 + t1)
    return _strict_inside_aabb(
        ax + (bx - ax) * tm, ay + (by - ay) * tm, box, le)


def _segment_inside_polygon(a, b, pts) -> bool:
    """True when every point of closed ab sits in the fill or on the stroke.

    Split ab at lasso intersections and sample each span. Endpoints
    alone would accept a chord through a notch.
    """
    ax, ay = a
    bx, by = b
    le = _len_eps(ax, ay, bx, by, *(c for p in pts for c in p))
    span = math.hypot(bx - ax, by - ay)
    if span <= le:
        return _corner_in_lasso(ax, ay, pts)
    t_eps = le / span
    ts = [0.0, 1.0]
    for c, d in _closed_edges(pts):
        ts.extend(_segment_meet_ts(a, b, c, d))
    ts.sort()
    uniq = [0.0]
    for t in ts:
        if t < 0.0 or t > 1.0:
            continue
        if t - uniq[-1] > t_eps:
            uniq.append(t)
    if uniq[-1] < 1.0 - t_eps:
        uniq.append(1.0)
    else:
        uniq[-1] = 1.0
    dx = bx - ax
    dy = by - ay
    for i in range(len(uniq) - 1):
        tm = 0.5 * (uniq[i] + uniq[i + 1])
        if not _corner_in_lasso(ax + dx * tm, ay + dy * tm, pts):
            return False
    return True


def aabb_inside_polygon(box, polygon) -> bool:
    """True when the whole rectangle sits in the lasso (window).

    Corners use even-odd fill; a point on an edge counts as inside so
    a box that matches the stroke stays in. A concave notch that
    crosses the rectangle's interior is not containment, even when
    every corner is in. A zero-width or zero-height box is a line (or
    a point): the whole span must sit in the fill, not only the
    endpoints. Shared boundary contact is not an interior cut. Fewer
    than three finite vertices is a miss.
    """
    pts = _polygon_xy(polygon)
    if pts is None or not pts:
        return False
    if not all(_corner_in_lasso(x, y, pts) for x, y in _aabb_corners(box)):
        return False
    if len(pts) < 3:
        return False
    try:
        aabb = _norm_aabb(box)
    except (TypeError, ValueError):
        return False
    x0, y0, x1, y1 = aabb
    le = _len_eps(x0, y0, x1, y1, *(c for p in pts for c in p))
    width = x1 - x0
    height = y1 - y0
    if width <= le and height <= le:
        return True
    if height <= le:
        return _segment_inside_polygon((x0, y0), (x1, y0), pts)
    if width <= le:
        return _segment_inside_polygon((x0, y0), (x0, y1), pts)
    return not any(
        _segment_cuts_aabb_interior(a, b, aabb) for a, b in _closed_edges(pts))


def aabb_hits_polygon(box, polygon) -> bool:
    """True when the rectangle and the lasso overlap (crossing).

    A box corner in the fill or on the stroke, a stroke vertex in the
    box, or a true edge crossing all count. The test is closed: a
    shared edge is a hit, matching :func:`aabb_intersects_rect`. A
    plus of two rectangles — no vertex of either inside the other —
    is a hit. Disjoint boxes stay a miss. An unreadable stroke is a
    miss.
    """
    pts = _polygon_xy(polygon)
    if pts is None:
        return False
    if any(_corner_in_lasso(x, y, pts) for x, y in _aabb_corners(box)):
        return True
    try:
        aabb = _norm_aabb(box)
    except (TypeError, ValueError):
        return False
    x0, y0, x1, y1 = aabb
    for px, py in pts:
        if x0 <= px <= x1 and y0 <= py <= y1:
            return True
    if len(pts) < 3:
        return False
    edges = _aabb_edges(aabb)
    return any(
        _segments_intersect(a, b, c, d)
        for a, b in _closed_edges(pts)
        for c, d in edges
    )


def _polygon_contains_mask(wx, wy, polygon):
    """Even-odd mask. ``wx`` and ``wy`` broadcast to the device grid.

    One numpy pass per polygon edge. The old per-pixel Python loop
    was about 3.7M point-in-polygon calls for a full-viewport lasso
    at device pixel ratio 2.
    """
    import numpy as np

    try:
        pts = np.asarray(
            [(float(p[0]), float(p[1])) for p in polygon], dtype=np.float64)
    except (TypeError, ValueError, IndexError):
        return None
    if len(pts) < 3:
        return None
    x = np.asarray(wx, dtype=np.float64)
    y = np.asarray(wy, dtype=np.float64)
    x, y = np.broadcast_arrays(x, y)
    inside = np.zeros(x.shape, dtype=bool)
    xj = float(pts[-1, 0])
    yj = float(pts[-1, 1])
    for xi, yi in pts:
        xi = float(xi)
        yi = float(yi)
        dy = yj - yi
        denom = dy if dy != 0.0 else 1e-30
        cross = ((yi > y) != (yj > y)) & (
            x < (xj - xi) * (y - yi) / denom + xi)
        inside ^= cross
        xj, yj = xi, yi
    return inside


def lasso_device_mask(polygon, widget_h, dpr, fb_w, fb_h):
    """``(gx, gy, mask)`` for the stroke, or None.

    ``mask`` is bool ``(gh, gw)`` over the polygon's device-pixel
    bbox, True where the pixel centre is inside the stroke. Built
    once and reused for every pick pass. The centre's widget y is
    ``widget_h - (py + 0.5) / dpr``, which is
    ``(fb_h - py - 0.5) / dpr`` when the framebuffer is ``widget_h``
    times the device pixel ratio — the inverse of
    :func:`widget_rect_to_gl`, with no extra widget pixel. That
    correction stays in this function. The shared
    ``gl_pixel_from_widget`` mapping,
    ``(height - py - 1) * dpr + 0.5``, is left unchanged.
    """
    import numpy as np

    try:
        xs = [float(p[0]) for p in polygon]
        ys = [float(p[1]) for p in polygon]
        dpr = float(dpr)
        widget_h = float(widget_h)
    except (TypeError, ValueError, IndexError):
        return None
    if len(xs) < 3 or dpr <= 0.0:
        return None
    region = widget_rect_to_gl(
        min(xs), min(ys), max(xs), max(ys), widget_h, dpr, fb_w, fb_h)
    if region is None:
        return None
    gx, gy, gw, gh = region
    # Device-pixel centres. py is the GL row (origin bottom-left).
    wx = (float(gx) + np.arange(gw, dtype=np.float64) + 0.5) / dpr
    py = float(gy) + np.arange(gh, dtype=np.float64) + 0.5
    wy = widget_h - py / dpr
    mask = _polygon_contains_mask(wx[None, :], wy[:, None], polygon)
    if mask is None:
        return None
    return int(gx), int(gy), mask


def lasso_device_pixels(polygon, widget_h, dpr, fb_w, fb_h):
    """Device pixels inside the stroke. The hot path is the mask.

    Tests that want the coordinate list still get it. Box and lasso
    selection applies :func:`lasso_device_mask` once and reuses it.
    """
    import numpy as np

    packed = lasso_device_mask(polygon, widget_h, dpr, fb_w, fb_h)
    if packed is None:
        return []
    gx, gy, mask = packed
    ys, xs = np.nonzero(mask)
    return [(int(gx) + int(x), int(gy) + int(y)) for y, x in zip(ys.tolist(), xs.tolist())]


#: About one sample every 2 px along a projected edge. Denser is fine;
#: the pick buffer itself is one sample per device pixel.
EDGE_SAMPLE_STRIDE_PX = 2.0


def samples_along_segment(x0, y0, t0, x1, y1, t1,
                          stride: float = EDGE_SAMPLE_STRIDE_PX) -> list:
    """``(x, y, along_ray_m)`` along a screen segment, endpoints included.

    ``t0`` and ``t1`` are metres from the eye. They are interpolated
    with the screen parameter. Visibility is
    :func:`kenforma.gpu.face_pick.along_ray_matches`.
    """
    try:
        ax, ay, bx, by = float(x0), float(y0), float(x1), float(y1)
        ta, tb = float(t0), float(t1)
        step = float(stride)
    except (TypeError, ValueError):
        return []
    if step <= 0.0:
        step = EDGE_SAMPLE_STRIDE_PX
    length = math.hypot(bx - ax, by - ay)
    if length <= 1e-9:
        return [(ax, ay, ta)]
    steps = max(1, int(math.ceil(length / step)))
    out = []
    for i in range(steps + 1):
        u = i / steps
        out.append((ax + (bx - ax) * u, ay + (by - ay) * u,
                    ta + (tb - ta) * u))
    return out


def curve_piece_count(max_gap_px, pieces, stride: float = EDGE_SAMPLE_STRIDE_PX,
                      minimum: int = 8, cap: int = 4096) -> int:
    """How many chords-worth of ``curve.Value`` samples an edge needs.

    At least ``minimum`` (eight). When the widest projected gap is
    still above ``stride`` pixels, grow the count so the next pass
    lands near that stride. ``cap`` stops a runaway.
    """
    try:
        count = int(pieces)
    except (TypeError, ValueError):
        count = 0
    if count < 1:
        count = 0
    if count < int(minimum):
        return int(minimum)
    try:
        gap = float(max_gap_px)
        step = float(stride)
    except (TypeError, ValueError):
        return count
    if step <= 0.0:
        step = EDGE_SAMPLE_STRIDE_PX
    if not math.isfinite(gap) or gap <= step or count >= int(cap):
        return count
    grown = int(math.ceil(count * gap / step))
    return min(int(cap), max(count + 1, grown))


def pixel_footprint_m(sample_t, fov_deg, fb_h) -> float:
    """Metres one framebuffer pixel covers at ``sample_t`` from the eye.

    ``2 * t * tan(fov/2) / fb_h``. The edge test allows two of these
    on top of the packed-depth tolerance.
    """
    try:
        height = float(fb_h)
        distance = abs(float(sample_t))
        half = math.tan(math.radians(float(fov_deg) * 0.5))
    except (TypeError, ValueError):
        return 0.0
    if height <= 0.0 or not math.isfinite(half):
        return 0.0
    return 2.0 * distance * half / height


def edge_sample_eps(sample_t, tol, fov_deg, fb_h) -> float:
    """One-sided slack for an edge sample against the pick buffer.

    ``max(tol, 2 * pixel_footprint_m)``. ``tol`` is
    ``along_ray_tolerance_m`` for this buffer, computed once per
    gesture. Only the footprint depends on ``sample_t``. A tilted
    face's pixel centre can sit about 0.7 px off the edge, which is
    more than the 0.1 mm window. Two footprints cover that. An
    occluder is closer by far more than this.
    """
    try:
        allowance = float(tol)
    except (TypeError, ValueError):
        return 0.0
    return max(allowance, 2.0 * pixel_footprint_m(sample_t, fov_deg, fb_h))


def project_gl(world, cam_pos, cam_target, fov_deg, fb_w, fb_h):
    """A world point as GL pixels (origin bottom-left), or None.

    :func:`project_point` returns widget pixels. The pick buffer is
    the framebuffer, so an edge sample indexes that grid.
    """
    xy = project_point(world, cam_pos, cam_target, fov_deg, fb_w, fb_h)
    if xy is None:
        return None
    return (xy[0], (float(fb_h) - 1.0) - xy[1])


def _edge_sample_chain(row, cam_pos, cam_target, fov_deg, fb_w, fb_h):
    """``(sx, sy, world_point)`` samples for one candidate edge.

    A straight edge is ``(index, name, identifier, p0, p1)``. Screen
    samples are about every 2 px and the 3-D point is the line at
    that parameter, which is the curve. That row is the test shape.
    An endpoint behind the eye makes ``project_gl`` return None, and
    the chain is empty, so the edge is dropped. The row is not live.
    A curved edge is ``(index, name, identifier, points)`` with
    ``points`` already evaluated on the curve (``curve.Value``, not
    a chord). Those points are the samples, and a point that does
    not project is skipped.
    """
    try:
        if len(row) >= 5:
            p0 = tuple(float(v) for v in row[3])
            p1 = tuple(float(v) for v in row[4])
            straight = [(p0, p1)]
        else:
            raw = row[3]
            first = raw[0]
            if isinstance(first, (int, float)):
                return []
            straight = None
            points = [tuple(float(v) for v in p) for p in raw]
    except (TypeError, ValueError, IndexError):
        return []
    if straight is not None:
        p0, p1 = straight[0]
        a = project_gl(p0, cam_pos, cam_target, fov_deg, fb_w, fb_h)
        b = project_gl(p1, cam_pos, cam_target, fov_deg, fb_w, fb_h)
        if a is None or b is None:
            return []
        chain = samples_along_segment(a[0], a[1], 0.0, b[0], b[1], 1.0)
        out = []
        for sx, sy, u in chain:
            point = (
                p0[0] + (p1[0] - p0[0]) * u,
                p0[1] + (p1[1] - p0[1]) * u,
                p0[2] + (p1[2] - p0[2]) * u,
            )
            out.append((sx, sy, point))
        return out
    out = []
    for point in points:
        xy = project_gl(point, cam_pos, cam_target, fov_deg, fb_w, fb_h)
        if xy is None:
            continue
        out.append((xy[0], xy[1], point))
    return out


def _on_discarded_side(point, plane) -> bool:
    """True when ``point`` is on the clipped-away side of the plane.

    The kept half-space is ``dot(p, n) <= offset``. The plane itself
    stays, so a cap can still be rejected by the buffer depth.
    """
    if plane is None:
        return False
    try:
        nx, ny, nz, offset = (float(v) for v in plane)
        side = (float(point[0]) * nx + float(point[1]) * ny
                + float(point[2]) * nz)
    except (TypeError, ValueError, IndexError):
        return False
    return side > offset


def visible_edge_keys(segments, rgba, *, gx, gy, fb_w, fb_h,
                      cam_pos, cam_target, fov_deg, t_scale,
                      depth_bits, id_bits, clip_plane=None):
    """Edge keys whose projected samples are really in the pick buffer.

    ``segments`` are straight ``(index, name, identifier, p0, p1)``
    rows or curved ``(index, name, identifier, points)`` rows, in
    world metres. A straight edge is sampled about every 2 px. A
    curved edge's points are already ``curve.Value`` samples.

    Each sample's eye distance is the 3-D point dotted onto its
    pixel ray. The pixel index is ``floor`` of that continuous
    coordinate (pixel ``i`` spans ``[i, i+1)``). ``round`` lands on
    the outside pixel of every body's right and top outline. The
    test then searches the 3×3 neighbourhood.

    A neighbour passes when it holds the owner id and
    ``buffer_t >= sample_t - eps``, with
    ``eps = max(tolerance, 2 * pixel footprints)``. A two-sided
    0.1 mm window misses a tilted face. A cap pixel adds nothing.
    A sample on the discarded side of the clip plane is skipped,
    so the one-sided test cannot accept whatever lies behind it.
    The edge is kept when at least one sample passes.
    """
    import numpy as np

    from kenforma.gpu.face_pick import (
        along_ray_matches, along_ray_tolerance_m, camera_ray,
        decode_pick_pixel, plane_along_ray,
    )

    try:
        arr = np.asarray(rgba)
    except (TypeError, ValueError):
        return frozenset()
    if arr.ndim != 3 or arr.shape[-1] < 4:
        return frozenset()
    height, width = int(arr.shape[0]), int(arr.shape[1])
    gx = int(gx)
    gy = int(gy)
    # The packed-depth window does not depend on the sample. The
    # footprint does, and that stays inside the per-sample loop.
    tol = along_ray_tolerance_m(t_scale, depth_bits)
    kept = set()
    for row in segments:
        try:
            idx = int(row[0])
            name = row[1]
            ident = str(row[2])
        except (TypeError, ValueError, IndexError):
            continue
        chain = _edge_sample_chain(
            row, cam_pos, cam_target, fov_deg, fb_w, fb_h)
        if _segment_is_visible(
                chain, idx, arr, width, height, gx, gy,
                fb_w, fb_h, cam_pos, cam_target, fov_deg, t_scale,
                depth_bits, tol, id_bits, clip_plane, camera_ray,
                decode_pick_pixel, along_ray_matches, plane_along_ray):
            kept.add((name, ident))
    return frozenset(kept)


def _segment_is_visible(chain, idx, arr, width, height, gx, gy,
                        fb_w, fb_h, cam_pos, cam_target, fov_deg, t_scale,
                        depth_bits, tol, id_bits, clip_plane, camera_ray,
                        decode_pick_pixel, along_ray_matches, plane_along_ray):
    for sx, sy, point in chain:
        if _on_discarded_side(point, clip_plane):
            continue
        try:
            ro, rd = camera_ray(float(sx), float(sy), int(fb_w), int(fb_h),
                                cam_pos, cam_target, float(fov_deg))
            sample_t = (
                (point[0] - float(ro[0])) * float(rd[0])
                + (point[1] - float(ro[1])) * float(rd[1])
                + (point[2] - float(ro[2])) * float(rd[2])
            )
        except (TypeError, ValueError):
            continue
        eps = edge_sample_eps(sample_t, tol, fov_deg, fb_h)
        ix0 = math.floor(float(sx))
        iy0 = math.floor(float(sy))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                lx = (ix0 + dx) - gx
                ly = (iy0 + dy) - gy
                if not (0 <= lx < width and 0 <= ly < height):
                    continue
                pix = arr[ly, lx]
                pixel = (int(pix[0]), int(pix[1]), int(pix[2]), int(pix[3]))
                hit_id, buffer_t, _reason = decode_pick_pixel(
                    pixel, t_scale, bits=id_bits)
                if hit_id != idx or buffer_t is None:
                    continue
                if clip_plane is not None:
                    try:
                        ro_px, rd_px = camera_ray(
                            (ix0 + dx) + 0.5, (iy0 + dy) + 0.5,
                            int(fb_w), int(fb_h),
                            cam_pos, cam_target, float(fov_deg))
                    except (TypeError, ValueError):
                        continue
                    plane_t = plane_along_ray(ro_px, rd_px, clip_plane)
                    if along_ray_matches(buffer_t, plane_t, t_scale, depth_bits):
                        continue
                if buffer_t >= sample_t - eps:
                    return True
    return False


def _window_geom(box, rect, polygon) -> bool:
    if polygon is not None:
        return aabb_inside_polygon(box, polygon)
    return aabb_inside_rect(box, rect)


def _crossing_geom(box, rect, polygon) -> bool:
    if polygon is not None:
        return aabb_hits_polygon(box, polygon)
    return aabb_intersects_rect(box, rect)


def _target_in_visible(target, visible: PickVisible) -> bool:
    if isinstance(target, FaceTarget):
        return target.key in visible.faces
    if isinstance(target, EdgeTarget):
        return target.key in visible.edges
    if isinstance(target, InstanceTarget):
        return target.index in visible.instances
    return False


def widget_rect_to_gl(x0, y0, x1, y1, widget_h, dpr, fb_w, fb_h):
    """Inclusive GL-pixel rect of a widget-pixel rubber-band.

    The same mapping ``pick_at`` uses: Qt origin top-left, GL origin
    bottom-left, times the device-pixel ratio, clamped to the
    framebuffer. Returns ``(gx, gy, gw, gh)`` or None when the
    framebuffer has no size.
    """
    try:
        fb_w = int(fb_w)
        fb_h = int(fb_h)
        widget_h = float(widget_h)
        dpr = float(dpr)
    except (TypeError, ValueError):
        return None
    if fb_w < 1 or fb_h < 1 or widget_h <= 0.0 or dpr <= 0.0:
        return None

    def _to_gl(mx, my):
        gx = int(float(mx) * dpr)
        gy = int((widget_h - float(my) - 1.0) * dpr)
        gx = max(0, min(fb_w - 1, gx))
        gy = max(0, min(fb_h - 1, gy))
        return gx, gy

    try:
        ax, ay = _to_gl(x0, y0)
        bx, by = _to_gl(x1, y1)
    except (TypeError, ValueError):
        return None
    gx = min(ax, bx)
    gy = min(ay, by)
    return (gx, gy, abs(ax - bx) + 1, abs(ay - by) + 1)


def hits(x0: float, y0: float, x1: float, y1: float,
         targets: Sequence, visible=None, *,
         select_through: bool = False, clip_plane=None,
         polygon=None) -> BoxHit:
    """Which of ``targets`` the gesture hit.

    A rectangle is ``(x0, y0)`` to ``(x1, y1)``. A lasso passes
    ``polygon`` as ``(x, y)`` widget pixels and ignores the rectangle
    except as a fallback when the stroke has fewer than three points.
    Window versus crossing is the drag's x direction, or the stroke's
    first-to-last x.

    Visible-only (the default): crossing keeps an entity with at least
    one pick-buffer pixel inside the gesture. Window also requires the
    whole screen AABB inside. With no buffer, the bounded AABB fallback
    drops a farther target whose screen box is contained by a closer
    one. A peek that sticks out stays.

    ``select_through`` adds entities that pass the geometric test but
    wrote no pixel. It does not bring back a target
    :func:`entirely_discarded` by ``clip_plane``.
    """
    items = drop_clipped(list(targets), clip_plane)
    use_polygon = polygon is not None and len(tuple(polygon)) >= 3
    poly = tuple(polygon) if use_polygon else None
    if poly is not None:
        crossing = is_crossing(poly[0][0], poly[-1][0])
        rect = (
            min(p[0] for p in poly), min(p[1] for p in poly),
            max(p[0] for p in poly), max(p[1] for p in poly),
        )
    else:
        rect = normalize_rect(x0, y0, x1, y1)
        crossing = is_crossing(x0, x1)
    if visible is None and not select_through:
        items = drop_occluded(items)

    faces = []
    instances = []
    edges = []
    seen_faces = set()
    seen_inst = set()
    seen_edges = set()
    for t in items:
        if not _gesture_keeps(
                t, rect, poly, crossing, visible, select_through):
            continue
        if isinstance(t, FaceTarget):
            key = t.key
            if key in seen_faces:
                continue
            seen_faces.add(key)
            faces.append(key)
        elif isinstance(t, EdgeTarget):
            key = t.key
            if key in seen_edges:
                continue
            seen_edges.add(key)
            edges.append(key)
        elif isinstance(t, InstanceTarget):
            inst = (t.index, t.name)
            if inst in seen_inst:
                continue
            seen_inst.add(inst)
            instances.append(inst)
    return BoxHit(faces=tuple(faces), instances=tuple(instances),
                  edges=tuple(edges), crossing=crossing)


def _gesture_keeps(target, rect, polygon, crossing, visible,
                   select_through: bool) -> bool:
    """W1 for one target. Clip rejection already happened."""
    # No projected box: window has nothing to prove, so the edge
    # drops. Crossing keeps it only when the buffer named it.
    if isinstance(target, EdgeTarget) and not target.screen_box_known:
        if not crossing:
            return False
        return visible is not None and _target_in_visible(target, visible)
    box = target.box
    if select_through:
        if crossing:
            return _crossing_geom(box, rect, polygon)
        return _window_geom(box, rect, polygon)
    if visible is not None:
        if not _target_in_visible(target, visible):
            return False
        if crossing:
            return True
        return _window_geom(box, rect, polygon)
    if crossing:
        return _crossing_geom(box, rect, polygon)
    return _window_geom(box, rect, polygon)


def world_aabb(bbox_min, bbox_max, transform=None):
    """A local AABB through a 4×4 local→world, or as-is.

    Eight corners, then the axis-aligned box that holds them. None
    for ``transform`` is a part run: local *is* world.
    """
    try:
        lo = [float(v) for v in bbox_min]
        hi = [float(v) for v in bbox_max]
    except (TypeError, ValueError):
        return None
    xs, ys, zs = [], [], []
    for ix in (lo[0], hi[0]):
        for iy in (lo[1], hi[1]):
            for iz in (lo[2], hi[2]):
                p = world_point((ix, iy, iz), transform)
                xs.append(p[0])
                ys.append(p[1])
                zs.append(p[2])
    return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def _unit3(vec):
    try:
        values = [float(v) for v in vec]
    except (TypeError, ValueError):
        return None
    length = math.sqrt(sum(v * v for v in values))
    if length <= 1e-12:
        return None
    return (values[0] / length, values[1] / length, values[2] / length)


def _project_onto_plane(point, origin, normal):
    d = ((point[0] - origin[0]) * normal[0]
         + (point[1] - origin[1]) * normal[1]
         + (point[2] - origin[2]) * normal[2])
    return (point[0] - d * normal[0],
            point[1] - d * normal[1],
            point[2] - d * normal[2])


def _slab_aabb(bbox_min, bbox_max, point, normal):
    """The feature box, flattened onto the face plane."""
    n = _unit3(normal)
    if n is None:
        return (tuple(float(v) for v in bbox_min),
                tuple(float(v) for v in bbox_max))
    origin = (float(point[0]), float(point[1]), float(point[2]))
    xs, ys, zs = [], [], []
    lo = [float(v) for v in bbox_min]
    hi = [float(v) for v in bbox_max]
    for ix in (lo[0], hi[0]):
        for iy in (lo[1], hi[1]):
            for iz in (lo[2], hi[2]):
                p = _project_onto_plane((ix, iy, iz), origin, n)
                xs.append(p[0])
                ys.append(p[1])
                zs.append(p[2])
    return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def face_aabb_si(part, identifier):
    """World AABB of a named face, SI metres, or None.

    A plane is the creating feature's bbox flattened onto the face —
    the same slab ``named_face_frame`` sits on. A cylinder is that
    feature's bbox (the tool volume). None when neither can be
    formed: the caller then treats the face as a point at the origin.

    Feature-tree prediction, not OCC. A face the binder cannot place
    is not in the box, and saying so as a refusal would turn a drag
    that missed into an error.
    """
    try:
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.registry import FaceNotActiveError
    except ImportError:                                     # pragma: no cover
        return None
    try:
        frame = named_face_frame(part, identifier)
    except FaceNotActiveError:
        return None
    except (TypeError, ValueError, AttributeError):
        return None
    if frame is None:
        return None

    registry = getattr(part, '_face_registry', None)
    face = registry.find(identifier) if registry is not None else None
    created_by = getattr(face, 'created_by', None) if face is not None else None
    getter = getattr(part, 'get_feature', None)
    node = getter(created_by) if getter is not None and created_by else None
    feat_box = None
    method = getattr(part, 'feature_bbox_si', None)
    if method is not None and node is not None:
        try:
            feat_box = method(node, include_subtractive=True)
        except (TypeError, ValueError, AttributeError):
            feat_box = None

    if getattr(frame, 'is_plane', False) and feat_box is not None \
            and getattr(frame, 'point', None) is not None \
            and getattr(frame, 'normal', None) is not None:
        return _slab_aabb(feat_box[0], feat_box[1], frame.point, frame.normal)
    if feat_box is not None:
        return feat_box
    return None


def world_point(local, transform=None):
    """``local`` (metres) through a 4×4 local→world, or as-is.

    ``transform`` is what ``PartInstance`` carries. None is a part run:
    the part's local frame *is* world.
    """
    p = (float(local[0]), float(local[1]), float(local[2]))
    if transform is None:
        return p
    try:
        row0, row1, row2 = transform[0], transform[1], transform[2]
        return (
            float(row0[0]) * p[0] + float(row0[1]) * p[1]
            + float(row0[2]) * p[2] + float(row0[3]),
            float(row1[0]) * p[0] + float(row1[1]) * p[1]
            + float(row1[2]) * p[2] + float(row1[3]),
            float(row2[0]) * p[0] + float(row2[1]) * p[1]
            + float(row2[2]) * p[2] + float(row2[3]),
        )
    except (TypeError, ValueError, IndexError):
        return p
