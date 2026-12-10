"""
kenforma.features.insert_library_feature
========================================
Self-registering plugin for ``Part.insert_library_feature`` (Monolith Burn-Down Wave 23).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import copy
from pathlib import Path

from kenforma.features.registry import FeatureSpec, register_feature


def insert_library_feature(self, path, at, *, name=None) -> tuple:
    """Insert a saved ``.kenforma`` fragment onto a planar face.

    ``path`` is the fragment. ``at`` is a named planar face
    (``'Pad.top'`` or a ``NamedFace``). Sketches that sat on the
    library XY plane are remapped onto that face so the feature
    set is placed there.

    Refuses when the file is missing, the fragment is invalid, or
    ``at`` is not planar.
    """
    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.part._freeze import in_source_run_safe
    from kenforma.part._library import (
        LIBRARY_INVALID,
        LIBRARY_MISSING,
        LIBRARY_NOT_PLANAR,
        _load_library_part,
        _remap_library_nodes,
    )

    resolved = Path(path).expanduser()
    if not resolved.is_file():
        raise FileNotFoundError(LIBRARY_MISSING.format(path=str(path)))

    ident = getattr(at, 'identifier', at)
    ident = str(ident)
    counters = dict(getattr(self, '_counters', None) or {})
    try:
        plane = self.plane_from_face(ident)
    except FeatureBuildError as exc:
        raise ValueError(LIBRARY_NOT_PLANAR.format(face=ident)) from exc

    try:
        lib_part = _load_library_part(resolved)
        if lib_part is None:
            raise ValueError(LIBRARY_INVALID.format(path=str(path)))
        source_nodes = list(getattr(lib_part, '_features', None) or ())
        if not source_nodes:
            raise ValueError(LIBRARY_INVALID.format(path=str(path)))

        copied = copy.deepcopy(source_nodes)
        prefix = name or resolved.stem
        used = {getattr(node, 'name', '') for node in self._features}
        renamed = _remap_library_nodes(
            copied, plane, prefix, used, allowed_refs={ident},
        )
    except Exception:
        self._counters = counters
        raise

    group = getattr(self, 'undo_group', None)
    if callable(group) and not in_source_run_safe():
        with group(f'insert library feature {resolved.name}'):
            inserted = self._register_library_nodes(renamed)
    else:
        inserted = self._register_library_nodes(renamed)

    record = {
        'path': str(path),
        'at': ident,
        'names': [node.name for node in inserted],
    }
    inserts = getattr(self, '_library_inserts', None)
    if inserts is None:
        self._library_inserts = []
        inserts = self._library_inserts
    inserts.append(record)
    return tuple(inserted)


INSERT_LIBRARY_FEATURE_SPEC = register_feature(FeatureSpec(
    kind='insert_library_feature',
    part_method='insert_library_feature',
    part_builder=insert_library_feature,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
