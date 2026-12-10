"""
kenforma.features.sketch
========================
Self-registering plugin for ``kind='sketch'`` (Monolith Burn-Down Wave 24).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional
import weakref

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import ReferencePlane
    from kenforma.sketch import Sketch


def sketch(
    self,
    plane: 'ReferencePlane',
    name: Optional[str] = None,
) -> Callable:
    """Decorator that creates a named sketch function on ``plane``.

    The decorated function receives a :class:`~kenforma.sketch.Sketch`,
    populates it with entities and constraints, and returns it. The
    sketch is registered in the feature tree. Each sketch must have a
    unique name within a part.
    """
    def decorator(func: Callable) -> Callable:
        sketch_name = name or func.__name__

        def wrapper(*args, **kwargs) -> 'Sketch':
            from kenforma.part import FeatureNode
            from kenforma.sketch import Sketch
            from kenforma.sketch._unresolved import invoke_sketch_function

            sk = Sketch(
                plane=plane.plane,
                units=self._units,
                registry=self._registry,
                name=sketch_name,
            )
            sk._reference_plane = plane
            sk._part = weakref.ref(self)
            sk.owning_part = self
            sk._part_ref = weakref.ref(self)
            sk._plane_ref = plane
            sk._plane_obj = plane
            refs_before = list(
                getattr(self, '_external_references', ()) or ())
            try:
                sk_out = sk
                try:
                    result = invoke_sketch_function(
                        func, sk, *args, **kwargs)
                    sk_out = result if result is not None else sk
                finally:
                    sk.__dict__.pop('_part', None)
                    if sk_out is not sk:
                        getattr(sk_out, '__dict__', {}).pop('_part', None)

                existing = next(
                    (f for f in self._features
                     if f.kind == 'sketch' and f.name == sketch_name),
                    None,
                )
                if existing is not None:
                    raise ValueError(
                        f"Duplicate sketch name '{sketch_name}'. A sketch "
                        f"with this name was already registered in this part. "
                        f"This usually means a @part.sketch decorator inside "
                        f"a loop or helper function is registering multiple "
                        f"sketches under the same Python function name — "
                        f"each call silently overwrites the previous one, "
                        f"causing later cut/extrude operations to all use "
                        f"the LAST sketch. Two valid patterns:\n"
                        f"  1. For uniform repetition, use "
                        f"part.pattern_circular() or part.pattern_linear()\n"
                        f"  2. For non-uniform features, give each sketch "
                        f"a unique name — either rename the function "
                        f"per-iteration or pass name='{sketch_name}_{{idx}}' "
                        f"to @part.sketch(plane, name=...)"
                    )

                node = FeatureNode(
                    name=sketch_name,
                    kind='sketch',
                    params={
                        'plane': plane.name,
                        'plane_offset': getattr(plane, 'offset', 0.0),
                        'plane_obj': plane,
                        'function': func.__name__,
                        'sketch': sk_out,
                    },
                    source_kind=getattr(plane, 'source_kind', None),
                    source_instance=getattr(plane, 'source_instance', None),
                    source_id=getattr(plane, 'source_id', None),
                    source_handle_kind=getattr(
                        plane, 'source_handle_kind', None),
                )
                module = getattr(func, '__module__', '') or ''
                node.method = (
                    'internal'
                    if module.startswith(('kenforma.part', 'kenforma.features'))
                    else 'sketch'
                )
                node.lineno = int(getattr(
                    getattr(func, '__code__', None),
                    'co_firstlineno', 0) or 0)
                self._register_feature(node)
                wrapper._last_sketch = sk_out
                return sk_out
            except Exception:
                store = getattr(self, '_external_references', None)
                if store is not None:
                    store[:] = refs_before
                raise

        wrapper.__name__ = func.__name__
        wrapper.__qualname__ = func.__qualname__
        wrapper._is_kenforma_sketch = True
        wrapper._sketch_name = sketch_name
        wrapper._plane = plane
        wrapper._last_sketch = None
        return wrapper

    return decorator


def propagate_sketch_plugin(reg, node, part):
    """Propagate named faces for ``kind='sketch'`` (no-op)."""
    from kenforma.geometry._propagation import propagate_sketch

    return propagate_sketch(reg, node, part)


SKETCH_SPEC = register_feature(FeatureSpec(
    kind='sketch',
    part_method='sketch',
    part_builder=sketch,
    propagate=propagate_sketch_plugin,
    occ_eval=None,
    format_spec_shipped=True,
    modifies_faces=False,
))
