"""
kenforma.export.iges
====================
IGES 5.3 export via pythonocc-core (IGESCAFControl / IGESControl).

The solid is the same OCC compound ``FeatureEvaluator`` builds for
STEP. Names and colours go through the same XCAF document STEP uses
(``_xcaf_document_with_shape``). The writer is
``IGESCAFControl_Writer`` with B-rep mode so a solid stays a solid,
not a bag of faces.

pythonocc-core is optional; without it ``export_iges`` raises
``ExportUnavailableError``. ITAR-controlled parts are never written
without ``allow_itar=True``.
"""

from __future__ import annotations

import errno
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from kenforma.config import organisation_name
from kenforma.export._step.errors import (
    ExportError,
    ExportUnavailableError,
    ITARViolationError,
)
from kenforma.export._step.occ_util import _count_faces, _occ_available
from kenforma.export._step.pmi import _bind_active_faces
from kenforma.export._step.writer import (
    _dedupe_warnings,
    _xcaf_document_with_shape,
)
from kenforma.geometry.iges_import import (
    InterfaceStaticGuard,
    _transfer_ok,
    classify_iges_shape,
    set_xcaf_length_unit_mm,
)

if TYPE_CHECKING:
    from kenforma.part import Part

#: OCC ``write.iges.unit`` tokens this slice writes.
IGES_UNITS = frozenset({'MM', 'INCH'})

_UNIT_ALIASES = {
    'mm': 'MM',
    'millimetre': 'MM',
    'millimeter': 'MM',
    'in': 'INCH',
    'inch': 'INCH',
    'inches': 'INCH',
}

NO_OCC_SENTENCE = (
    'pythonocc-core is required for IGES export.\n'
    'Install: conda install -c conda-forge pythonocc-core'
)

ASSEMBLY_EMPTY_SENTENCE = (
    'Assembly has no instance with a resolved part, '
    'so there is nothing to export.'
)

#: Exclusive create retries for a collision-resistant staging name.
_STAGING_NAME_ATTEMPTS = 256
#: Symlink hops before a destination chain is treated as cyclic.
_IGES_SYMLINK_MAX = 40


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _usable_iges_artifact(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _iges_existing_mode(destination: Path) -> int | None:
    """Followed mode of an existing destination, else ``None``."""
    try:
        return stat.S_IMODE(destination.stat().st_mode)
    except OSError:
        return None


def _iges_staging_open_flags() -> int:
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, 'O_CLOEXEC'):
        flags |= os.O_CLOEXEC
    if hasattr(os, 'O_NOFOLLOW'):
        flags |= os.O_NOFOLLOW
    if hasattr(os, 'O_BINARY'):
        flags |= os.O_BINARY
    return flags


def _iges_restrict_fd_mode(fd: int, path: str, restrict_to: int) -> None:
    created = stat.S_IMODE(os.fstat(fd).st_mode)
    limited = created & restrict_to
    if limited == created:
        return
    if hasattr(os, 'fchmod'):
        os.fchmod(fd, limited)
    else:
        os.chmod(path, limited)


def _iges_staging_path(destination: Path) -> Path:
    """Exclusive same-filesystem staging; the kernel applies umask.

    The parent directory is not created; the existing parent-directory
    policy is unchanged. ``O_CREAT|O_EXCL|O_WRONLY`` with mode ``0o666``
    lets the kernel apply the process umask. If ``destination`` already
    exists, the staged inode is restricted to that followed mode before
    this returns so the writer never emits into a more-permissive temp.
    """
    parent = os.fspath(destination.parent)
    prefix = f'.{destination.name}.'
    flags = _iges_staging_open_flags()
    restrict_to = _iges_existing_mode(destination)
    for _ in range(_STAGING_NAME_ATTEMPTS):
        path = os.path.join(parent, prefix + os.urandom(8).hex() + '.tmp')
        try:
            fd = os.open(path, flags, 0o666)
        except FileExistsError:
            continue
        try:
            if restrict_to is not None:
                _iges_restrict_fd_mode(fd, path, restrict_to)
        except Exception:
            os.close(fd)
            _unlink_quietly(Path(path))
            raise
        os.close(fd)
        return Path(path)
    raise OSError(
        errno.EEXIST,
        'No exclusive IGES staging name available',
        parent,
    )


