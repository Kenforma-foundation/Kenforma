"""
kenforma.features.import_step
=============================
Self-registering plugin for ``kind='import_step'`` (Monolith Burn-Down Wave 18).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.geometry.step_import import (
    IMPORT_STEP_KIND,
    assert_step_location_allowed,
    hash_step_bytes,
    occ_available,
    read_step_compound,
    require_known_s1_naming,
    resolve_step_path,
)

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def _author_path(path) -> str:
    """Store the path the author wrote, not a resolved absolute."""
    if isinstance(path, Path):
        return str(path)
    return str(path)


def import_step(
    self,
    path,
    name: Optional[str] = None,
    *,
    s1_naming=None,
    fast_import: bool = False,
    progress_callback=None,
) -> 'FeatureNode':
    """Bring a foreign B-rep into this part as a reference body."""
    from kenforma.part import FeatureNode

    feature_name = name or self._auto_name('Import')
    stamped = None
    if s1_naming is not None:
        stamped = require_known_s1_naming(s1_naming)
    resolved = resolve_step_path(path, self)
    digest = hash_step_bytes(resolved.read_bytes())
    assert_step_location_allowed(resolved, self.classification)

    if occ_available():
        from kenforma.geometry._step_meta_disk_cache import (
            load_step_meta_from_disk,
            parse_cached_bool,
            save_step_meta_to_disk,
            step_reader_is_monkeypatched,
        )

        cached_meta = (
            load_step_meta_from_disk(digest)
            if (progress_callback is None and not step_reader_is_monkeypatched())
            else None
        )
        is_validated = parse_cached_bool(cached_meta, 'validated') is True
        is_validated_fast = parse_cached_bool(cached_meta, 'validated_fast') is True
        skip_read = is_validated or (bool(fast_import) and is_validated_fast)
        if not skip_read:
            read_step_compound(
                resolved,
                fast_import=bool(fast_import),
                progress_callback=progress_callback,
                content_hash=digest,
            )
            if not step_reader_is_monkeypatched():
                if fast_import:
                    save_step_meta_to_disk(digest, validated_fast=True)
                else:
                    save_step_meta_to_disk(digest, validated=True)

    params = {
        'path': _author_path(path),
        'content_hash': digest,
    }
    if stamped is not None:
        params['s1_naming'] = stamped
    if fast_import:
        params['fast_import'] = True
    node = FeatureNode(
        name=feature_name,
        kind=IMPORT_STEP_KIND,
        params=params,
    )
    registered = self._register_feature(node)
    if not fast_import:
        from kenforma.geometry.step_color_consume import consume_imported_colors
        from kenforma.geometry.step_pmi_consume import consume_imported_pmi

        consume_imported_pmi(self, registered)
        consume_imported_colors(self, registered)
    return registered


def propagate_import_step_plugin(reg, node, part):
    """Propagate named faces for ``kind='import_step'``."""
    from kenforma.geometry._propagation import propagate_import_step

    return propagate_import_step(reg, node, part)


def eval_import_step(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='import_step'``."""
    return evaluator._apply_import_step(node, current_solid)


IMPORT_STEP_SPEC = register_feature(FeatureSpec(
    kind=IMPORT_STEP_KIND,
    part_method='import_step',
    part_builder=import_step,
    propagate=propagate_import_step_plugin,
    occ_eval='kenforma.features.import_step:eval_import_step',
    format_spec_shipped=True,
    modifies_faces=False,
))
