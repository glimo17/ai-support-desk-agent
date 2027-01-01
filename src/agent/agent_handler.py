"""Agent conversation turn handler with Azure OpenAI or Ollama and MCP integration."""

import json
import logging
from typing import List

from openai import AsyncOpenAI, AsyncAzureOpenAI

from agent.config import settings
from agent.conversation_store import conversation_store
from agent.instructions import AGENT_SYSTEM_PROMPT
from agent.mcp_client import mcp_client
from agent.models import AgentTurnRequest, AgentTurnResponse, ToolInvocation

logger = logging.getLogger(__name__)


class AgentHandler:
    """Handles agent conversation turns with NLU and tool orchestration."""

    def __init__(self):
        if settings.llm_provider == "azure":
            logger.info("Initializing with Azure OpenAI")
            self.openai_client = AsyncAzureOpenAI(
                azure_endpoint=settings.azure_openai_endpoint,
                api_key=settings.azure_openai_api_key,
                api_version="2024-10-21",
            )
            self.model_name = settings.azure_openai_deployment_name
        else:  # ollama
            logger.info(f"Initializing with Ollama at {settings.ollama_base_url}")
            self.openai_client = AsyncOpenAI(
                base_url=f"{settings.ollama_base_url}/v1",
                api_key="ollama",  # Ollama doesn't require a real key
            )
            self.model_name = settings.ollama_model

    async def process_turn(self, request: AgentTurnRequest) -> AgentTurnResponse:
        """Process a conversation turn: understand intent, execute tools, compose reply."""
        try:
            # Add user message to conversation history
            conversation_store.add_message(
                request.conversation_id, role="user", content=request.message
            )

            # Get conversation history
            history = conversation_store.get_history(request.conversation_id)

            # Build messages with system prompt and history
            messages = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}] + history

            # Get available tools from MCP client
            tools = mcp_client.get_tools_for_openai()

            logger.info(
                f"Processing turn for conversation {request.conversation_id} with {len(tools)} tools available"
            )

            # Call LLM with function calling
            response = await self.openai_client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                tools=tools if tools else None,
                tool_choice="auto" if tools else None,
            )

            assistant_message = response.choices[0].message
            tool_invocations: List[ToolInvocation] = []

            # Check if model wants to call tools
            if assistant_message.tool_calls:
                logger.info(
                    f"Model requested {len(assistant_message.tool_calls)} tool call(s)"
                )

                # Execute each tool call
                tool_results = []
                for tool_call in assistant_message.tool_calls:
                    tool_name = tool_call.function.name
                    arguments_str = tool_call.function.arguments
                    arguments = json.loads(arguments_str)

                    logger.info(f"Executing tool: {tool_name}")

                    # Call MCP tool
                    result = await mcp_client.call_tool(tool_name, arguments)

                    # Build tool result message
                    if result.get("isError"):
                        result_content = json.dumps(
                            {
                                "error": result.get("errorCode"),
                                "message": result.get("errorMessage"),
                            }
                        )
                        result_summary = (
                            f"Error: {result.get('errorCode')} - {result.get('errorMessage')}"
                        )
                    else:
                        result_content = json.dumps(result.get("content", []))
                        result_summary = f"Success: Tool executed successfully"

                    tool_results.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": result_content,
                        }
                    )

                    # Record tool invocation
                    tool_invocations.append(
                        ToolInvocation(
                            tool_name=tool_name,
                            arguments=arguments_str,
                            result_summary=result_summary,
                        )
                    )

                # Add assistant message with tool calls to history
                conversation_store.add_message(
                    request.conversation_id,
                    role="assistant",
                    content=assistant_message.content or "",
                )

                # Call model again with tool results to get final response
                messages_with_tools = messages + [
                    {
                        "role": "assistant",
                        "content": assistant_message.content,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                },
                            }
                            for tc in assistant_message.tool_calls
                        ],
                    }
                ] + tool_results

                final_response = await self.openai_client.chat.completions.create(
                    model=self.model_name,
                    messages=messages_with_tools,
                )

                final_reply = final_response.choices[0].message.content or "Tool executed."

            else:
                # No tool calls, use direct response
                final_reply = assistant_message.content or "I'm here to help with support tickets."

            # Add assistant reply to conversation history
            conversation_store.add_message(
                request.conversation_id, role="assistant", content=final_reply
            )

            logger.info(f"Turn completed for conversation {request.conversation_id}")

            return AgentTurnResponse(
                conversation_id=request.conversation_id,
                reply=final_reply,
                tool_invocations=tool_invocations,
            )

        except Exception as e:
            logger.error(f"Error processing turn: {e}", exc_info=True)
            raise


# Global agent handler instance
agent_handler = AgentHandler()
