"""Un serveur MCP trace. Lance par `mcp_client.py`, ou seul en stdio."""

import commun
from fastmcp import FastMCP

import traceable_agent as ta

mcp = FastMCP("documents")
mcp.tool(commun.lire)
mcp.tool(commun.additionner)

if __name__ == "__main__":
    ta.start("traces", service="mcp-documents")
    mcp.run(show_banner=False)
