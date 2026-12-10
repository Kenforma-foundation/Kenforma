"""python -m kenforma.pid — new-pass, build, build-set, check, diff, freeze."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from kenforma.pid.errors import ChangelogRewriteError, MissingExtraError, PidError


def _print_report(report) -> int:
    if report.ok:
        print('OK')
        return 0
    print('FAIL')
    for line in report.lines():
        print(line)
    return 1


def cmd_new_pass(args: argparse.Namespace) -> int:
    from kenforma.pid.cycle import new_pass
    dest = new_pass(Path(args.src), Path(args.patch), Path(args.dest))
    print(f'wrote {dest}')
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    from kenforma.pid.cycle import build_pass
    report = build_pass(Path(args.pass_dir))
    print(f'built {args.pass_dir}')
    return _print_report(report)


def cmd_build_set(args: argparse.Namespace) -> int:
    from kenforma.pid.build_set import build_set
    report = build_set(Path(args.pass_dir), place_labels=not args.no_labels)
    print(f'built drawing set {args.pass_dir} ({len(report.sheets)} sheets)')
    for line in report.lines():
        print(line)
    print('OK' if report.ok else 'FAIL')
    return 0 if report.ok else 1


def cmd_check(args: argparse.Namespace) -> int:
    from kenforma.pid.cycle import check_pass
    report = check_pass(Path(args.pass_dir))
    return _print_report(report)


def cmd_diff(args: argparse.Namespace) -> int:
    from kenforma.pid.cycle import diff_passes
    dest = Path(args.out) if args.out else None
    written = diff_passes(Path(args.old), Path(args.new), dest)
    for path in written:
        print(f'wrote {path}')
    return 0


def cmd_freeze(args: argparse.Namespace) -> int:
    from kenforma.pid.cycle import freeze_pass
    dest = freeze_pass(Path(args.pass_dir), Path(args.dest) if args.dest else None)
    print(f'froze {dest}')
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m kenforma.pid',
        description=(
            'P&ID pass cycle: generate Lists, BOM, cause-and-effect, '
            'sheets, CHANGES and MD5SUMS from source YAML.'
        ),
    )
    sub = parser.add_subparsers(dest='command', required=True)

    new_p = sub.add_parser('new-pass', help='copy a pass, apply a patch, never overwrite')
    new_p.add_argument('--from', dest='src', required=True, help='previous accepted pass folder')
    new_p.add_argument('--patch', required=True, help='patch script with apply(source_dir)')
    new_p.add_argument('--to', dest='dest', required=True, help='new passes/<pass-id>/ folder')
    new_p.set_defaults(func=cmd_new_pass)

    build_p = sub.add_parser('build', help='generate outputs and run every check')
    build_p.add_argument('pass_dir', help='passes/<pass-id>/ folder')
    build_p.set_defaults(func=cmd_build)

    set_p = sub.add_parser(
        'build-set',
        help='multi-sheet drawing set: sheets, overview, flags, labels, gates, Lists, PDF',
    )
    set_p.add_argument('pass_dir', help='passes/<pass-id>/ folder with drawing_set: true')
    set_p.add_argument('--no-labels', action='store_true', help='skip automatic label placement')
    set_p.set_defaults(func=cmd_build_set)

    check_p = sub.add_parser('check', help='run graph, drawing, and consistency checks')
    check_p.add_argument('pass_dir', help='passes/<pass-id>/ folder')
    check_p.set_defaults(func=cmd_check)

    diff_p = sub.add_parser('diff', help='visual per-pass overlay PNG/PDF')
    diff_p.add_argument('old', help='older pass folder')
    diff_p.add_argument('new', help='newer pass folder')
    diff_p.add_argument('--out', help='output stem (writes .pdf and .png)')
    diff_p.set_defaults(func=cmd_diff)

    freeze_p = sub.add_parser('freeze', help='write a frozen manifest into frozen-outputs/')
    freeze_p.add_argument('pass_dir', help='passes/<pass-id>/ folder')
    freeze_p.add_argument('--dest', help='frozen-outputs root (default: <project>/frozen-outputs)')
    freeze_p.set_defaults(func=cmd_freeze)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ChangelogRewriteError as exc:
        print(f'kenforma.pid: {exc}', file=sys.stderr)
        return 2
    except MissingExtraError as exc:
        print(f'kenforma.pid: {exc}', file=sys.stderr)
        return 2
    except PidError as exc:
        print(f'kenforma.pid: {exc}', file=sys.stderr)
        return 1
