"""
kenforma.assembly.subassembly
=============================
Nested assembly insert: ``Assembly.insert_assembly`` and
``SubassemblyInstance``.

Rigid (default)
    Child poses are frozen relative to the subassembly frame. The
    parent solve sees one 6-DOF body. Nested children compose
    ``T_parent @ T_child @ local``. A parent mate that tries to
    drive two children of the same rigid subassembly is a
    ``SUBASSEMBLY_RIGID`` conflict and is ignored.

Flexible
    Child instances and child mates join the parent solve, recursively
    for nested inserts. Parent mates may reference child faces.
    Toggling ``flexible`` re-solves and is one undo step.

No UI tree, drawing/BOM rows, nested STEP, or in-context edit.
Assembly configurations (#3556) are untouched.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import importlib
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Optional

import numpy as np
import pint

if TYPE_CHECKING:
    from kenforma.assembly import Assembly, MateConstraint, PartInstance


SUBASSEMBLY_RIGID = 'SUBASSEMBLY_RIGID'

# Carries the visited path *stack* through KenformaRunner into a
# nested insert_assembly call. Callers pass ``_visited`` explicitly;
# this is only the hop across execute_kenforma_source.
_VISITED: ContextVar[tuple] = ContextVar(
    'kenforma_insert_assembly_visited', default=(),
)

# Nested names are ``A.B.C``. A user-supplied insert name must not
# contain the separator, or ``a.b`` + child ``c`` aliases ``a`` + ``b.c``.
_NAME_SEP = '.'


class SubassemblyRigidConflict(ValueError):
    """A parent mate tried to drive a rigid subassembly's internals."""

    code = SUBASSEMBLY_RIGID


class SubassemblyLoadError(RuntimeError):
    """A child assembly file was missing, broken, or not an assembly."""


