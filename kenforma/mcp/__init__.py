"""
kenforma.mcp
============
Headless, zero-dependency stdio JSON-RPC 2.0 Model Context Protocol (MCP)
server for Kenforma (RFC-3).

Allows external AI agents (Claude, Gemini, Codex, local Ollama) to inspect,
verify, patch, and export Kenforma parts, assemblies, and drawings over
deterministic JSON-RPC tools without introducing any embedded LLM providers,
API keys, or UI docks (honoring #2715).
"""

from kenforma.mcp.server import (
    MCP_PROTOCOL_VERSION,
    TOOL_NAMES,
    KenformaMCPServer,
    WorkspaceJail,
    WorkspaceJailError,
    add_mcp_subparser,
    run_mcp_subcommand,
)

__all__ = [
    'MCP_PROTOCOL_VERSION',
    'TOOL_NAMES',
    'KenformaMCPServer',
    'WorkspaceJail',
    'WorkspaceJailError',
    'add_mcp_subparser',
    'run_mcp_subcommand',
]
