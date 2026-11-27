"""Native local MCP server of SJ88 AutoCute; `scripts/mcp_server.py` is a thin launcher."""
from .dispatch import _dispatch_tool
from .server import PROTOCOL_VERSION, SERVER_INFO, handle_rpc_request, main
from .tools import TOOLS

__all__ = [
    "TOOLS",
    "SERVER_INFO",
    "PROTOCOL_VERSION",
    "handle_rpc_request",
    "main",
    "_dispatch_tool",
]
