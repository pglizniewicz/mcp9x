"""Host bridge of MCP9X: an MCP server in front of the MCP9X daemon."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("mcp9x-bridge")
except PackageNotFoundError:  # the package runs from a source tree
    __version__ = "0.0.0"