def _iges_join_symlink_target(link_path: Path, raw: str) -> Path:
    """Join one symlink target through the filesystem, not lexically.

    Relative targets are joined to the link's owning directory. The
    parent is canonicalised with ``os.path.realpath`` so ``..`` after a
    directory symlink follows the OS. The final name is appended
    unfollowed so a dangling last component stays dangling and a file
    symlink can be walked next.
    """
    if os.path.isabs(raw):
        joined = raw
    else:
        joined = os.path.join(os.fspath(link_path.parent), raw)
    parent, name = os.path.split(joined)
    if not name:
        parent, name = os.path.split(parent)
    if not parent:
        parent = os.fspath(link_path.parent)
    return Path(os.path.realpath(parent)) / name


def _iges_effective_destination(destination: Path) -> Path:
    """Follow a destination symlink chain to the selected publish referent.

    Relative targets are resolved against the owning directory of each
    link. Intermediate directories, including ``..`` after a directory
    symlink, follow the OS rather than a lexical collapse. A dangling
    final component is allowed when its parent exists. Cyclic or
    unresolvable chains, and a missing parent of the selected target,
    raise ``OSError``. Parents are not created. The original caller
    path is not rewritten.
    """
    seen: set[tuple[int, int]] = set()
    current = destination
    for _ in range(_IGES_SYMLINK_MAX):
        try:
            st = current.lstat()
        except OSError:
            parent_st = current.parent.stat()
            if not stat.S_ISDIR(parent_st.st_mode):
                raise OSError(
                    errno.ENOTDIR,
                    os.strerror(errno.ENOTDIR),
                    os.fspath(current.parent),
                ) from None
            return current
        if not stat.S_ISLNK(st.st_mode):
            return current
        ident = (st.st_dev, st.st_ino)
        if ident in seen:
            raise OSError(
                errno.ELOOP,
                os.strerror(errno.ELOOP),
                os.fspath(destination),
            )
        seen.add(ident)
        current = _iges_join_symlink_target(
            current, os.readlink(os.fspath(current)))
    raise OSError(
        errno.ELOOP,
        os.strerror(errno.ELOOP),
        os.fspath(destination),
    )


def normalize_iges_unit(unit) -> str:
    """``MM`` or ``INCH``. A Quantity's unit name is accepted."""
    raw = getattr(unit, 'units', None)
    if raw is not None:
        unit = str(raw)
    token = str(unit or 'MM').strip().upper()
    token = _UNIT_ALIASES.get(token.lower(), token)
    if token not in IGES_UNITS:
        raise ValueError(
            f'IGES unit {unit!r} is not MM or INCH.'
        )
    return token


@dataclass
class IgesExportConfig:
    """Configuration for IGES export.

    ``unit`` is the file unit OCC writes (``MM`` or ``INCH``). The
    evaluator always builds millimetres; OCC converts when the file
    unit is inches.
    """

    unit: str = 'MM'
    author: str = 'Kenforma'
    organization: Optional[str] = None
    allow_itar: bool = False
    organization_from_config: bool = field(default=False, repr=False)

    def __post_init__(self):
        self.unit = normalize_iges_unit(self.unit)
        if self.organization is None:
            self.organization = organisation_name()
            self.organization_from_config = True


@dataclass
class IgesExportResult:
    """Result of an IGES export operation."""

    success: bool
    path: Optional[Path] = None
    n_shapes: int = 0
    n_faces: int = 0
    n_solids: int = 0
    n_shells: int = 0
    body_kind: Optional[str] = None
    file_size_bytes: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    error_kind: Optional[str] = None


