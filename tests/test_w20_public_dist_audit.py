"""Plain-tier public distribution & community repository metadata audit."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_required_community_and_legal_files_exist() -> None:
    required = (
        "LICENSE",
        "LICENSE.kernel",
        "LICENSE.desktop",
        "DCO.txt",
        "GOVERNANCE.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "README.md",
        "INSTALL.md",
    )
    missing = [rel for rel in required if not (REPO_ROOT / rel).is_file()]
    assert missing == [], f"Missing required distribution/community files: {missing}"

    for rel in required:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8").strip()
        assert len(text) > 50, f"Distribution file {rel} appears empty or truncated"


def test_github_issue_templates_exist_and_are_valid() -> None:
    tmpl_dir = REPO_ROOT / ".github" / "ISSUE_TEMPLATE"
    assert tmpl_dir.is_dir(), ".github/ISSUE_TEMPLATE/ directory missing"

    bug_tmpl = tmpl_dir / "bug_report.yml"
    feat_tmpl = tmpl_dir / "feature_request.yml"
    cfg_tmpl = tmpl_dir / "config.yml"
    for path in (bug_tmpl, feat_tmpl, cfg_tmpl):
        assert path.is_file(), f"Missing issue template: {path.name}"

    bug_text = bug_tmpl.read_text(encoding="utf-8")
    assert "name: Bug report" in bug_text
    assert "CONTRIBUTING.md" in bug_text


def test_security_policy_documents_disclosure_and_boundaries() -> None:
    sec = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "hello@kenforma.org" in sec
    assert "kenforma mcp --workspace" in sec
    assert "allow_itar=False" in sec
    assert "Classification" in sec


def test_setup_py_packaging_and_entry_point_consistency() -> None:
    setup_text = (REPO_ROOT / "setup.py").read_text(encoding="utf-8")
    assert re.search(r"name\s*=\s*['\"]kenforma['\"]", setup_text)
    assert re.search(r"python_requires\s*=\s*['\"]>=3\.12['\"]", setup_text)
    assert "kenforma=kenforma.runner:main" in setup_text

    import kenforma
    from kenforma.runner import main as cli_main

    assert re.match(r"^\d+\.\d+\.\d+", kenforma.__version__), f"Invalid __version__: {kenforma.__version__!r}"
    assert callable(cli_main)
    subprocess.run(
        [sys.executable, "-c", "import sys, kenforma, kenforma.runner; assert 'OCC' not in sys.modules"],
        check=True,
    )