class SubassemblyInstance:
    """An inserted child ``Assembly`` placed in a parent assembly.

    ``transform`` is the subassembly frame in the parent. Rigid
    descendants stay at ``transform @ local``. Flexible children keep
    their world poses and solve with the parent.
    """

    def __init__(
        self,
        name: str,
        source_path: Path,
        assembly: 'Assembly',
        parent: Optional['Assembly'] = None,
        *,
        flexible: bool = False,
    ):
        self.name = name
        self.source_path = Path(source_path)
        self.assembly = assembly
        self._parent = parent
        self._flexible = bool(flexible)
        self.transform = np.eye(4, dtype=np.float64)
        self._local_poses: dict[str, np.ndarray] = {}
        self._subassembly_local_name = name
        self._units = getattr(assembly, '_units', None)
        self.suppressed = False
        self._follows_host = None
        self._capture_local_poses()

    # ── Public surface ────────────────────────────────────────────────────────

    @property
    def flexible(self) -> bool:
        """True when child mates join the parent solve."""
        return self._flexible

    @flexible.setter
    def flexible(self, value: bool) -> None:
        self.set_flexible(value)

    def set_flexible(self, value: bool) -> 'SubassemblyInstance':
        """Set rigidity and re-solve as one undo step."""
        value = bool(value)
        if value == self._flexible:
            return self
        host = _undo_host(self)
        if host is not None:
            push = getattr(host, '_maybe_push_config_undo', None)
            if callable(push):
                push()
        if not value:
            self._capture_local_poses()
        self._flexible = value
        if host is not None:
            host.solve()
        elif self._parent is not None:
            self._parent.solve()
        if not value:
            self._capture_local_poses()
            apply_one_rigid(self)
        return self

    def instance(self, name: str) -> 'PartInstance':
        """Child part by local, relative, or qualified name."""
        if self.assembly is None:
            raise KeyError(name)
        hits = []
        for inst in iter_leaf_instances(self.assembly):
            local = getattr(inst, '_subassembly_local_name', inst.name)
            relative = inst.name
            prefix = self.name + '.'
            if relative.startswith(prefix):
                relative = relative[len(prefix):]
            if name in (inst.name, local, relative, f'{self.name}.{local}'):
                hits.append(inst)
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            shown = ', '.join(sorted({i.name for i in hits}))
            raise KeyError(
                f"Subassembly {self.name!r} instance {name!r} is "
                f"ambiguous: {shown}."
            )
        known = ', '.join(
            getattr(i, '_subassembly_local_name', i.name)
            for i in iter_leaf_instances(self.assembly)
        ) or '(none)'
        raise KeyError(
            f"Subassembly {self.name!r} has no instance {name!r}. "
            f"Children: {known}."
        )

    def subassembly(self, name: str) -> 'SubassemblyInstance':
        """Nested insert by local or qualified name."""
        if self.assembly is None:
            raise KeyError(name)
        hits = []
        for nested in iter_subassemblies(self.assembly):
            local = getattr(nested, '_subassembly_local_name', nested.name)
            if name in (nested.name, local):
                hits.append(nested)
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            shown = ', '.join(sorted({n.name for n in hits}))
            raise KeyError(
                f"Subassembly {self.name!r} nested insert {name!r} is "
                f"ambiguous: {shown}."
            )
        raise KeyError(
            f"Subassembly {self.name!r} has no nested insert {name!r}."
        )

    def __getitem__(self, name: str) -> 'PartInstance':
        return self.instance(name)

    def face(self, instance_name: str, face_name: str, **kwargs):
        """``sub.face('slider', '+X')`` — parent mates bind child faces."""
        return self.instance(instance_name).face(face_name, **kwargs)

    def axis(self, *args, **kwargs):
        if len(args) == 2:
            return self.instance(args[0]).axis(args[1], **kwargs)
        if len(args) == 1 and args[0] in ('X', 'Y', 'Z'):
            from kenforma.assembly import AxisRef
            direction = {
                'X': np.array([1., 0., 0.]),
                'Y': np.array([0., 1., 0.]),
                'Z': np.array([0., 0., 1.]),
            }[args[0]]
            return AxisRef(
                instance=self,
                name=args[0],
                direction_local=direction,
            )
        raise TypeError(
            "SubassemblyInstance.axis() takes a child name and axis "
            "(axis('slider', 'X')) or a canonical axis (axis('Z'))."
        )

    def to_dict(self) -> dict:
        """Public dump: name, source, flexible, transform, nested inserts.

        ``source`` is relative to the parent assembly directory (posix),
        the same form the geometry hash uses.
        """
        from kenforma.geometry.assembly_hashing import relative_assembly_source

        nested = []
        if self.assembly is not None:
            nested = [child.to_dict() for child in self.assembly.subassemblies]
        local = getattr(self, '_subassembly_local_name', None) or self.name
        if _NAME_SEP in local:
            raise ValueError(
                f"Assembly.insert_assembly name {local!r} must not contain "
                f"{_NAME_SEP!r}; nested instances are qualified as A.B.C."
            )
        return {
            'name': self.name,
            'local_name': local,
            'source': relative_assembly_source(self.source_path, self._parent),
            'flexible': bool(self._flexible),
            'transform': self.transform.tolist(),
            'subassemblies': nested,
        }

    # ── Placement ─────────────────────────────────────────────────────────────

    def fixed(self) -> 'SubassemblyInstance':
        """Park at the parent origin and ground the insert.

        ``PartInstance.fixed`` only parks; a subassembly that the
        parent solve can move also records a FIXED mate so the 6-DOF
        body stays put. ``Assembly.mate_fixed`` reuses that mate.
        """
        self.set_transform(np.eye(4, dtype=np.float64))
        parent = self._parent
        if parent is None:
            return self
        from kenforma.assembly import AxisRef, MateConstraint, MateType

        for mate in getattr(parent, 'mates', ()) or ():
            if getattr(mate, 'kind', None) != MateType.FIXED:
                continue
            entity = getattr(mate, 'entity_a', None)
            if getattr(entity, 'instance', None) is self:
                return self
        parent._record_mate(MateConstraint(
            kind=MateType.FIXED,
            entity_a=AxisRef(
                instance=self,
                name='Z',
                direction_local=np.array([0.0, 0.0, 1.0]),
            ),
            name=self.name,
        ))
        return self

    def set_transform(self, T: np.ndarray) -> 'SubassemblyInstance':
        T = np.asarray(T, dtype=np.float64)
        if T.shape != (4, 4):
            raise ValueError(f"Transform must be (4,4), got {T.shape}")
        try:
            delta = T @ np.linalg.inv(self.transform)
        except np.linalg.LinAlgError:
            delta = T
            self.transform = np.eye(4, dtype=np.float64)
        return self._left_multiply(delta)

    def translate(self, x, y=None, z=None) -> 'SubassemblyInstance':
        """Translate the subassembly; every descendant takes the same delta."""
        from kenforma.units import meter as _m

        if y is None and z is None:
            if not isinstance(x, pint.Quantity):
                raise TypeError(
                    "SubassemblyInstance.translate(vec) requires a length "
                    "Quantity (e.g. (1, 2, 3) * mm)."
                )
            mag = x.magnitude
            unit = x.units
            t_si = np.array([
                float((float(mag[i]) * unit).to(_m).magnitude)
                for i in range(3)
            ])
        else:
            def _to_si(v, _name):
                if not isinstance(v, pint.Quantity):
                    raise TypeError(
                        f"SubassemblyInstance.translate({_name}=...) "
                        f"requires a length Quantity (e.g. 10.0 * mm), "
                        f"got {type(v).__name__}."
                    )
                return float(v.to(_m).magnitude)
            t_si = np.array(
                [_to_si(x, 'x'), _to_si(y, 'y'), _to_si(z, 'z')],
                dtype=float,
            )
        delta = np.eye(4, dtype=np.float64)
        delta[:3, 3] = t_si
        return self._left_multiply(delta)

    def set_pose(self, tx, ty, tz, rx=None, ry=None, rz=None) -> 'SubassemblyInstance':
        from kenforma.assembly import _rot_x, _rot_y, _rot_z
        from kenforma.units import meter as _m, radian as _rad

        def _len_to_si(v, name):
            if not isinstance(v, pint.Quantity):
                raise TypeError(
                    f"SubassemblyInstance.set_pose({name}=...) requires "
                    f"a length Quantity (e.g. 10.0 * mm), got "
                    f"{type(v).__name__}."
                )
            return float(v.to(_m).magnitude)

        t_si = np.array([
            _len_to_si(tx, 'tx'), _len_to_si(ty, 'ty'), _len_to_si(tz, 'tz'),
        ])
        zero = 0.0 * _rad

        def _ang(v, name):
            from kenforma.assembly import _angle_to_radians
            return _angle_to_radians(
                zero if v is None else v,
                _method=f'SubassemblyInstance.set_pose({name})',
            )

        R = _rot_x(_ang(rx, 'rx')) @ _rot_y(_ang(ry, 'ry')) @ _rot_z(_ang(rz, 'rz'))
        T = np.eye(4, dtype=np.float64)
        T[:3, :3] = R
        T[:3, 3] = t_si
        return self.set_transform(T)

    def _left_multiply(self, T: np.ndarray) -> 'SubassemblyInstance':
        self.transform = T @ self.transform
        if self.assembly is None:
            return self
        for inst in self.assembly.instances:
            inst.transform = T @ inst.transform
        for nested in self.assembly.subassemblies:
            nested._left_multiply(T)
        return self

    def _capture_local_poses(self) -> None:
        if self.assembly is None:
            self._local_poses = {}
            return
        try:
            inv = np.linalg.inv(self.transform)
        except np.linalg.LinAlgError:
            inv = np.eye(4, dtype=np.float64)
        poses = {
            inst.name: inv @ inst.transform
            for inst in iter_leaf_instances(self.assembly)
        }
        for nested in iter_subassemblies(self.assembly):
            poses[f'sub:{nested.name}'] = inv @ nested.transform
        self._local_poses = poses

    def __repr__(self) -> str:
        mode = 'flexible' if self._flexible else 'rigid'
        n = 0 if self.assembly is None else self.assembly.n_instances
        return f"SubassemblyInstance({self.name!r}, {mode}, children={n})"


def iter_leaf_instances(assembly: 'Assembly'):
    """Direct parts plus every nested subassembly's parts.

    Same walk as ``iter_world_leaves(..., include_suppressed=True)``.
    """
    yield from iter_world_leaves(assembly, include_suppressed=True)


def iter_world_leaves(assembly, *, include_suppressed: bool = False):
    """Part instances at every depth, for export and classification.

    Direct instances first, then each nested subassembly's leaves,
    depth-first. Leaf transforms are already world (the parent solve
    writes ``T_sub @ local`` into each leaf), so callers place them
    as they place direct instances. A suppressed subassembly and all
    of its descendants are skipped unless ``include_suppressed``;
    suppressed leaf parts are always yielded, and callers filter
    them as they do direct instances.
    """
    yield from getattr(assembly, 'instances', ()) or ()
    for nested in getattr(assembly, 'subassemblies', ()) or ():
        if not include_suppressed and bool(
                getattr(nested, 'suppressed', False)):
            continue
        child = getattr(nested, 'assembly', None)
        if child is not None:
            yield from iter_world_leaves(
                child, include_suppressed=include_suppressed)


