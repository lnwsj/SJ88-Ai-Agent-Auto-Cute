"""Lightweight Local MCP Server (JSON-RPC 2.0 over stdio, zero extra dependencies) for SJ88 AutoCute v5.

Lets any MCP-compatible AI Agent (Antigravity, Claude Desktop, Codex, Cursor, VS Code) invoke
SJ88 AutoCute tools directly with typed JSON arguments — zero PowerShell quoting/escaping issues!

Usage:
    py -3.11 scripts/mcp_server.py
"""
from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sj88_autocute.mcp.dispatch import _dispatch_tool  # noqa: E402
from sj88_autocute.mcp.server import PROTOCOL_VERSION, SERVER_INFO, handle_rpc_request, main  # noqa: E402
from sj88_autocute.mcp.tools import TOOLS  # noqa: E402

__all__ = [
    "TOOLS",
    "SERVER_INFO",
    "PROTOCOL_VERSION",
    "handle_rpc_request",
    "main",
    "_dispatch_tool",
]

if __name__ == "__main__":
    raise SystemExit(main())
