"""Pass cycle: new-pass, build, check, diff, freeze."""

from __future__ import annotations

import importlib.util
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from kenforma.pid.checks import CheckReport, run_checks
from kenforma.pid.diff import write_diff
from kenforma.pid.errors import PidError
from kenforma.pid.generate import verify_md5sums, write_generated
from kenforma.pid.layout import build_layout
from kenforma.pid.model import (
    FORBIDDEN_DIR_NAMES,
    PidProject,
    generated_dir_of,
    load_project,
    refuse_forbidden_dirname,
    source_dir_of,
)

FROZEN_DIRNAME = 'frozen-outputs'


def _load_patch(path: Path):
    spec = importlib.util.spec_from_file_location('kenforma_pid_patch', path)
    if spec is None or spec.loader is None:
        raise PidError(f'cannot load patch script {path}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    apply = getattr(module, 'apply', None)
    if not callable(apply):
        raise PidError(f'patch script {path} must define apply(source_dir)')
    return apply


def new_pass(previous: Path, patch: Path, dest: Path) -> Path:
    """Copy the previous accepted pass, apply a patch, never overwrite."""
    previous = Path(previous).resolve()
    dest = Path(dest).resolve()
    patch = Path(patch).resolve()
    refuse_forbidden_dirname(dest.name)
    if dest.exists():
        raise PidError(
            f'new-pass refuses to overwrite {dest}; pick a new passes/<pass-id>/ folder'
        )
    if dest.name.lower() in FORBIDDEN_DIR_NAMES:
        raise PidError(f'refused output folder name {dest.name}')
    source_prev = source_dir_of(previous)
    dest_source = dest / 'source'
    shutil.copytree(source_prev, dest_source)
    apply = _load_patch(patch)
    apply(dest_source)
    # Stamp pass_id from the folder name unless the patch already set it.
    project = load_project(dest)
    if project.pass_id == Path(previous).name:
        from kenforma.pid.model import dump_yaml, load_yaml
        project_path = dest_source / 'project.yaml'
        data = load_yaml(project_path) if project_path.is_file() else {}
        data['pass_id'] = dest.name
        dump_yaml(project_path, data)
    return dest


def _previous_pass(pass_dir: Path) -> PidProject | None:
    parent = pass_dir.parent
    if parent.name != 'passes':
        return None
    names = sorted(
        path.name for path in parent.iterdir()
        if path.is_dir() and path.name != pass_dir.name
    )
    earlier = [name for name in names if name < pass_dir.name]
    if not earlier:
        return None
    try:
        return load_project(parent / earlier[-1])
    except PidError:
        return None


def build_pass(pass_dir: Path, layout=None) -> CheckReport:
    """Generate outputs and run every check. All checks must pass."""
    pass_dir = Path(pass_dir)
    refuse_forbidden_dirname(pass_dir.name)
    project = load_project(pass_dir)
    if layout is None:
        layout = build_layout(project)
    report = run_checks(project, layout)
    generated = generated_dir_of(pass_dir)
    if generated.exists():
        shutil.rmtree(generated)
    generated.mkdir(parents=True, exist_ok=True)
    (generated / 'layout.json').write_text(
        json.dumps({
            'engine': layout.engine,
            'tags': [symbol.tag for symbol in layout.symbols],
            'off_sheet_flags': layout.off_sheet_flags,
        }, indent=2) + '\n',
        encoding='utf-8',
    )
    previous = _previous_pass(pass_dir)
    write_generated(project, layout, generated, previous=previous)
    (generated / 'check_report.txt').write_text(
        ('OK\n' if report.ok else 'FAIL\n') + '\n'.join(report.lines()) + ('\n' if report.issues else ''),
        encoding='utf-8',
    )
    from kenforma.pid.generate import write_md5sums
    write_md5sums(generated)
    if not report.ok:
        raise PidError(
            'build checks failed:\n' + '\n'.join(report.lines())
        )
    return report


def check_pass(pass_dir: Path) -> CheckReport:
    pass_dir = Path(pass_dir)
    project = load_project(pass_dir)
    layout = build_layout(project)
    report = run_checks(project, layout)
    generated = generated_dir_of(pass_dir)
    if (generated / 'MD5SUMS').is_file():
        for issue in verify_md5sums(generated):
            report.add('checksum', issue)
    return report


def diff_passes(old_dir: Path, new_dir: Path, dest: Path | None = None) -> list[Path]:
    old_project = load_project(old_dir)
    new_project = load_project(new_dir)
    if dest is None:
        dest = Path(new_dir) / f'diff_{old_project.pass_id}_{new_project.pass_id}'
    return write_diff(old_project, new_project, Path(dest))


def freeze_pass(pass_dir: Path, dest_root: Path | None = None) -> Path:
    """Write a frozen manifest and copy PDF, checksums, and lists."""
    pass_dir = Path(pass_dir)
    project = load_project(pass_dir)
    generated = generated_dir_of(pass_dir)
    if not (generated / 'MD5SUMS').is_file():
        raise PidError(f'{pass_dir} has not been built (no generated/MD5SUMS)')
    mismatches = verify_md5sums(generated)
    if mismatches:
        raise PidError('MD5SUMS does not verify:\n' + '\n'.join(mismatches))
    report = check_pass(pass_dir)
    if not report.ok:
        raise PidError('freeze refused; checks failed:\n' + '\n'.join(report.lines()))
    if dest_root is None:
        dest_root = pass_dir.parent.parent / FROZEN_DIRNAME
    dest = Path(dest_root) / pass_dir.name
    dest.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for path in generated.iterdir():
        if path.is_file():
            shutil.copy2(path, dest / path.name)
            copied.append(path.name)
    manifest = {
        'pass_id': project.pass_id,
        'title': project.title,
        'frozen_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'files': copied,
        'md5sums': (generated / 'MD5SUMS').read_text(encoding='utf-8'),
    }
    (dest / 'FROZEN.json').write_text(
        json.dumps(manifest, indent=2) + '\n', encoding='utf-8'
    )
    return dest