def iter_subassemblies(assembly: 'Assembly'):
    """Nested inserts, depth-first, including grandchildren.

    Suppressed inserts are yielded; callers that export skip them.
    Classification reads every nested file header through this walk.
    """
    for nested in getattr(assembly, 'subassemblies', ()) or ():
        yield nested
        child = getattr(nested, 'assembly', None)
        if child is not None:
            yield from iter_subassemblies(child)


def flattened_names(assembly: 'Assembly') -> set[str]:
    """Every live part and sub name, including qualified descendants."""
    names = {i.name for i in getattr(assembly, '_instances', ()) or ()}
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        names.add(sub.name)
        if sub.assembly is not None:
            names.update(flattened_names(sub.assembly))
            names.update(
                inst.name for inst in iter_leaf_instances(sub.assembly)
            )
    return names


def name_taken(assembly: 'Assembly', name: str) -> bool:
    return name in flattened_names(assembly)


def _undo_host(sub: SubassemblyInstance):
    """Outermost assembly that should record undo for this insert."""
    host = getattr(sub, '_parent', None)
    seen: set[int] = set()
    while host is not None and id(host) not in seen:
        seen.add(id(host))
        outer = getattr(host, '_host_assembly', None)
        if outer is None:
            return host
        host = outer
    return getattr(sub, '_parent', None)


def insert_assembly(
    assembly: 'Assembly',
    source,
    name: Optional[str] = None,
    *,
    flexible: bool = False,
    _record_undo: bool = True,
    _visited: Optional[set] = None,
    _attach: bool = True,
) -> SubassemblyInstance:
    """Load a child assembly file and place it in ``assembly``.

    Undo drops the insert and does not touch parent mates. Redo
    is atomic: it re-reads the child from disk and resolves every
    parent mate's part, face, and axis against that tree without
    changing the post-undo assembly. If any name is missing or a
    face/axis cannot be refreshed, it raises
    :class:`SubassemblyLoadError` and leaves the assembly as undo
    left it. Only then does it insert and rebind.
    """
    if not isinstance(source, (str, Path)):
        raise TypeError(
            f"Assembly.insert_assembly(path=...) takes a path, got "
            f"{type(source).__name__}."
        )
    path = (assembly._base / source).resolve()
    if not path.exists():
        raise SubassemblyLoadError(
            f"Assembly.insert_assembly: {path} does not exist."
        )

    if name is None:
        count = sum(
            1 for s in getattr(assembly, '_subassemblies', ()) or ()
            if Path(s.source_path).stem == path.stem
        )
        name = f'{path.stem}_{count + 1}'
    if _NAME_SEP in name:
        raise ValueError(
            f"Assembly.insert_assembly name {name!r} must not contain "
            f"{_NAME_SEP!r}; nested instances are qualified as A.B.C."
        )
    if name_taken(assembly, name):
        raise ValueError(f"Instance '{name}' already exists in assembly.")
    refuse = getattr(assembly, '_refuse_reserved_config_name', None)
    if callable(refuse):
        refuse(name)

    stack = list(_visited if _visited is not None else _VISITED.get())
    key = str(path)
    if key in stack:
        loop = ' → '.join(Path(p).name for p in (*stack, key))
        raise SubassemblyLoadError(
            f"Assembly.insert_assembly({path.name!r}) is a cycle: {loop}."
        )
    stack.append(key)
    token = _VISITED.set(tuple(stack))
    try:
        child = _run_child_assembly(assembly, path)
    finally:
        _VISITED.reset(token)

    sub = SubassemblyInstance(
        name=name,
        source_path=path,
        assembly=child,
        parent=assembly,
        flexible=flexible,
    )
    if child is not None:
        child._host_assembly = assembly
    _qualify_child_names(sub)
    _refuse_qualified_collisions(assembly, sub)
    if _record_undo:
        push = getattr(assembly, '_maybe_push_config_undo', None)
        if callable(push):
            push()
    sub._capture_local_poses()
    if _attach:
        if not getattr(assembly, '_subassemblies', None):
            assembly._subassemblies = []
        assembly._subassemblies.append(sub)
    return sub


def _is_protected_module(name: str, mod) -> bool:
    """True for stdlib, builtin, site-packages, and Kenforma modules."""
    top = name.split('.', 1)[0]
    if top == 'kenforma' or top in sys.builtin_module_names:
        return True
    if top in getattr(sys, 'stdlib_module_names', ()):
        return True
    mod_file = getattr(mod, '__file__', None)
    if not mod_file:
        return True
    try:
        resolved = str(Path(mod_file).resolve())
    except OSError:
        return False
    if 'site-packages' in resolved or 'dist-packages' in resolved:
        return True
    for prefix in (sys.prefix, sys.base_prefix):
        if prefix:
            try:
                p = str(Path(prefix).resolve())
                if resolved.startswith(p + '/') or resolved == p:
                    return True
            except OSError:
                pass
    try:
        kf_root = str(Path(__file__).resolve().parent.parent.parent)
        if resolved.startswith(kf_root + '/kenforma/'):
            return True
    except OSError:
        pass
    return False


def _local_module_stems(project_dir: Path) -> set[str]:
    """Top-level Python module/package names directly inside ``project_dir``."""
    stems: set[str] = set()
    try:
        entries = list(project_dir.iterdir())
    except OSError:
        return stems
    for entry in entries:
        if entry.is_file() and entry.suffix == '.py':
            stem = entry.stem
            if stem.isidentifier() and stem != 'kenforma':
                stems.add(stem)
        elif entry.is_dir() and entry.name.isidentifier():
            if entry.name not in ('kenforma', '__pycache__'):
                stems.add(entry.name)
    return stems


