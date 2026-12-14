"""Deterministic mock MCP server with two text tools."""

from mcp.server.mcpserver import MCPServer


def build_mcp_server() -> MCPServer:
    server = MCPServer("mock-mcp")

    @server.tool()
    def word_count(text: str) -> int:
        """Count whitespace-separated words."""
        return len(text.split())

    @server.tool()
    def reverse(text: str) -> str:
        """Reverse the characters of the text."""
        return text[::-1]

    return server
