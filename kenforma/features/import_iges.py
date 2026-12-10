"""
kenforma.features.import_iges
=============================
Self-registering plugin for ``kind='import_iges'`` (Monolith Burn-Down Wave 18).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.geometry.iges_import import (
    IMPORT_IGES_KIND,
    assert_iges_location_allowed,
    hash_iges_bytes,
    occ_available,
    read_iges_compound,
    resolve_iges_path,
)

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def import_iges(self, path, name: Optional[str] = None) -> 'FeatureNode':
    """Bring a foreign IGES B-rep into this part as a reference body."""
    from kenforma.part import FeatureNode

    feature_name = name or self._auto_name('Import')
    resolved = resolve_iges_path(path, self)
    assert_iges_location_allowed(resolved, self.classification)
    digest = hash_iges_bytes(resolved.read_bytes())

    extra = {}
    if occ_available():
        result = read_iges_compound(resolved)
        extra = {
            'body_kind': result.body_kind,
            'n_solids': result.n_solids,
            'n_shells': result.n_shells,
            'n_faces': result.n_faces,
            'n_roots': result.n_roots,
            'n_skipped': result.n_skipped,
            '_iges_import_warnings': list(result.warnings),
        }

    node = FeatureNode(
        name=feature_name,
        kind=IMPORT_IGES_KIND,
        params={
            'path': str(path),
            'content_hash': digest,
            **extra,
        },
    )
    return self._register_feature(node)


def propagate_import_iges_plugin(reg, node, part):
    """Propagate named faces for ``kind='import_iges'``."""
    from kenforma.geometry.iges_import import propagate_iges_faces

    propagate_iges_faces(reg, node, part)


def eval_import_iges(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='import_iges'``."""
    return evaluator._apply_import_iges(node, current_solid)


IMPORT_IGES_SPEC = register_feature(FeatureSpec(
    kind=IMPORT_IGES_KIND,
    part_method='import_iges',
    part_builder=import_iges,
    propagate=propagate_import_iges_plugin,
    occ_eval='kenforma.features.import_iges:eval_import_iges',
    format_spec_shipped=True,
    modifies_faces=False,
))