@contextmanager
def _isolated_project_imports(project_dir: Path):
    """Isolate ``sys.path`` and project-local ``sys.modules`` per subassembly.

    Prevents two inserted subassembly projects that share flat module names
    (such as ``model.py`` or ``geometry.py``) from reusing each other's
    cached ``sys.modules`` entries (#4808).
    """
    root = Path(project_dir).resolve()
    root_str = str(root)
    saved_path = list(sys.path)
    local_stems = _local_module_stems(root)

    stashed: dict[str, object] = {}
    for mod_name in list(sys.modules):
        top = mod_name.split('.', 1)[0]
        if top in local_stems and not _is_protected_module(mod_name, sys.modules[mod_name]):
            stashed[mod_name] = sys.modules.pop(mod_name)

    pre_keys = set(sys.modules)
    sys.path[:] = [root_str] + [p for p in saved_path if p != root_str]
    importlib.invalidate_caches()
    try:
        yield
    finally:
        sys.path[:] = saved_path
        for mod_name in list(sys.modules):
            if mod_name not in pre_keys:
                mod = sys.modules.get(mod_name)
                if not _is_protected_module(mod_name, mod):
                    sys.modules.pop(mod_name, None)
        for mod_name, mod in stashed.items():
            sys.modules[mod_name] = mod
        importlib.invalidate_caches()


def _run_child_assembly(parent: 'Assembly', path: Path):
    from kenforma.assembly._assembly_disk_cache import (
        load_assembly_snapshot,
        save_assembly_snapshot,
    )

    cached = load_assembly_snapshot(path)
    if cached is not None:
        child, cached_warnings = cached
        if cached_warnings:
            parent._warnings.append(f"{path.name}: {cached_warnings[0]}")
        return child

    from kenforma.runner import KenformaRunner

    runner = KenformaRunner(solve_assembly=True)
    try:
        with _isolated_project_imports(path.parent):
            result = runner.run(str(path))
    except Exception as exc:
        raise SubassemblyLoadError(
            f"Assembly.insert_assembly({path.name!r}) failed: {exc}"
        ) from exc

    errors = [str(e) for e in (result.errors or ()) if e]
    if errors:
        raise SubassemblyLoadError(
            f"Assembly.insert_assembly({path.name!r}) failed: "
            + '; '.join(errors)
        )
    child = result.assembly
    if child is None:
        what = 'a part' if result.part is not None else 'no assembly'
        raise SubassemblyLoadError(
            f"Assembly.insert_assembly({path.name!r}) expected an "
            f"assembly file, got {what}."
        )
    warnings = tuple(result.warnings or ())
    save_assembly_snapshot(path, child, warnings=warnings)
    if warnings:
        parent._warnings.append(f"{path.name}: {warnings[0]}")
    return child


def _local_stem(obj, prefix: Optional[str] = None) -> str:
    stored = getattr(obj, '_subassembly_local_name', None)
    if stored:
        return stored
    name = getattr(obj, 'name', '') or ''
    if prefix and name.startswith(f'{prefix}.'):
        return name[len(prefix) + 1:]
    return name


def _qualify_child_names(sub: SubassemblyInstance, prefix: Optional[str] = None) -> None:
    if sub.assembly is None:
        return
    prefix = prefix or sub.name
    for inst in sub.assembly.instances:
        local = _local_stem(inst, prefix)
        inst._subassembly_local_name = local
        inst._subassembly = sub
        inst.name = f'{prefix}.{local}'
    for nested in sub.assembly.subassemblies:
        local = _local_stem(nested, prefix)
        nested._subassembly_local_name = local
        nested.name = f'{prefix}.{local}'
        _qualify_child_names(nested, nested.name)
    sub._capture_local_poses()


def _refuse_qualified_collisions(parent: 'Assembly', sub: SubassemblyInstance) -> None:
    taken = flattened_names(parent)
    taken.discard(sub.name)
    new_names = {sub.name}
    if sub.assembly is not None:
        new_names.update(flattened_names(sub.assembly))
        new_names.update(
            inst.name for inst in iter_leaf_instances(sub.assembly)
        )
    clash = taken & new_names
    if clash:
        shown = ', '.join(sorted(clash)[:6])
        raise ValueError(
            f"Qualified name {shown} already exists in assembly."
        )


def apply_one_rigid(sub: SubassemblyInstance) -> None:
    """Write composed ``T_sub @ T_local`` onto every descendant.

    A rigid insert is one body: nested flexible flags do not thaw
    grandchildren. A flexible insert recurses so nested rigid
    children still freeze.
    """
    if sub.assembly is None:
        return
    if sub.flexible:
        for nested in sub.assembly.subassemblies:
            apply_one_rigid(nested)
        return
    T = sub.transform
    for inst in iter_leaf_instances(sub.assembly):
        local = sub._local_poses.get(inst.name)
        if local is not None:
            inst.transform = T @ local
    for nested in iter_subassemblies(sub.assembly):
        local = sub._local_poses.get(f'sub:{nested.name}')
        if local is not None:
            nested.transform = T @ local


def apply_rigid_child_poses(assembly: 'Assembly') -> None:
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        apply_one_rigid(sub)


def rigid_owner_map(assembly: 'Assembly', owner=None) -> dict[int, SubassemblyInstance]:
    """``id(leaf) → rigid SubassemblyInstance`` that owns it in this solve."""
    owners: dict[int, SubassemblyInstance] = {}
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        effective = owner if owner is not None else (
            None if getattr(sub, 'flexible', False) else sub
        )
        child = getattr(sub, 'assembly', None)
        if child is None:
            continue
        if effective is not None:
            for inst in iter_leaf_instances(child):
                owners[id(inst)] = effective
        else:
            owners.update(rigid_owner_map(child, owner=None))
    return owners


def collect_solve_instances(assembly: 'Assembly') -> list:
    """Product instances the parent solve may move.

    Rigid subs contribute themselves (6 DOF). Flexible inserts
    recurse, so a rigid grandchild is one body and a flexible
    grandchild contributes its parts.
    """
    from kenforma.assembly.configuration import instance_is_product

    insts = [i for i in assembly.instances if instance_is_product(i)]
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        if not instance_is_product(sub):
            continue
        if sub.flexible and sub.assembly is not None:
            insts.extend(collect_solve_instances(sub.assembly))
        else:
            insts.append(sub)
    return insts


def collect_solve_mates(assembly: 'Assembly'):
    """Product mates for the parent solve, plus flexible descendants.

    Same-rigid-sub parent mates are dropped and listed as conflicts,
    except a three-entity SYMMETRIC whose faces share an owner, and a
    PATH whose vertex and path share an owner: those rows are
    rewritten onto the rigid body so the solve cannot report
    CONVERGED while the mate is unsatisfied.
    Mates that touch one rigid child are rewritten onto that body.
    """
    from kenforma.assembly.configuration import mate_is_product

    owners = rigid_owner_map(assembly)
    mates: list = []
    conflicts: list[str] = []
    for mate in assembly.mates:
        if not mate_is_product(mate):
            continue
        rewritten, conflict = _adapt_parent_mate(mate, owners)
        if conflict:
            conflicts.append(conflict)
            continue
        if rewritten is not None:
            mates.append(rewritten)
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        if not sub.flexible or sub.assembly is None:
            continue
        child_mates, child_conflicts = collect_solve_mates(sub.assembly)
        mates.extend(child_mates)
        conflicts.extend(child_conflicts)
    return mates, conflicts


