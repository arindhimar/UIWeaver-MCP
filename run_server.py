"""UIWeaver MCP — Wrapper script for Claude Desktop."""

import sys
import os

# Ensure the project root is on the path
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from uiweaver_mcp.server import mcp

if __name__ == "__main__":
    mcp.run()
