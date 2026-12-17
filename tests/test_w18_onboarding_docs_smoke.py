"""Plain-tier onboarding & public-launch docs consistency smoke tests."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _extract_doc_paths(text: str) -> set[str]:
    pattern = re.compile(
        r"[`(]((?:examples|docs/first-hour|docs/releases|kenforma/features/occ_hero_|kenforma/assembly/hero_|docker/)[^`\s)]+)[`)]"
    )
    hits: set[str] = set()
    for match in pattern.findall(text):
        cleaned = match.rstrip(".,;:)")
        if "*" in cleaned or "<" in cleaned or "{" in cleaned:
            continue
        hits.add(cleaned)
    return hits


def test_readme_and_install_referenced_hero_and_example_paths_exist() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    install = (REPO_ROOT / "INSTALL.md").read_text(encoding="utf-8")

    paths = _extract_doc_paths(readme) | _extract_doc_paths(install)
    assert "examples/first_hour.kenforma" in paths
    assert "examples/castle_dice_tower.kenforma" in paths
    assert "kenforma/features/occ_hero_cryo_turbopump.py" in paths
    assert "kenforma/features/occ_hero_rov_thruster.py" in paths
    assert "docs/releases/v0.5.4.md" in paths

    missing = sorted(p for p in paths if not (REPO_ROOT / p).exists())
    assert missing == [], f"Referenced onboarding paths missing from repo: {missing}"


def test_readme_and_install_document_core_cli_and_mcp_quickstart() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    install = (REPO_ROOT / "INSTALL.md").read_text(encoding="utf-8")

    assert "## Hero Showcase & 5-Minute Quickstart" in readme
    for cmd in (
        "kenforma check",
        "kenforma run",
        "kenforma tour",
        "kenforma export",
        "kenforma analyze",
        "kenforma diff",
        "kenforma render",
        "kenforma mcp --list-tools",
    ):
        assert cmd in readme, f"README.md missing CLI command: {cmd}"

    for cmd in (
        "kenforma check",
        "kenforma export",
        "kenforma analyze",
        "kenforma diff",
        "kenforma render",
        "kenforma mcp --list-tools",
        "docker build -t kenforma .",
        "git checkout v0.5.4",
    ):
        assert cmd in install, f"INSTALL.md missing onboarding command: {cmd}"


def test_dockerfile_and_environment_occ_yml_are_consistent() -> None:
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    env_yml = (REPO_ROOT / "docker" / "environment-occ.yml").read_text(encoding="utf-8")

    assert "name: kenforma-occ" in env_yml
    assert "python=3.12" in env_yml
    assert "pythonocc-core=8.0.1.2" in env_yml

    assert "python=3.12" in dockerfile
    assert "pythonocc-core=8.0.1.2" in dockerfile
    assert "kenforma-occ" in dockerfile
    assert "docker/environment-occ.yml" in dockerfile
    assert 'ENTRYPOINT ["kenforma"]' in dockerfile


def test_documented_cli_subcommands_are_registered_in_help() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "kenforma.runner", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    for subcmd in ("check", "run", "tour", "export", "analyze", "diff", "render", "mcp"):
        assert subcmd in proc.stdout, f"CLI --help missing documented subcommand {subcmd!r}"