def collect_solve_graph(assembly: 'Assembly'):
    """``(instances, mates, conflicts)`` for ``solve_assembly``."""
    instances = collect_solve_instances(assembly)
    mates, conflicts = collect_solve_mates(assembly)
    return instances, mates, conflicts


def _adapt_parent_mate(mate: 'MateConstraint', owners: dict):
    from kenforma.assembly import MateConstraint, MateType

    ea, eb = getattr(mate, 'entity_a', None), getattr(mate, 'entity_b', None)
    ea2 = getattr(mate, 'entity_a2', None)
    eb2 = getattr(mate, 'entity_b2', None)
    ep = getattr(mate, 'entity_plane', None)
    sa = _owner_of(ea, owners)
    sb = _owner_of(eb, owners)
    sa2 = _owner_of(ea2, owners)
    sb2 = _owner_of(eb2, owners)
    sp = _owner_of(ep, owners)
    if sa is not None and sb is not None and sa is sb:
        # Two-entity mates internal to one rigid body cannot drive it.
        # SYMMETRIC is three-entity: if the plane is on another body the
        # row is a constraint between that body and this sub, and if the
        # plane is on this same sub the residual stays so the solve
        # cannot report CONVERGED while the mate is unsatisfied.
        # PATH is two-entity: dropping it would report CONVERGED with
        # n_constraints 0 while the point is still off the path. Keep
        # the row; the residual is invariant to the rigid pose, so an
        # unsatisfied path stays not-converged.
        kind = getattr(mate, 'kind', None)
        if kind not in (MateType.SYMMETRIC, MateType.PATH):
            return None, SUBASSEMBLY_RIGID
    if (sa is None and sb is None and sa2 is None and sb2 is None
            and sp is None):
        return mate, None
    adapted = MateConstraint(
        kind=mate.kind,
        entity_a=_adapt_owned(ea, sa),
        entity_b=_adapt_owned(eb, sb),
        offset_si=mate.offset_si,
        angle_rad=mate.angle_rad,
        radius_si=mate.radius_si,
        name=mate.name,
        suppressed=mate.suppressed,
        entity_a2=_adapt_owned(ea2, sa2),
        entity_b2=_adapt_owned(eb2, sb2),
        entity_plane=_adapt_owned(ep, sp),
        path_percent=getattr(mate, 'path_percent', None),
        path_distance_si=getattr(mate, 'path_distance_si', None),
        mech=getattr(mate, 'mech', None),
    )
    return adapted, None


def _adapt_owned(entity, owner):
    """Rewrite *entity* onto *owner*, or keep it when neither is missing."""
    if entity is None or owner is None:
        return entity
    return _rewrite_entity(entity, owner)


def _owner_of(entity, owners: dict) -> Optional[SubassemblyInstance]:
    inst = getattr(entity, 'instance', None) if entity is not None else None
    if inst is None:
        return None
    return owners.get(id(inst))


def _rewrite_entity(entity, sub: SubassemblyInstance):
    from kenforma.assembly import AxisRef, FaceRef, PathRef, VertexRef

    inst = getattr(entity, 'instance', None)
    if inst is None:
        return entity
    local = sub._local_poses.get(inst.name)
    if local is None:
        try:
            local = np.linalg.inv(sub.transform) @ inst.transform
        except np.linalg.LinAlgError:
            local = np.eye(4, dtype=np.float64)
    R = local[:3, :3]
    if isinstance(entity, FaceRef):
        point = (local @ np.append(entity.point_local, 1.0))[:3]
        normal = R @ entity.normal_local
        n = float(np.linalg.norm(normal))
        if n:
            normal = normal / n
        return FaceRef(
            instance=sub,
            name=entity.name,
            normal_local=np.asarray(normal, dtype=float),
            point_local=np.asarray(point, dtype=float),
        )
    if isinstance(entity, AxisRef):
        point = (local @ np.append(entity.point_local, 1.0))[:3]
        direction = R @ entity.direction_local
        n = float(np.linalg.norm(direction))
        if n:
            direction = direction / n
        return AxisRef(
            instance=sub,
            name=entity.name,
            direction_local=np.asarray(direction, dtype=float),
            point_local=np.asarray(point, dtype=float),
        )
    if isinstance(entity, VertexRef):
        point = (local @ np.append(entity.point_local, 1.0))[:3]
        return VertexRef(
            instance=sub,
            name=entity.name,
            point_local=np.asarray(point, dtype=float),
        )
    if isinstance(entity, PathRef):
        pts = np.asarray(entity.points_local, dtype=float)
        ones = np.ones((len(pts), 1))
        world = (local @ np.hstack([pts, ones]).T).T[:, :3]
        return PathRef(
            instance=sub,
            name=entity.name,
            points_local=np.asarray(world, dtype=float),
        )
    return entity


def snapshot_subassemblies(assembly: 'Assembly') -> dict:
    return {
        'subassemblies': [
            _snapshot_one(s)
            for s in getattr(assembly, '_subassemblies', ()) or ()
        ],
    }


def _saved_source(sub: SubassemblyInstance) -> str:
    from kenforma.geometry.assembly_hashing import relative_assembly_source

    source = getattr(sub, 'source_path', None)
    if not source:
        return ''
    return relative_assembly_source(source, getattr(sub, '_parent', None))


def _snapshot_one(sub: SubassemblyInstance) -> dict:
    child_T = {}
    nested = []
    if sub.assembly is not None:
        for inst in iter_leaf_instances(sub.assembly):
            child_T[inst.name] = np.array(inst.transform, copy=True)
        nested = [_snapshot_one(n) for n in sub.assembly.subassemblies]
    local = getattr(sub, '_subassembly_local_name', None) or sub.name
    return {
        'name': sub.name,
        'local_name': local,
        'source': _saved_source(sub),
        'flexible': bool(sub.flexible),
        'transform': np.array(sub.transform, copy=True),
        'local_poses': {
            key: np.array(val, copy=True)
            for key, val in sub._local_poses.items()
        },
        'child_transforms': child_T,
        'subassemblies': nested,
    }


