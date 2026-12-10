"""
kenforma.drawing.view.assembly
===============================
``AssemblyView`` — an orthographic projection of a *solved assembly*
rather than of one part.

Phase D6's first piece, per ``docs/phase-d6-assembly-drawing-design.md``
§3. The design section is the argument; this is what it proposed.

What is actually new here
-------------------------
Not the projection. ``OrthographicView`` already turns a look direction
into hidden-line data, and everything built on top of it — ``endpoint``,
``circle``, ``face``, ``to_sheet``, every annotation — reads that data
and nothing else. So an assembly view is an ``OrthographicView`` that
computes its data differently, and the rest of the drawing layer does
not have to know.

Two things genuinely are new.

**One HLR pass over every instance, each at its own pose.** Each
instance's part is evaluated to a compound (its own TShape), moved by
the instance's 4×4 transform, and added to one compound that HLR sees
whole — so an instance hidden behind another is hidden, which is the
entire reason an assembly drawing is not a stack of part drawings.

**A face index per instance, not per part.** ``HiddenLineData``'s
binding maps are keyed by ``NamedFace``, and
``examples/starfighter.kenforma`` inserts one wing file **four times**:
four instances presenting the *same* ``NamedFace`` objects, in four
different places. Keyed by the face, the fourth wing's root pad would
overwrite the first three and three of the four wings would silently
lose every anchor. ``InstanceFace`` is the key instead — the face
qualified by the instance name, spelled ``'<instance>:<face>'``, which
is how ``tests/test_geometry_hash.py``'s pinned table already spells an
instance.

Units
-----
``FeatureEvaluator`` produces compounds in **millimetres**;
``PartInstance.transform`` is in **SI metres**, like everything else the
kernel's solver touches. The translation is scaled on the way in. Getting
that wrong puts an assembly a thousand times too far apart, which is at
least an obvious failure — unlike most unit errors.

What this does not do yet
-------------------------
BOM, balloons, and the assembly geometry hash — §4 and §5 of the design
section, and separate work. This is the view they will hang off.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from kenforma.drawing.view._hidden_line import (
    EDGE_SAMPLES,
    HLRError,
    HLRUnavailableError,
    HiddenLineData,
    _extract_and_bind,
    _faces_only_compound,
    _index_faces,
    _occ_available,
    _run_hlr,
)
from kenforma.drawing.view.orthographic import OrthographicView

if TYPE_CHECKING:
    from kenforma.assembly import Assembly, PartInstance


#: Separator between an instance's name and a face's identifier.
#: ``tests/test_geometry_hash.py``'s ``EXAMPLE_HASHES`` already uses it
#: for the same purpose, so an assembly's faces and its hashes read the
#: same way.
INSTANCE_SEPARATOR = ':'


@dataclass(frozen=True)
class InstanceFace:
    """A ``NamedFace``, qualified by the instance it belongs to.

    The key ``HiddenLineData``'s maps use in an assembly view, and the
    thing an annotation anchors on. Frozen and hashable for the same
    reason ``NamedFace`` is: it is a dictionary key whose identity is
    its name, not its address.

    It forwards ``edges`` — the D5.3 NamedEdge fallback path — through
    :class:`InstanceEdge`, so an edge-on face in an assembly resolves at
    the instance's pose rather than at its part's origin. Without that
    the fallback would return a point from the part's own coordinate
    system and land the anchor wherever the assembly's origin happens to
    be, which is a wrong answer that looks like a right one.
    """

    instance: str
    face: object

    @property
    def identifier(self) -> str:
        return f'{self.instance}{INSTANCE_SEPARATOR}{self.face.identifier}'

    @property
    def edges(self) -> tuple:
        """The face's NamedEdges, each moved to the instance's pose."""
        return tuple(
            InstanceEdge(self.instance, edge, self.transform_mm)
            for edge in (getattr(self.face, 'edges', ()) or ())
        )

    #: The instance's 4×4 pose with its translation already in
    #: millimetres — see the module docstring. Carried on the face
    #: rather than looked up, so an InstanceFace is self-contained and a
    #: test can build one without an Assembly.
    transform_mm: object = field(default=None, compare=False)

    def __repr__(self) -> str:
        return f'InstanceFace({self.identifier!r})'


@dataclass(frozen=True)
class InstanceEdge:
    """A ``NamedEdge`` at an instance's pose.

    Only the three geometric properties ``_resolve_edge_point`` asks for
    are forwarded, each transformed. Everything else about the edge —
    its identifier, its parent face — belongs to the part and is left
    alone.
    """

    instance: str
    edge: object
    transform_mm: object = field(default=None, compare=False)

    @property
    def identifier(self) -> str:
        return f'{self.instance}{INSTANCE_SEPARATOR}{self.edge.identifier}'

    @property
    def start(self) -> tuple:
        return self._moved(self.edge.start)

    @property
    def end(self) -> tuple:
        return self._moved(self.edge.end)

    @property
    def midpoint(self) -> tuple:
        return self._moved(self.edge.midpoint)

    def _moved(self, point: tuple) -> tuple:
        if self.transform_mm is None:
            return tuple(point)
        m = self.transform_mm
        x, y, z = point
        return (
            m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
            m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
            m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
        )

    def __repr__(self) -> str:
        return f'InstanceEdge({self.identifier!r})'


def drawing_instance_pose_mm(
    instance,
    *,
    exploded: bool = False,
    explode_view: Optional[str] = None,
) -> list:
    """Instance 4×4 for HLR and ``named_face``, translation in mm.

    Solved by default so a dimension never measures an exploded gap.
    Exploded HLR is ``exploded=True`` or ``explode_view=`` only.
    """
    from kenforma.assembly.explode import instance_export_transform

    return transform_in_mm(instance_export_transform(
        instance, exploded=exploded, explode_view=explode_view,
    ))


def transform_in_mm(transform) -> list:
    """An instance's 4×4 pose with its translation converted to mm.

    The rotation block is dimensionless and passes through; only the
    translation column is scaled. See the module docstring on units.
    """
    return [
        [float(transform[r][0]), float(transform[r][1]),
         float(transform[r][2]),
         float(transform[r][3]) * 1000.0 if r < 3 else float(transform[r][3])]
        for r in range(4)
    ]


def _gp_trsf(transform_mm):
    """A ``gp_Trsf`` from a 4×4 whose translation is already in mm."""
    from OCC.Core.gp import gp_Trsf

    trsf = gp_Trsf()
    m = transform_mm
    trsf.SetValues(
        m[0][0], m[0][1], m[0][2], m[0][3],
        m[1][0], m[1][1], m[1][2], m[1][3],
        m[2][0], m[2][1], m[2][2], m[2][3],
    )
    return trsf


def _moved_face(xform, occ_face):
    """The transformed counterpart of ``occ_face``, or None.

    ``Modified`` returns a list — one entry for a deep-copied move.
    A located instance shares the TShape, so that list is empty and
    ``face.Moved`` is the counterpart. None rather than a guess when
    both fail: an unbound face costs a symbolic anchor, and a wrong
    one costs a dimension pointing at another part.
    """
    from kenforma.geometry.located import counterpart_face

    return counterpart_face(xform, occ_face)


def _project_assembly_backend():
    """OCC + locate + evaluator ``project_assembly`` uses.

    Isolated so a test can stub the backend and still execute the
    ``drawing_instance_pose_mm`` HLR placement line.
    """
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    from kenforma.export.step import FeatureEvaluator
    from kenforma.geometry.located import locate

    return BRep_Builder, TopoDS_Compound, locate, FeatureEvaluator


def project_assembly(assembly: 'Assembly', look_dir: tuple, *,
                     edge_samples: int = EDGE_SAMPLES,
                     exploded: bool = False,
                     explode_view: Optional[str] = None) -> HiddenLineData:
    """Project every instance of ``assembly`` along ``look_dir``.

    One HLR pass over the union, so occlusion between instances is real;
    one face index per instance, so four copies of one part file do not
    overwrite each other's bindings.

    Each instance is evaluated on its own, then located
    (``copy=False``). That is not one TShape per unique part: two
    instances of the same part file are two evaluations.

    Instances whose part failed to resolve are skipped rather than
    raising: the runner already recorded that failure as an error on the
    run, and a drawing that refuses to render because one of thirteen
    parts is missing tells you less than one that draws the twelve.

    Placements are the mate-solved poses. Pass ``exploded=True`` or
    ``explode_view=`` for exploded HLR; dimensions stay on the solved
    path unless the view opts in.
    """
    if not _occ_available():
        raise HLRUnavailableError(
            'pythonocc-core is required for HLR projection.\n'
            'Install with: conda install -c conda-forge pythonocc-core'
        )

    BRep_Builder, TopoDS_Compound, locate, FeatureEvaluator = (
        _project_assembly_backend()
    )

    builder = BRep_Builder()
    whole = TopoDS_Compound()
    builder.MakeCompound(whole)

    face_pairs: list = []
    assignments: dict = {}
    placed = 0

    for instance in assembly.instances:
        part = getattr(instance, 'part', None)
        if part is None:
            continue
        try:
            compound, _shapes = FeatureEvaluator(part).evaluate()
        except Exception as exc:
            raise HLRError(
                f'Feature evaluation failed for instance '
                f'{instance.name!r} (part {getattr(part, "name", "?")!r}): '
                f'{exc}'
            ) from exc

        pose = drawing_instance_pose_mm(
            instance, exploded=exploded, explode_view=explode_view,
        )
        xform = locate(compound, _gp_trsf(pose), copy=False)
        builder.Add(whole, xform.shape)
        placed += 1

        # The index is built on the part's OWN compound and the result
        # is then carried forward through the transform, rather than
        # built on the moved one.
        #
        # That order is not a preference. ``_index_faces`` binds by
        # attribute matching: it derives each NamedFace's expected
        # surface kind, position and axis from the feature tree, which
        # is in the part's local frame, and compares them against the
        # OCC faces it is given. Hand it a moved compound and every
        # position disagrees, so nothing binds. Measured on the
        # starfighter: with the index built on the moved compound, the
        # hull — the one instance at identity — bound 28 faces and the
        # other twelve instances bound none at all, silently.
        #
        # ``Modified`` is the map from a local face to its moved
        # counterpart when the TShape changed. A located instance
        # (copy=False) leaves Modified empty; ``face.Moved`` is
        # the fallback. Either way the two frames meet.
        pairs, local_assignments = _index_faces(part, compound, posed=True)
        for occ_face, named_face in pairs:
            if named_face is None:
                continue
            moved_face = _moved_face(xform, occ_face)
            if moved_face is None:
                # No counterpart: better an unbound face than a binding
                # to geometry somewhere else in the assembly.
                continue
            face_pairs.append(
                (moved_face, InstanceFace(instance.name, named_face, pose)))
        for named_face, winners in local_assignments.items():
            moved = tuple(
                face for face in (
                    _moved_face(xform, occ_face) for occ_face in winners
                ) if face is not None
            )
            if moved:
                assignments[InstanceFace(instance.name, named_face, pose)] = (
                    moved
                )

    if placed == 0:
        raise HLRError(
            f'Assembly {getattr(assembly, "name", "?")!r} has no instance '
            f'with a resolved part, so there is nothing to project.'
        )

    # Face pairs already come from each part's own compound (above).
    # HLR sees only solids / free shells / free faces so an imported
    # instance's construction wireframe does not inflate the view.
    hlr_to_shape, projector = _run_hlr(
        _faces_only_compound(whole), look_dir)
    return _extract_and_bind(
        hlr_to_shape,
        face_pairs=face_pairs,
        projector=projector,
        edge_samples=edge_samples,
        look_dir=look_dir,
        assignments=assignments,
    )


def _explode_hlr_stamp(assembly) -> tuple:
    clock = getattr(assembly, '_visibility_clock', None)
    return (
        getattr(assembly, '_active_explode', None),
        int(getattr(clock, 'generation', 0)) if clock is not None else 0,
        int(getattr(assembly, '_explode_generation', 0)),
    )


@dataclass
class AssemblyView(OrthographicView):
    """An orthographic view of a solved assembly.

    Constructed like ``OrthographicView`` but with ``assembly=`` in
    place of ``part=``::

        view = d.view(AssemblyView(assembly, projection='front',
                                   pos=(250, 200)))
        d.annotate(LinearDimension(
            from_ = view.endpoint(view.named_face('wing_0', 'WingRoot')
                                  .edges[2], at='midpoint'),
            ...))

    Everything inherited works unchanged, because everything inherited
    reads ``hidden_line_data()`` and this overrides exactly that.

    ``named_face`` and HLR use the solved poses. Set ``exploded=True``
    (active view) or ``explode_view=`` for exploded HLR. Dimensions
    on the default view never measure an exploded gap.
    """

    assembly: Optional['Assembly'] = None
    exploded: bool = False
    explode_view: Optional[str] = None

    def __post_init__(self):
        if self.assembly is None:
            raise ValueError(
                'AssemblyView requires an assembly. Construct with: '
                'AssemblyView(assembly, projection=..., pos=...). '
                'For a single part, use OrthographicView.'
            )
        # The part-shaped half of the base class is deliberately unused:
        # an assembly view has n parts and no one of them is "the" part.
        # Skipping the base __post_init__'s part check rather than
        # inventing a representative, and repeating its other two
        # validations so a bad projection name still fails at
        # construction.
        from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS

        self._normalise_scale()

        if self.look_dir is None and self.projection not in PROJECTION_DIRECTIONS:
            raise ValueError(
                f'AssemblyView projection must be one of '
                f'{sorted(PROJECTION_DIRECTIONS)}, got {self.projection!r}. '
                f'Or pass look_dir=(x, y, z) for a custom direction.'
            )
        self.pos = tuple(self.pos)

    def hidden_line_data(self) -> HiddenLineData:
        """The whole assembly, projected once. Cached like the base.

        An ``exploded=True`` view drops the cache when apply/clear,
        an active-view ``.step``, or ``solve()`` bumps the explode
        generation, so HLR does not keep a stale gap. #3455 merge
        keeps this stamp check and stores through
        ``_store_projected(project_assembly(..., exploded=, explode_view=))``.
        """
        if self.exploded:
            stamp = _explode_hlr_stamp(self.assembly)
            if stamp != getattr(self, '_explode_hlr_stamp', None):
                self._hidden_line_data = None
                self._explode_hlr_stamp = stamp
        if self._hidden_line_data is None:
            self._store_projected(project_assembly(
                self.assembly,
                self.effective_look_dir,
                exploded=self.exploded,
                explode_view=self.explode_view,
            ))
        return self._hidden_line_data

    # ── Addressing a face through an instance ────────────────────────────────

    def named_face(self, instance, name: str) -> InstanceFace:
        """The anchor for ``name`` on ``instance``.

        ``instance`` may be a ``PartInstance`` or its name. A name is
        resolved against the assembly, so a typo fails here rather than
        as an unbound anchor at render time.

        This lives on the view rather than on ``PartInstance`` — the
        design section proposed ``inst.named_face(...)`` as the nicer
        surface, and ``kenforma/assembly/`` is the kernel seat's. Raised
        there rather than reached for; this works today either way.
        """
        inst = self._resolve_instance(instance)
        if inst.part is None:
            raise ValueError(
                f'Instance {inst.name!r} has no resolved part, so it has '
                f'no named faces. The run that built this assembly will '
                f'have recorded why.'
            )
        return InstanceFace(
            inst.name,
            inst.part.named_face(name),
            drawing_instance_pose_mm(
                inst,
                exploded=self.exploded,
                explode_view=self.explode_view,
            ),
        )

    def _resolve_instance(self, instance) -> 'PartInstance':
        if not isinstance(instance, str):
            return instance
        for candidate in self.assembly.instances:
            if candidate.name == instance:
                return candidate
        known = ', '.join(sorted(i.name for i in self.assembly.instances))
        raise KeyError(
            f'No instance named {instance!r} in assembly '
            f'{getattr(self.assembly, "name", "?")!r}. Known: {known}'
        )
