"""Un serveur MCP trace. Lance par `mcp_client.py` en stdio, ou seul en HTTP :

    MCP_PORT=8765 uv run python examples/mcp_serveur.py
"""

import os

import commun
from fastmcp import FastMCP

import traceable_agent as ta

mcp = FastMCP("documents")
mcp.tool(commun.lire)
mcp.tool(commun.additionner)

if __name__ == "__main__":
    ta.start("traces", service="mcp-documents")
    if port := os.environ.get("MCP_PORT"):
        mcp.run(transport="http", host="127.0.0.1", port=int(port), show_banner=False)
    else:
        mcp.run(show_banner=False)