def restore_subassemblies(assembly: 'Assembly', snapshot: dict) -> None:
    """Restore flags and poses; drop extras; recreate an undone insert.

    Undo is a no-op for parent mates. Redo is atomic: resolve every
    parent mate's part, face, and axis against the re-read child
    without changing the assembly; raise
    :class:`SubassemblyLoadError` (never a raw exception) and leave
    the post-undo state if any name is missing or a face/axis cannot
    be refreshed. Insert and rebind only after that pass succeeds.
    """
    if 'subassemblies' not in snapshot:
        return
    rows = snapshot.get('subassemblies') or []
    existing = {
        sub.name
        for sub in getattr(assembly, '_subassemblies', ()) or ()
    }
    pending = [
        rec for rec in rows
        if rec.get('name') and rec['name'] not in existing
    ]
    previews = []
    plan = []
    try:
        for rec in pending:
            preview = _preview_reinsert(assembly, rec)
            if preview is not None:
                previews.append(preview)
        if previews:
            plan = _collect_mate_rebinds(assembly, previews)
    except SubassemblyLoadError:
        raise
    except Exception as exc:
        raise SubassemblyLoadError(
            f"Assembly redo: child could not be re-read ({exc})."
        ) from exc
    preview_map = {preview.name: preview for preview in previews}
    reinserted = _restore_list(assembly, rows, preview_map)
    if reinserted:
        _apply_mate_rebinds(plan)


def _restore_list(
    assembly: 'Assembly',
    rows: list,
    preview_map: Optional[dict] = None,
) -> bool:
    existing = {
        sub.name: sub
        for sub in list(getattr(assembly, '_subassemblies', ()) or ())
    }
    kept = []
    reinserted = False
    for rec in rows:
        name = rec.get('name')
        if not name:
            continue
        sub = existing.pop(name, None)
        if sub is None:
            sub = (preview_map or {}).get(name)
            if sub is None:
                sub = _reinsert_from_snapshot(assembly, rec)
            if sub is None:
                continue
            reinserted = True
        kept.append(sub)
        if _restore_one(sub, rec, preview_map):
            reinserted = True
    assembly._subassemblies = kept
    return reinserted


def _insert_local_name(rec: dict) -> str:
    """Local insert name. A dotted name is refused, never truncated."""
    local = rec.get('local_name')
    if not local:
        local = rec.get('name') or ''
    if _NAME_SEP in str(local):
        raise ValueError(
            f"Assembly.insert_assembly name {local!r} must not contain "
            f"{_NAME_SEP!r}; nested instances are qualified as A.B.C."
        )
    return local


def _reinsert_from_snapshot(assembly: 'Assembly', rec: dict):
    """Re-run the child file from disk (redo of an undone insert)."""
    source = rec.get('source')
    if not source:
        return None
    local = _insert_local_name(rec)
    return insert_assembly(
        assembly,
        source,
        name=local,
        flexible=bool(rec.get('flexible', False)),
        _record_undo=False,
    )


def _preview_reinsert(assembly: 'Assembly', rec: dict):
    """Load the child without attaching it to the parent."""
    source = rec.get('source')
    if not source:
        return None
    local = _insert_local_name(rec)
    try:
        return insert_assembly(
            assembly,
            source,
            name=local,
            flexible=bool(rec.get('flexible', False)),
            _record_undo=False,
            _attach=False,
        )
    except SubassemblyLoadError:
        raise
    except Exception as exc:
        raise SubassemblyLoadError(
            f"Assembly redo: failed to re-read {source!r}: {exc}"
        ) from exc


def _restore_one(
    sub: SubassemblyInstance,
    rec: dict,
    preview_map: Optional[dict] = None,
) -> bool:
    sub._flexible = bool(rec.get('flexible', False))
    transform = rec.get('transform')
    if transform is not None:
        sub.transform = np.array(transform, copy=True)
    locals_ = rec.get('local_poses') or {}
    sub._local_poses = {
        key: np.array(val, copy=True) for key, val in locals_.items()
    }
    child_T = rec.get('child_transforms') or {}
    reinserted = False
    if sub.assembly is not None:
        for inst in iter_leaf_instances(sub.assembly):
            pose = child_T.get(inst.name)
            if pose is not None:
                inst.transform = np.array(pose, copy=True)
        reinserted = _restore_list(
            sub.assembly, rec.get('subassemblies') or [], preview_map,
        )
    return reinserted


def rebind_subassemblies(assembly: 'Assembly') -> None:
    """Re-attach ``_parent`` after pickle / deepcopy."""
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        sub._parent = assembly
        if sub.assembly is not None:
            sub.assembly._host_assembly = assembly
            rebind_subassemblies(sub.assembly)
            for inst in sub.assembly.instances:
                inst._subassembly = sub


def _preview_lookup(previews) -> dict:
    found = {}
    for sub in previews:
        found[sub.name] = sub
        child = getattr(sub, 'assembly', None)
        if child is None:
            continue
        for inst in iter_leaf_instances(child):
            found[inst.name] = inst
        for nested in iter_subassemblies(child):
            found[nested.name] = nested
    return found


def _collect_mate_rebinds(assembly: 'Assembly', previews) -> list:
    """Resolve every parent mate against the re-read child; mutate nothing."""
    lookup = _preview_lookup(previews)
    plan = []
    try:
        for mate in getattr(assembly, '_mates', ()) or ():
            for attr in ('entity_a', 'entity_b'):
                entity = getattr(mate, attr, None)
                if entity is None:
                    continue
                inst = getattr(entity, 'instance', None)
                name = getattr(inst, 'name', None)
                if not name:
                    continue
                live = resolve_named_instance(assembly, name)
                if live is None:
                    live = lookup.get(name)
                if live is None:
                    raise SubassemblyLoadError(
                        f"Assembly redo: mated part {name!r} is missing "
                        f"from the re-read child."
                    )
                frame = _live_entity_frame(entity, live)
                plan.append((entity, live, frame))
    except SubassemblyLoadError:
        raise
    except Exception as exc:
        raise SubassemblyLoadError(
            f"Assembly redo: parent mate could not be re-bound ({exc})."
        ) from exc
    return plan


def _apply_mate_rebinds(plan) -> None:
    for entity, live, frame in plan:
        entity.instance = live
        _apply_entity_frame(entity, frame)


def rebind_parent_mates(assembly: 'Assembly') -> None:
    """Re-point mate entities at live instances after a redo reinsert."""
    _apply_mate_rebinds(_collect_mate_rebinds(assembly, ()))