class IgesExporter:
    """Export a Kenforma Part or Assembly to an IGES file."""

    def __init__(self, config: Optional[IgesExportConfig] = None):
        self._config = config or IgesExportConfig()

    def export(self, part: 'Part', output_path: str | Path) -> IgesExportResult:
        output_path = Path(output_path)
        warnings: list[str] = []

        from kenforma.runner import Classification
        classification = getattr(part, 'classification', None)
        if classification is None:
            classification = getattr(part, '_classification', None)
        if classification in (Classification.ITAR, Classification.CLASSIFIED):
            if not self._config.allow_itar:
                raise ITARViolationError(
                    f"Part '{part.name}' is {classification.value}. "
                    f"Set allow_itar=True in IgesExportConfig to override."
                )

        if not _occ_available():
            raise ExportUnavailableError(NO_OCC_SENTENCE)

        from kenforma.export._step.evaluator import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        try:
            compound, shapes = evaluator.evaluate()
            warnings.extend(evaluator.warnings)
        except Exception as exc:                   # noqa: BLE001
            return IgesExportResult(
                success=False,
                errors=[f'Feature evaluation failed: {exc}'],
            )

        warnings = _dedupe_warnings(warnings)
        n_shapes = len(shapes)
        n_faces = _count_faces(compound) if n_shapes else 0
        classified = None
        if n_shapes:
            try:
                classified = classify_iges_shape(compound)
                n_faces = classified.n_faces or n_faces
            except Exception:                      # noqa: BLE001
                classified = None
            if classified is not None and classified.kind != 'solid':
                warnings.append(
                    f'IGES export is {classified.kind}, not a closed solid '
                    f'({classified.n_solids} solid(s), '
                    f'{classified.n_shells} shell(s), '
                    f'{classified.n_faces} face(s)).'
                )

        if n_shapes == 0:
            from kenforma.part.active import (
                has_active_solid, no_active_solid_error,
            )
            if not has_active_solid(part):
                err = no_active_solid_error(part)
                return IgesExportResult(
                    success=False,
                    n_shapes=0,
                    n_faces=0,
                    errors=[f'{type(err).__name__}: {err}'],
                    warnings=warnings,
                    error_kind=type(err).__name__,
                )
            return IgesExportResult(
                success=False,
                n_shapes=0,
                n_faces=0,
                errors=[
                    'No shapes were produced from the feature tree. '
                    'Check that at least one extrude, revolve, or '
                    'import feature succeeded.'
                ],
                warnings=warnings,
            )

        try:
            bindings = _bind_active_faces(compound, part)
        except Exception as exc:                   # noqa: BLE001
            warnings.append(
                f'Named-face labels skipped: {type(exc).__name__}: {exc}')
            bindings = {}

        n_solids = classified.n_solids if classified is not None else 0
        n_shells = classified.n_shells if classified is not None else 0
        body_kind = classified.kind if classified is not None else None

        counts = dict(
            n_shapes=n_shapes,
            n_faces=n_faces,
            n_solids=n_solids,
            n_shells=n_shells,
            body_kind=body_kind,
        )
        part_name = getattr(part, 'name', None) or 'Kenforma Part'

        def make_doc():
            doc, _face_labels = _xcaf_document_with_shape(
                compound, str(part_name), part=part, bindings=bindings)
            return doc

        return self._write_document(output_path, make_doc, counts, warnings)

    def _export_assembly(self, assembly, output_path: str | Path) -> IgesExportResult:
        """Export an ``Assembly`` at its solved placement to one IGES file.

        The XCAF document is the one ``export_step`` writes (one
        prototype per unique part, located components, suppressed
        instances skipped); IGES has no assembly structure, so OCC
        writes each placed instance as its own located body.
        """
        from kenforma.export.step_assembly import _xcaf_document_with_assembly
        from kenforma.runner import Classification

        output_path = Path(output_path)
        classification = getattr(assembly, 'classification_level', None)
        if classification is None:
            raw = getattr(assembly, 'classification', None)
            if raw is not None:
                try:
                    classification = Classification[str(raw)]
                except Exception:                  # noqa: BLE001
                    classification = raw
        if classification in (Classification.ITAR, Classification.CLASSIFIED):
            if not self._config.allow_itar:
                name = getattr(assembly, 'name', None) or 'assembly'
                raise ITARViolationError(
                    f"Assembly '{name}' is "
                    f"{getattr(classification, 'value', classification)}. "
                    f"Set allow_itar=True in IgesExportConfig to override."
                )

        if not _occ_available():
            raise ExportUnavailableError(NO_OCC_SENTENCE)

        try:
            doc, meta = _xcaf_document_with_assembly(assembly, None)
        except ExportError as exc:
            return IgesExportResult(success=False, errors=[str(exc)])
        except Exception as exc:                   # noqa: BLE001
            return IgesExportResult(
                success=False,
                errors=[f'Feature evaluation failed: {exc}'],
            )
        warnings = list(meta['warnings'])
        if meta['n_shapes'] == 0:
            return IgesExportResult(
                success=False,
                errors=[ASSEMBLY_EMPTY_SENTENCE],
                warnings=warnings,
            )
        counts = dict(n_shapes=meta['n_shapes'], n_faces=meta['n_faces'])
        return self._write_document(
            output_path, lambda: doc, counts, warnings)

    def _write_document(self, output_path: Path, make_doc, counts: dict,
                        warnings: list[str]) -> IgesExportResult:
        """Transfer the XCAF document ``make_doc()`` builds and publish it.

        Stages beside the effective destination and replaces it only
        after OCC reports Done and the artifact is nonempty. ``counts``
        fills the result's shape, face and body fields.
        """
        staged: Path | None = None
        publish_path = output_path
        try:
            from OCC.Core.IFSelect import IFSelect_RetDone
            from OCC.Core.IGESCAFControl import IGESCAFControl_Writer

            with InterfaceStaticGuard(
                ('xstep.cascade.unit', 'C', 'MM'),
                ('write.iges.unit', 'C', self._config.unit),
                ('write.iges.brep.mode', 'I', 1),
            ):
                writer = IGESCAFControl_Writer()
                if hasattr(writer, 'SetNameMode'):
                    writer.SetNameMode(True)
                if hasattr(writer, 'SetColorMode'):
                    writer.SetColorMode(True)

                doc = make_doc()
                set_xcaf_length_unit_mm(doc)
                transferred = writer.Transfer(doc)
                if not _transfer_ok(transferred):
                    return IgesExportResult(
                        success=False,
                        **counts,
                        errors=[
                            'IGESCAFControl_Writer.Transfer() refused '
                            'the document'
                        ],
                        warnings=warnings,
                    )

                # Stage beside the effective referent and publish only
                # after OCC reports Done and the artifact is nonempty.
                publish_path = _iges_effective_destination(output_path)
                staged = _iges_staging_path(publish_path)
                status = writer.Write(str(staged))
                if status != IFSelect_RetDone:
                    return IgesExportResult(
                        success=False,
                        **counts,
                        errors=[
                            f'IGESCAFControl_Writer.Write() returned '
                            f'status {status}'
                        ],
                        warnings=warnings,
                    )
                if not _usable_iges_artifact(staged):
                    return IgesExportResult(
                        success=False,
                        **counts,
                        errors=['IGES write failed: empty artifact'],
                        warnings=warnings,
                    )
            existing_mode = _iges_existing_mode(publish_path)
            if existing_mode is not None:
                os.chmod(os.fspath(staged), existing_mode)
            os.replace(os.fspath(staged), os.fspath(publish_path))
            staged = None
        except ExportError as exc:
            return IgesExportResult(
                success=False,
                **counts,
                errors=[str(exc)],
                warnings=warnings,
            )
        except Exception as exc:                   # noqa: BLE001
            return IgesExportResult(
                success=False,
                **counts,
                errors=[f'IGES write failed: {exc}'],
                warnings=warnings,
            )
        finally:
            if staged is not None:
                _unlink_quietly(staged)

        try:
            file_size = publish_path.stat().st_size
        except OSError:
            file_size = 0
        return IgesExportResult(
            success=True,
            path=output_path,
            **counts,
            file_size_bytes=file_size,
            warnings=warnings,
            errors=[],
        )


def export_iges(
    part,
    path: str | Path,
    config: Optional[IgesExportConfig] = None,
    allow_itar: bool = False,
    unit: Optional[str] = None,
) -> IgesExportResult:
    """Export a Part or an Assembly to an IGES file.

    Part export matches ``export_step``: evaluate the feature tree,
    write XCAF names and colours when the wrappers exist. An
    ``Assembly`` is written at its solved placement from the same XCAF
    document assembly STEP uses, without suppressed instances.
    """
    from kenforma.export.step_assembly import _is_assembly

    if config is None:
        cfg = IgesExportConfig(allow_itar=allow_itar)
    else:
        cfg = IgesExportConfig(
            unit=config.unit,
            author=config.author,
            organization=config.organization,
            allow_itar=allow_itar or config.allow_itar,
        )
        cfg.organization_from_config = getattr(
            config, 'organization_from_config', False)
    if unit is not None:
        cfg.unit = normalize_iges_unit(unit)
    if _is_assembly(part):
        return IgesExporter(cfg)._export_assembly(part, path)
    return IgesExporter(cfg).export(part, path)
