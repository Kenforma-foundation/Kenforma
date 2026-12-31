# Kenforma MCP Quickstart (60-Second Agent Setup)

Kenforma ships a zero-dependency stdio JSON-RPC 2.0 MCP server (`kenforma mcp`) jailed to `--workspace <dir>`, with strict `allow_itar=False` enforcement on export tools.

## 1. Launch the MCP Server

```bash
kenforma mcp --workspace . --allow-occ
```

Omit `--allow-occ` if OpenCASCADE (`pythonocc-core`) is not installed — plain-tier tools (`inspect_part`, `render_annotated_views`, `diagnose_part`, `diagnose_assembly`, `optimize_part`, `kenforma_check`) work out of the box without OCC.

## 2. Client Configuration (60 Seconds)

### Claude Code

```bash
claude mcp add kenforma -- kenforma mcp --workspace . --allow-occ
```

### Cursor (`.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "kenforma": {
      "command": "kenforma",
      "args": ["mcp", "--workspace", ".", "--allow-occ"]
    }
  }
}
```

### Antigravity (`mcp_config.json`)

```json
{
  "mcpServers": {
    "kenforma": {
      "command": "kenforma",
      "args": ["mcp", "--workspace", ".", "--allow-occ"]
    }
  }
}
```

## 3. Five AI-Native CAD Tools

Pass `{"include_ai_native": true}` to `tools/list` (or read `result.ai_native_tools` returned on every `tools/list` call) to discover the 5 AI-native tools alongside the 209 engineering/CAD tools:

| Tool | Purpose |
|---|---|
| `inspect_part` | Build a `.kenforma` part and return shaded multi-view PNGs (`iso`, `front`, `top`, `right`, `section_z`) with 2D named-face callout projections plus `bbox_mm`, `volume_mm3`, `mass_kg`, `named_faces`, and `brep_valid`. |
| `render_annotated_views` | Render shaded multi-view PNGs with projected 2D named-face callout labels (`Pad.top`, `Block.bottom`, etc.) for visual verification. |
| `diagnose_part` | Return structured JSON `RecoveryHint` objects for fillet radius bounds, boolean/cut failures, sketch DOF issues, and Pint unit errors with ready-to-apply `patch_snippet` suggestions. |
| `diagnose_assembly` | Return structured JSON `RecoveryHint` objects for assembly clash penetration depth + unit separation vectors and mate residuals. |
| `optimize_part` | Run differentiable parametric SDF inverse-design optimization (`mode: "volume"` or `mode: "clearance"`) and emit converged `best_params` plus `--param KEY=VAL` CLI flags. |

### Example `tools/call`

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "inspect_part",
    "arguments": {
      "path": "examples/first_hour.kenforma",
      "views": ["iso", "top", "section_z"]
    }
  }
}
```

## 4. Sweepable Design Parameters (`--param KEY=VAL`)

Declare sweepable parameters in any `.kenforma` file with `part.param(...)`:

```python
boss_r = part.param('boss_r', 12.0 * mm, bounds=(5.0 * mm, 25.0 * mm))
```

Override them from the CLI or after `optimize_part`:

```bash
kenforma check part.kenforma --param boss_r=15mm
kenforma run part.kenforma --param boss_r=15mm --param count=6
kenforma export part.kenforma --format step --out out/part.step --param boss_r=15mm
```