def _live_entity_frame(entity, live):
    """Fresh face or axis on ``live``. Raises :class:`SubassemblyLoadError`."""
    name = getattr(entity, 'name', '') or ''
    live_name = getattr(live, 'name', '?')
    try:
        if hasattr(entity, 'normal_local'):
            face_fn = getattr(live, 'face', None)
            if not callable(face_fn) or getattr(live, 'part', None) is None:
                raise SubassemblyLoadError(
                    f"Assembly redo: mated face {name!r} on {live_name!r} "
                    f"could not be refreshed."
                )
            return face_fn(name)
        if hasattr(entity, 'direction_local'):
            axis_fn = getattr(live, 'axis', None)
            if not callable(axis_fn):
                raise SubassemblyLoadError(
                    f"Assembly redo: mated axis {name!r} on {live_name!r} "
                    f"could not be refreshed."
                )
            return axis_fn(name)
    except SubassemblyLoadError:
        raise
    except Exception as exc:
        kind = 'face' if hasattr(entity, 'normal_local') else 'axis'
        raise SubassemblyLoadError(
            f"Assembly redo: mated {kind} {name!r} on {live_name!r} "
            f"could not be refreshed."
        ) from exc
    return None


def _apply_entity_frame(entity, frame) -> None:
    if frame is None:
        return
    if hasattr(entity, 'normal_local') and hasattr(frame, 'normal_local'):
        entity.normal_local = np.asarray(frame.normal_local, dtype=float).copy()
        entity.point_local = np.asarray(frame.point_local, dtype=float).copy()
        return
    if hasattr(entity, 'direction_local') and hasattr(frame, 'direction_local'):
        entity.direction_local = np.asarray(
            frame.direction_local, dtype=float,
        ).copy()
        entity.point_local = np.asarray(frame.point_local, dtype=float).copy()


def _refresh_entity_geometry(entity, live) -> None:
    """Replace stale face/axis vectors with the live part's frame."""
    _apply_entity_frame(entity, _live_entity_frame(entity, live))


def subassemblies_to_dict(assembly: 'Assembly') -> list:
    return [sub.to_dict() for sub in getattr(assembly, '_subassemblies', ()) or ()]


def assembly_from_dict(cls, payload, *, units=None, base_path=None):
    """Rebuild an Assembly from :meth:`Assembly.to_dict`.

    A missing ``subassemblies`` key is an old file: no inserts, rigid
    default. ``flexible`` defaults to ``False`` when omitted on a row.
    An unknown mate kind, a missing first or second part, or a face
    or axis missing its normal/direction or point raises
    :class:`SubassemblyLoadError` rather than skipping the row.
    """
    from kenforma.assembly.external import (
        load_assembly_external_references,
        require_assembly_min_reader,
    )
    require_assembly_min_reader(payload)
    name = payload.get('name', 'assembly')
    asm = cls(name=name, units=units, base_path=base_path)
    for rec in payload.get('instances') or []:
        source = rec.get('source')
        inst_name = rec.get('name')
        if not source or not inst_name:
            continue
        inst = asm.insert(source, name=inst_name)
        instance_id = rec.get('instance_id')
        if isinstance(instance_id, str) and instance_id:
            inst.instance_id = instance_id
        transform = rec.get('transform')
        if transform is not None:
            inst.set_transform(np.asarray(transform, dtype=float))
    for rec in payload.get('subassemblies') or []:
        _load_sub_row(asm, rec)
    _load_mates(asm, payload.get('mates') or [])
    load_assembly_external_references(asm, payload)
    return asm


def _load_sub_row(assembly: 'Assembly', rec: dict) -> SubassemblyInstance:
    source = rec.get('source')
    if not source:
        raise SubassemblyLoadError(
            'Assembly.from_dict: subassembly row has no source.'
        )
    local = _insert_local_name(rec) or None
    sub = insert_assembly(
        assembly,
        source,
        name=local,
        flexible=bool(rec.get('flexible', False)),
        _record_undo=False,
    )
    transform = rec.get('transform')
    if transform is not None:
        sub.set_transform(np.asarray(transform, dtype=float))
    _apply_nested_dump(sub, rec)
    return sub


def _apply_nested_dump(sub: SubassemblyInstance, rec: dict) -> None:
    if rec.get('flexible') is not None:
        sub._flexible = bool(rec['flexible'])
    for nested_rec in rec.get('subassemblies') or []:
        if sub.assembly is None:
            continue
        nested = _lookup_nested(sub, nested_rec)
        if nested is None:
            continue
        _apply_nested_dump(nested, nested_rec)
        transform = nested_rec.get('transform')
        if transform is not None:
            nested.set_transform(np.asarray(transform, dtype=float))
        if not nested.flexible:
            nested._capture_local_poses()
            apply_one_rigid(nested)


def _lookup_nested(sub: SubassemblyInstance, rec: dict):
    for key in (rec.get('local_name'), rec.get('name')):
        if not key:
            continue
        try:
            return sub.subassembly(key)
        except KeyError:
            continue
    return None


def mates_to_dict(assembly: 'Assembly') -> list:
    return [_mate_dump(m) for m in getattr(assembly, '_mates', ()) or ()]


def _mate_dump(mate) -> dict:
    rec = {
        'name': mate.name,
        'kind': mate.kind.name if hasattr(mate.kind, 'name') else str(mate.kind),
        'offset_si': mate.offset_si,
        'angle_rad': mate.angle_rad,
        'radius_si': getattr(mate, 'radius_si', 0.0) or 0.0,
        'suppressed': bool(getattr(mate, 'suppressed', False)),
        'entity_a': _entity_dump(getattr(mate, 'entity_a', None)),
        'entity_b': _entity_dump(getattr(mate, 'entity_b', None)),
    }
    # WIDTH / SYMMETRIC only, so every other mate's dump stays
    # byte-identical.
    if rec['kind'] in ('WIDTH', 'GEAR', 'SCREW'):
        rec['entity_a2'] = _entity_dump(getattr(mate, 'entity_a2', None))
        rec['entity_b2'] = _entity_dump(getattr(mate, 'entity_b2', None))
    if rec['kind'] == 'SYMMETRIC':
        rec['entity_plane'] = _entity_dump(
            getattr(mate, 'entity_plane', None))
    if rec['kind'] == 'PATH':
        percent = getattr(mate, 'path_percent', None)
        if percent is not None:
            rec['percent'] = float(percent)
        distance = getattr(mate, 'path_distance_si', None)
        if distance is not None:
            rec['distance_si'] = float(distance)
    mech = getattr(mate, 'mech', None)
    if mech is not None:
        rec['mech'] = mech.to_dict()
    return rec


