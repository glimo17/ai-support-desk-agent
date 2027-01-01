"""Agent conversation turn handler with Azure OpenAI or Ollama and MCP integration."""

import json
import logging
import re
from typing import Any, Dict, List

from openai import AsyncOpenAI, AsyncAzureOpenAI

from agent.config import settings
from agent.conversation_store import conversation_store
from agent.instructions import AGENT_SYSTEM_PROMPT
from agent.mcp_client import mcp_client
from agent.models import AgentTurnRequest, AgentTurnResponse, ToolInvocation

logger = logging.getLogger(__name__)


_SIMPLE_GREETING = re.compile(
    r"^\s*(hello|hi|hey|hola|buenas|buenos dias|buenos días|good morning|"
    r"good afternoon|good evening|thanks|thank you|gracias)[\s!,.?]*$",
    re.IGNORECASE,
)

_CREATE_INTENT = re.compile(
    r"\b(create|open|log|submit|raise|crear|abrir|registrar|generar|levantar)\b"
    r".{0,35}\b(ticket|support ticket|case|incidente|caso)\b|"
    r"\b(ticket|support ticket|case|incidente|caso)\b"
    r".{0,35}\b(create|open|log|submit|raise|crear|abrir|registrar|generar|levantar)\b",
    re.IGNORECASE,
)

_DETAIL_TERMS = (
    "title",
    "summary",
    "description",
    "priority",
    "título",
    "titulo",
    "resumen",
    "descripción",
    "descripcion",
    "prioridad",
)


def _is_simple_greeting(message: str) -> bool:
    """Return True only for a standalone greeting/thanks message."""
    return bool(_SIMPLE_GREETING.fullmatch(message))


def _can_create_ticket(history: List[Dict[str, Any]]) -> bool:
    """Determine whether this conversation contains explicit create intent.

    A follow-up containing missing ticket details is also allowed when the
    immediately preceding assistant message asked for those details.
    """
    user_messages = [
        str(item.get("content") or "")
        for item in history
        if item.get("role") == "user"
    ]
    if user_messages and _CREATE_INTENT.search(user_messages[-1]):
        return True

    previous_assistant = next(
        (
            str(item.get("content") or "").lower()
            for item in reversed(history[:-1])
            if item.get("role") == "assistant"
        ),
        "",
    )
    detail_term_count = sum(term in previous_assistant for term in _DETAIL_TERMS)
    return detail_term_count >= 2 and bool(user_messages)


def _missing_ticket_fields(history: List[Dict[str, Any]]) -> List[str]:
    """Return ticket fields that the user has not explicitly supplied.

    Requiring labeled details avoids letting a small model fabricate a title or
    description from a bare "create a ticket" request. The labels may be
    supplied across multiple turns after the agent asks for them.
    """
    user_text = "\n".join(
        str(item.get("content") or "")
        for item in history
        if item.get("role") == "user"
    )
    missing: List[str] = []
    if not re.search(
        r"\b(title|summary|título|titulo|resumen)\b\s*[:\-]?\s*\S+",
        user_text,
        re.IGNORECASE,
    ):
        missing.append("title")
    if not re.search(
        r"\b(description|details|descripción|descripcion|detalle|detalles)\b"
        r"\s*[:\-]?\s*\S+",
        user_text,
        re.IGNORECASE,
    ):
        missing.append("description")
    if not re.search(
        r"\b(low|medium|high|critical|baja|bajo|media|medio|alta|alto|crítica|critica|crítico|critico)\b",
        user_text,
        re.IGNORECASE,
    ):
        missing.append("priority")
    return missing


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

            # Handle standalone greetings deterministically. This prevents a
            # small local model from turning "hello" into an unintended tool
            # call, while still keeping the message in conversation history.
            if _is_simple_greeting(request.message):
                greeting_reply = (
                    "Hello! How can I help you with your support tickets today?"
                )
                conversation_store.add_message(
                    request.conversation_id,
                    role="assistant",
                    content=greeting_reply,
                )
                logger.info(
                    "Handled greeting without tools for conversation %s",
                    request.conversation_id,
                )
                return AgentTurnResponse(
                    conversation_id=request.conversation_id,
                    reply=greeting_reply,
                    tool_invocations=[],
                )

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
            tool_errors: List[str] = []
            policy_reply: str | None = None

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

                    # Enforce ticket-creation policy outside the model. The
                    # model cannot create a ticket from a greeting, a vague
                    # issue, or an explicit request that lacks required data.
                    record_invocation = True
                    if tool_name == "create_ticket" and not _can_create_ticket(history):
                        logger.warning(
                            "Blocked create_ticket without explicit user intent"
                        )
                        record_invocation = False
                        policy_reply = (
                            "I can help with that issue. If you want me to create "
                            "a ticket, please ask explicitly and provide a title, "
                            "description, and priority (Low, Medium, High, or Critical)."
                        )
                        result = {
                            "isError": True,
                            "errorCode": "EXPLICIT_INTENT_REQUIRED",
                            "errorMessage": "Explicit ticket-creation intent is required.",
                        }
                    elif tool_name == "create_ticket" and (
                        missing_fields := _missing_ticket_fields(history)
                    ):
                        logger.info(
                            "Deferred create_ticket; missing fields: %s",
                            missing_fields,
                        )
                        record_invocation = False
                        policy_reply = (
                            "I can create the ticket. Please provide the missing "
                            f"information: {', '.join(missing_fields)}. "
                            "Use a priority of Low, Medium, High, or Critical."
                        )
                        result = {
                            "isError": True,
                            "errorCode": "MISSING_TICKET_DETAILS",
                            "errorMessage": (
                                "Missing required information: "
                                + ", ".join(missing_fields)
                            ),
                        }
                    else:
                        # The authenticated user id is authoritative. Never
                        # trust or require a model-generated UUID.
                        if tool_name == "create_ticket":
                            arguments["userId"] = str(request.user_id)
                            arguments_str = json.dumps(arguments)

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
                        if record_invocation:
                            tool_errors.append(result_summary)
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

                    # Policy-deferred calls were never sent to MCP, so they are
                    # intentionally omitted from tool_invocations. This keeps
                    # Live Trace truthful: no MCP/DB steps for clarification.
                    if record_invocation:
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

                # Policy clarification takes precedence because no tool was
                # actually invoked. Otherwise, never let the model turn a
                # failed tool result into a success claim.
                if policy_reply:
                    final_reply = policy_reply
                elif tool_errors:
                    final_reply = (
                        "I couldn't complete the requested operation, so no "
                        "ticket data was changed. " + " ".join(tool_errors)
                    )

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
