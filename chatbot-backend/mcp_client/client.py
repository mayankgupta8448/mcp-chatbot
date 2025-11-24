"""
MCP Client Wrapper
Handles connection to MCP server via stdio or SSE.
"""

import os
import logging
from typing import Optional, Any
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

logger = logging.getLogger(__name__)


class MCPClientWrapper:
    """
    Wrapper for MCP client that connects to MCP server.
    
    Supports stdio mode (local subprocess) and http/sse mode (remote server).
    """
    
    def __init__(self, transport_protocol: str = "stdio"):
        """
        Initialize MCP client wrapper.
        
        Args:
            transport_protocol: Transport protocol - "stdio" for local or "http" for remote streamable-http
        """
        self.transport_protocol = transport_protocol
        self.session: Optional[ClientSession] = None
        self.tools_cache: Optional[list] = None
        self._context = None
        self._read = None
        self._write = None
        self._get_session_id = None  # For streamable-http transport
        
        logger.info(f"Initializing MCP client with {transport_protocol} transport")
    
    async def __aenter__(self):
        """Async context manager entry - establishes connection."""
        try:
            if self.transport_protocol == "stdio":
                # Local stdio connection - spawn MCP server as subprocess
                mcp_server_path = os.getenv(
                    "MCP_SERVER_PATH", 
                    "../mcp_server.py"  # Use original server for stdio
                )
                
                # Get Python executable from current environment
                python_path = os.getenv("PYTHON_PATH", "python")
                
                logger.info(f"Starting MCP server: {python_path} {mcp_server_path}")
                
                server_params = StdioServerParameters(
                    command=python_path,
                    args=[mcp_server_path],
                    env=None  # Inherit current environment
                )
                
                self._context = stdio_client(server_params)
                self._read, self._write = await self._context.__aenter__()
                
                # Create session
                self.session = ClientSession(self._read, self._write)
                await self.session.__aenter__()
                
                # Initialize the session
                init_result = await self.session.initialize()
                logger.info(f"MCP session initialized: {init_result}")
                
                # Cache available tools
                tools_result = await self.session.list_tools()
                self.tools_cache = tools_result.tools
                
                logger.info(
                    f"Connected to MCP server with {len(self.tools_cache)} tools"
                )
                
                return self
                
            elif self.transport_protocol == "http":
                # Remote streamable-http connection to HTTP MCP server
                mcp_server_url = os.getenv("MCP_SERVER_URL")
                
                if not mcp_server_url:
                    raise ValueError(
                        "MCP_SERVER_URL environment variable is required for HTTP transport"
                    )
                
                logger.info(f"Connecting to remote MCP server: {mcp_server_url}")
                
                self._context = streamablehttp_client(mcp_server_url)
                # streamablehttp_client returns (read, write, get_session_id)
                self._read, self._write, self._get_session_id = await self._context.__aenter__()
                
                # Create session
                self.session = ClientSession(self._read, self._write)
                await self.session.__aenter__()
                
                # Initialize the session
                init_result = await self.session.initialize()
                logger.info(f"MCP session initialized: {init_result}")
                
                # Cache available tools
                tools_result = await self.session.list_tools()
                self.tools_cache = tools_result.tools
                
                logger.info(
                    f"Connected to remote MCP server with {len(self.tools_cache)} tools"
                )
                
                return self
            else:
                raise ValueError(
                    f"Unsupported transport protocol: {self.transport_protocol}. "
                    f"Must be 'stdio' or 'http'"
                )
                
        except Exception as e:
            logger.error(f"Failed to connect to MCP server: {e}")
            raise
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup resources."""
        try:
            if self.session:
                await self.session.__aexit__(exc_type, exc_val, exc_tb)
                logger.info("MCP session closed")
            
            if self._context:
                await self._context.__aexit__(exc_type, exc_val, exc_tb)
                logger.info("MCP context closed")
                
        except Exception as e:
            logger.error(f"Error during MCP client cleanup: {e}")
    
    async def get_tools(self) -> list:
        """
        Get list of available tools from MCP server.
        
        Returns:
            List of tool definitions
        """
        if self.tools_cache is None:
            raise RuntimeError("MCP client not initialized. Use async with.")
        
        return self.tools_cache
    
    async def call_tool(self, tool_name: str, arguments: dict) -> Any:
        """
        Call a tool on the MCP server.
        
        Args:
            tool_name: Name of the tool to call
            arguments: Dictionary of arguments for the tool
        
        Returns:
            Tool execution result
        """
        if self.session is None:
            raise RuntimeError("MCP client not initialized. Use async with.")
        
        try:
            logger.info(f"Calling MCP tool: {tool_name} with args: {arguments}")
            
            result = await self.session.call_tool(tool_name, arguments)
            
            logger.info(f"Tool {tool_name} executed successfully")
            return result
            
        except Exception as e:
            logger.error(f"Error calling tool {tool_name}: {e}")
            raise
    
    def get_tools_for_openai(self) -> list[dict]:
        """
        Convert MCP tools to OpenAI function calling format.
        
        Returns:
            List of tool definitions in OpenAI format
        """
        if self.tools_cache is None:
            return []
        
        openai_tools = []
        
        for tool in self.tools_cache:
            openai_tool = {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.inputSchema
                }
            }
            openai_tools.append(openai_tool)
        
        return openai_tools