def _entity_dump(entity):
    if entity is None:
        return None
    inst = getattr(entity, 'instance', None)
    rec = {
        'instance': getattr(inst, 'name', None),
        'name': getattr(entity, 'name', ''),
    }
    if hasattr(entity, 'normal_local'):
        rec['kind'] = 'face'
        rec['normal_local'] = np.asarray(entity.normal_local, dtype=float).tolist()
        rec['point_local'] = np.asarray(entity.point_local, dtype=float).tolist()
    elif hasattr(entity, 'direction_local'):
        rec['kind'] = 'axis'
        rec['direction_local'] = np.asarray(
            entity.direction_local, dtype=float,
        ).tolist()
        rec['point_local'] = np.asarray(entity.point_local, dtype=float).tolist()
    elif hasattr(entity, 'points_local'):
        rec['kind'] = 'path'
        rec['points_local'] = np.asarray(
            entity.points_local, dtype=float).tolist()
    elif hasattr(entity, 'point_local'):
        rec['kind'] = 'vertex'
        rec['point_local'] = np.asarray(
            entity.point_local, dtype=float).tolist()
    else:
        return None
    return rec


def _load_mates(assembly: 'Assembly', rows: list) -> None:
    from kenforma.assembly import MateConstraint, MateType

    for rec in rows:
        kind_name = rec.get('kind')
        try:
            kind = MateType[kind_name]
        except (KeyError, TypeError):
            raise SubassemblyLoadError(
                f"Assembly.from_dict: unknown mate kind {kind_name!r}."
            ) from None
        ea = _entity_load(assembly, rec.get('entity_a'), role='first')
        eb_rec = rec.get('entity_b')
        if eb_rec is None and kind == MateType.FIXED:
            eb = None
        else:
            eb = _entity_load(assembly, eb_rec, role='second')
        extra = {}
        if kind in (MateType.WIDTH, MateType.GEAR, MateType.SCREW):
            extra = {
                'entity_a2': _entity_load(
                    assembly, rec.get('entity_a2'), role='first'),
                'entity_b2': _entity_load(
                    assembly, rec.get('entity_b2'), role='second'),
            }
        if kind == MateType.SYMMETRIC:
            extra = {
                'entity_plane': _entity_load(
                    assembly, rec.get('entity_plane'), role='plane'),
            }
        if kind == MateType.PATH:
            extra = {}
            if rec.get('percent') is not None:
                extra['path_percent'] = rec['percent']
            if rec.get('distance_si') is not None:
                extra['path_distance_si'] = rec['distance_si']
        if rec.get('mech') is not None:
            from kenforma.assembly.mechanical import MechanicalParams
            extra['mech'] = MechanicalParams.from_dict(rec['mech'])
        mc = MateConstraint(
            kind=kind,
            entity_a=ea,
            entity_b=eb,
            offset_si=float(rec.get('offset_si', 0.0) or 0.0),
            angle_rad=float(rec.get('angle_rad', 0.0) or 0.0),
            radius_si=float(rec.get('radius_si', 0.0) or 0.0),
            name=rec.get('name') or '',
            suppressed=bool(rec.get('suppressed', False)),
            **extra,
        )
        if kind == MateType.PATH:
            from kenforma.assembly import _path_validate
            try:
                _path_validate(mc)
            except ValueError as exc:
                raise SubassemblyLoadError(
                    f"Assembly.from_dict: {exc}"
                ) from exc
        assembly._record_mate(mc)


def _required_vector(rec: dict, key: str, *, what: str):
    value = rec.get(key)
    if value is None or value == []:
        raise SubassemblyLoadError(
            f"Assembly.from_dict: mate {what} is missing {key}."
        )
    return np.asarray(value, dtype=float)


def _entity_load(assembly: 'Assembly', rec, *, role: str):
    from kenforma.assembly import AxisRef, FaceRef, PathRef, VertexRef

    if not rec:
        raise SubassemblyLoadError(
            f"Assembly.from_dict: mate is missing the {role} part."
        )
    name = rec.get('instance')
    if not name:
        raise SubassemblyLoadError(
            f"Assembly.from_dict: mate {role} part is missing."
        )
    inst = resolve_named_instance(assembly, name)
    if inst is None:
        raise SubassemblyLoadError(
            f"Assembly.from_dict: mate {role} part {name!r} was not found."
        )
    kind = rec.get('kind')
    if kind == 'face':
        return FaceRef(
            instance=inst,
            name=rec.get('name') or '',
            normal_local=_required_vector(rec, 'normal_local', what='face'),
            point_local=_required_vector(rec, 'point_local', what='face'),
        )
    if kind == 'axis':
        return AxisRef(
            instance=inst,
            name=rec.get('name') or '',
            direction_local=_required_vector(
                rec, 'direction_local', what='axis',
            ),
            point_local=_required_vector(rec, 'point_local', what='axis'),
        )
    if kind == 'vertex':
        return VertexRef(
            instance=inst,
            name=rec.get('name') or '',
            point_local=_required_vector(rec, 'point_local', what='vertex'),
        )
    if kind == 'path':
        from kenforma.assembly import PATH_FINITE_GEOMETRY, PATH_LINE_SEGMENT_ONLY
        pts = rec.get('points_local')
        if pts is None or pts == []:
            raise SubassemblyLoadError(
                "Assembly.from_dict: mate path is missing points_local."
            )
        arr = np.asarray(pts, dtype=float)
        if arr.ndim != 2 or arr.shape[0] != 2 or arr.shape[1] != 3:
            raise SubassemblyLoadError(
                f"Assembly.from_dict: {PATH_LINE_SEGMENT_ONLY}"
            )
        if not np.isfinite(arr).all():
            raise SubassemblyLoadError(
                f"Assembly.from_dict: {PATH_FINITE_GEOMETRY}"
            )
        return PathRef(
            instance=inst,
            name=rec.get('name') or '',
            points_local=arr,
        )
    raise SubassemblyLoadError(
        f"Assembly.from_dict: unknown mate entity kind {kind!r}."
    )


def resolve_named_instance(assembly: 'Assembly', name):
    if not name:
        return None
    for inst in getattr(assembly, '_instances', ()) or ():
        if inst.name == name:
            return inst
    for sub in getattr(assembly, '_subassemblies', ()) or ():
        if sub.name == name:
            return sub
        try:
            return sub.instance(name)
        except KeyError:
            child = getattr(sub, 'assembly', None)
            if child is not None:
                found = resolve_named_instance(child, name)
                if found is not None:
                    return found
    return None
