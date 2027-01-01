"""MCP client for connecting to the MCP Server and invoking tools."""

import json
import logging
from typing import Any, Dict, List, Optional

import httpx

from agent.config import settings

logger = logging.getLogger(__name__)


class MCPTool:
    """Represents an MCP tool with its schema."""

    def __init__(self, name: str, description: str, input_schema: Dict[str, Any]):
        self.name = name
        self.description = description
        self.input_schema = input_schema

    def to_openai_function(self) -> Dict[str, Any]:
        """Convert MCP tool schema to OpenAI function calling format."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema,
            },
        }


class MCPClient:
    """Client for interacting with MCP Server over HTTP."""

    def __init__(self, endpoint_url: str):
        self.endpoint_url = endpoint_url
        self.tools: List[MCPTool] = []
        self.client = httpx.AsyncClient(timeout=settings.request_timeout)

    async def initialize(self) -> None:
        """Connect to MCP Server and discover available tools."""
        try:
            logger.info(f"Initializing MCP client, connecting to {self.endpoint_url}")

            # Send tools/list request
            request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}

            response = await self.client.post(self.endpoint_url, json=request)
            response.raise_for_status()

            data = response.json()

            if "error" in data:
                raise RuntimeError(
                    f"MCP Server error: {data['error'].get('message', 'Unknown error')}"
                )

            tools_data = data.get("result", {}).get("tools", [])

            for tool_data in tools_data:
                tool = MCPTool(
                    name=tool_data["name"],
                    description=tool_data.get("description", ""),
                    input_schema=tool_data.get("inputSchema", {}),
                )
                self.tools.append(tool)

            logger.info(f"Discovered {len(self.tools)} MCP tools: {[t.name for t in self.tools]}")

        except Exception as e:
            logger.error(f"Failed to initialize MCP client: {e}")
            raise

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute an MCP tool with the given arguments."""
        try:
            logger.info(f"Calling MCP tool '{tool_name}' with arguments: {arguments}")

            # Send tools/call request
            request = {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            }

            response = await self.client.post(self.endpoint_url, json=request)
            response.raise_for_status()

            data = response.json()

            if "error" in data:
                error_info = data["error"]
                logger.error(f"MCP tool error: {error_info}")
                return {
                    "isError": True,
                    "errorCode": error_info.get("code", "TOOL_EXECUTION_FAILED"),
                    "errorMessage": error_info.get("message", "Tool execution failed"),
                }

            result = data.get("result", {})
            content = result.get("content", [])

            # A tools/call request can succeed at the JSON-RPC transport layer
            # while the tool itself fails. Honor the standard MCP isError flag
            # and extract the structured error serialized in text content.
            if result.get("isError"):
                error_payload: Dict[str, Any] = {}
                if content and isinstance(content[0], dict):
                    text = content[0].get("text", "")
                    try:
                        parsed = json.loads(text)
                        if isinstance(parsed, dict):
                            error_payload = parsed
                    except (json.JSONDecodeError, TypeError):
                        error_payload = {"errorMessage": text}

                error_code = error_payload.get(
                    "errorCode", "TOOL_EXECUTION_FAILED"
                )
                error_message = error_payload.get(
                    "errorMessage", "Tool execution failed"
                )
                logger.error(
                    "MCP tool '%s' failed: %s - %s",
                    tool_name,
                    error_code,
                    error_message,
                )
                return {
                    "isError": True,
                    "errorCode": error_code,
                    "errorMessage": error_message,
                }

            logger.info(f"MCP tool '{tool_name}' completed successfully")
            return {"isError": False, "content": content}

        except httpx.HTTPError as e:
            logger.error(f"HTTP error calling MCP tool '{tool_name}': {e}")
            return {
                "isError": True,
                "errorCode": "TOOL_EXECUTION_FAILED",
                "errorMessage": f"HTTP error: {str(e)}",
            }
        except Exception as e:
            logger.error(f"Unexpected error calling MCP tool '{tool_name}': {e}")
            return {
                "isError": True,
                "errorCode": "TOOL_EXECUTION_FAILED",
                "errorMessage": f"Unexpected error: {str(e)}",
            }

    def get_tools_for_openai(self) -> List[Dict[str, Any]]:
        """Get tools in OpenAI function-calling format.

        `userId` remains part of the MCP create_ticket contract for non-agent
        clients, but it is intentionally hidden from the LLM. AgentHandler
        injects the authenticated request user id immediately before calling
        MCP, preventing fabricated UUIDs.
        """
        openai_tools: List[Dict[str, Any]] = []
        for tool in self.tools:
            # Deep-copy because the MCP-discovered schema is retained for the
            # lifetime of the service.
            converted = json.loads(json.dumps(tool.to_openai_function()))
            if tool.name == "create_ticket":
                function = converted["function"]
                parameters = function.get("parameters", {})
                parameters.get("properties", {}).pop("userId", None)
                parameters["required"] = [
                    field
                    for field in parameters.get("required", [])
                    if field != "userId"
                ]
                function["description"] = (
                    f"{function.get('description', '')}. The authenticated user "
                    "ID is supplied automatically; never ask for or invent it."
                )
            openai_tools.append(converted)
        return openai_tools

    async def close(self) -> None:
        """Close the HTTP client."""
        await self.client.aclose()


# Global MCP client instance
mcp_client = MCPClient(settings.mcp_endpoint_url)
