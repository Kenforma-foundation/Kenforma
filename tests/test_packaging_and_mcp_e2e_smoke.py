"""Clean-env packaging, tour CLI, and live 209-tool stdio MCP E2E smoke tests (Wave 17A)."""

from __future__ import annotations

import importlib.metadata
import json
import re
import subprocess
import sys
from pathlib import Path

import kenforma
from kenforma.mcp.server import MCP_PROTOCOL_VERSION, SERVER_NAME, SERVER_VERSION
from kenforma.runner import main as runner_main

REPO_ROOT = Path(__file__).resolve().parent.parent

_SAMPLE_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='SmokeBlock',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (40.0 * mm, 0.0 * mm),
        (40.0 * mm, 30.0 * mm),
        (0.0 * mm, 30.0 * mm),
    ], name='outline')
    return sk

part.extrude(base_sk, depth=15.0 * mm, name='BasePad')
"""


def _extract_tool_payload(resp: dict) -> tuple[bool, str]:
    """Return ``(is_error, text_body)`` from a JSON-RPC ``tools/call`` response."""
    if 'error' in resp:
        return True, str(resp['error'].get('message', ''))
    result = resp.get('result', {})
    is_err = bool(result.get('isError', False))
    content = result.get('content', [])
    text = '\n'.join(
        str(item.get('text', '')) for item in content if isinstance(item, dict)
    )
    return is_err, text


def test_live_stdio_mcp_209_tools_and_workspace_jail(tmp_path: Path) -> None:
    part_path = tmp_path / 'smoke_block.kenforma'
    part_path.write_text(_SAMPLE_PART_SRC, encoding='utf-8')

    outside_path = tmp_path.parent / 'outside_secret.kenforma'

    requests = [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'initialize',
            'params': {'protocolVersion': MCP_PROTOCOL_VERSION, 'clientInfo': {'name': 'smoke', 'version': '1.0'}},
        },
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}},
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_check', 'arguments': {'path': 'smoke_block.kenforma'}},
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {'name': 'kenforma_semantic_graph', 'arguments': {'path': 'smoke_block.kenforma'}},
        },
        {
            'jsonrpc': '2.0',
            'id': 5,
            'method': 'tools/call',
            'params': {'name': 'kenforma_check', 'arguments': {'path': f'../{outside_path.name}'}},
        },
    ]
    stdin_payload = '\n'.join(json.dumps(req) for req in requests) + '\n'

    proc = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'mcp', '--workspace', str(tmp_path)],
        input=stdin_payload,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == len(requests), f'Expected {len(requests)} responses, got {len(lines)}: {proc.stdout}'
    responses = {r['id']: r for r in (json.loads(ln) for ln in lines)}

    # 1. initialize handshake
    init_res = responses[1]['result']
    assert init_res['protocolVersion'] == MCP_PROTOCOL_VERSION
    assert init_res['serverInfo']['name'] == SERVER_NAME
    assert init_res['serverInfo']['version'] == kenforma.__version__

    # 2. tools/list schema audit (>= 200 tools, unique names, valid object schemas)
    tools = responses[2]['result']['tools']
    assert len(tools) >= 200
    seen_names: set[str] = set()
    for tool in tools:
        name = tool.get('name')
        desc = tool.get('description')
        schema = tool.get('inputSchema')
        assert isinstance(name, str) and name.strip(), f'Invalid tool name: {tool!r}'
        assert name not in seen_names, f'Duplicate MCP tool name: {name!r}'
        seen_names.add(name)
        assert isinstance(desc, str) and desc.strip(), f'Empty description for {name!r}'
        assert isinstance(schema, dict) and schema.get('type') == 'object', f'Bad inputSchema for {name!r}: {schema!r}'

    # 3. tools/call kenforma_check inside workspace
    chk_err, chk_text = _extract_tool_payload(responses[3])
    assert chk_err is False, chk_text
    chk_data = json.loads(chk_text)
    assert chk_data.get('errors', []) == []
    assert int(chk_data.get('n_features', 0)) >= 2

    # 4. tools/call kenforma_semantic_graph inside workspace
    sg_err, sg_text = _extract_tool_payload(responses[4])
    assert sg_err is False, sg_text
    sg_data = json.loads(sg_text)
    assert 'BasePad' in sg_text or sg_data.get('part_name') == 'SmokeBlock'

    # 5. tools/call path-escape outside --workspace must be refused
    esc_err, esc_text = _extract_tool_payload(responses[5])
    assert esc_err is True, f'Expected workspace jail refusal, got: {responses[5]!r}'
    assert any(tok in esc_text.lower() for tok in ('workspace', 'jail', 'escape', 'outside', 'refused'))


def test_kenforma_tour_cli_smoke() -> None:
    proc = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'tour'],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    out = proc.stdout
    assert 'Hour path' in out
    assert 'Pad.top' in out
    assert 'union' in out


def test_package_version_semver_and_console_entry_point() -> None:
    ver = kenforma.__version__
    assert isinstance(ver, str) and re.fullmatch(r'\d+\.\d+\.\d+(?:[.-][0-9A-Za-z.]+)?', ver), ver
    assert SERVER_VERSION == ver
    assert callable(runner_main)

    # When installed as a distribution, verify console_scripts entry point matches kenforma.runner:main
    try:
        eps = importlib.metadata.entry_points(group='console_scripts')
        matches = [ep for ep in eps if ep.name == 'kenforma']
    except Exception:
        matches = []
    if matches:
        assert any(ep.value == 'kenforma.runner:main' for ep in matches), matches
