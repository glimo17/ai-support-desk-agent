"""Agent conversation turn handler with Azure OpenAI or Ollama and MCP integration."""

import json
import logging
import re
from typing import Any, Dict, List

from openai import AsyncOpenAI, AsyncAzureOpenAI

from agent.config import settings
from agent.conversation_store import conversation_store
from agent.instructions import AGENT_SYSTEM_PROMPT, RAG_SYSTEM_PROMPT
from agent.mcp_client import mcp_client
from agent.rag_client import (
    RAGClientError,
    expand_query,
    format_context,
    rag_client,
    strip_untrusted_links,
)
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

_TICKET_CONTEXT = re.compile(
    r"\b(ticket|tickets|support ticket|support tickets|incidente|incidentes|caso|casos|"
    r"solicitud de soporte|solicitudes de soporte)\b",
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


def _has_ticket_context(message: str) -> bool:
    """True only when this turn explicitly refers to a ticket/support record."""
    return bool(_TICKET_CONTEXT.search(message))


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

            tool_invocations: List[ToolInvocation] = []

            # Knowledge/documentation questions use RAG directly and never
            # expose ticket-management tools to the model.
            knowledge_turn = settings.rag_enabled and not _has_ticket_context(request.message)
            if knowledge_turn:
                search_query = expand_query(request.message)
                rag_arguments = json.dumps(
                    {
                        "query": request.message,
                        "search_query": search_query,
                        "top_k": settings.rag_top_k,
                        "similarity_threshold": settings.rag_similarity_threshold,
                    },
                    ensure_ascii=False,
                )
                try:
                    rag_results = await rag_client.search(search_query)
                except RAGClientError as error:
                    reply = str(error)
                    tool_invocations.append(
                        ToolInvocation(
                            tool_name="rag_search",
                            arguments=rag_arguments,
                            result_summary=f"Error: RAG_UNAVAILABLE - {reply}",
                        )
                    )
                    conversation_store.add_message(
                        request.conversation_id, role="assistant", content=reply
                    )
                    return AgentTurnResponse(
                        conversation_id=request.conversation_id,
                        reply=reply,
                        tool_invocations=tool_invocations,
                    )

                sources = sorted(
                    {
                        str(result.get("repository") or result.get("source") or "unknown")
                        for result in rag_results
                    }
                )
                tool_invocations.append(
                    ToolInvocation(
                        tool_name="rag_search",
                        arguments=rag_arguments,
                        result_summary=(
                            f"Success: Retrieved {len(rag_results)} relevant chunk(s) "
                            f"from {', '.join(sources)}"
                        ),
                    )
                )
                context = format_context(rag_results)
                messages = [
                    {"role": "system", "content": RAG_SYSTEM_PROMPT},
                    {
                        "role": "system",
                        "content": "Retrieved RAG context:\n\n" + (context or "No relevant chunks were found."),
                    },
                ] + history
                tools = None
                logger.info(
                    "Processing RAG-grounded turn for conversation %s with %s chunks",
                    request.conversation_id,
                    len(rag_results),
                )
            else:
                # Ticket turns retain the MCP tool workflow.
                messages = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}] + history
                tools = mcp_client.get_tools_for_openai()
                logger.info(
                    "Processing ticket turn for conversation %s with %s tools available",
                    request.conversation_id,
                    len(tools),
                )

            # Call LLM with either RAG context (no tools) or ticket tools.
            response = await self.openai_client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                tools=tools if tools else None,
                tool_choice="auto" if tools else None,
                max_tokens=settings.llm_max_tokens,
                temperature=0.2,
            )

            assistant_message = response.choices[0].message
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
                    if not _has_ticket_context(request.message):
                        logger.warning(
                            "Blocked %s because the current turn has no ticket context",
                            tool_name,
                        )
                        record_invocation = False
                        policy_reply = (
                            "I can manage support tickets, but I don't have access to "
                            "the project's architecture documentation in this version. "
                            "The new RAG knowledge service is not connected to this "
                            "assistant yet."
                        )
                        result = {
                            "isError": True,
                            "errorCode": "OUT_OF_SCOPE_TOOL_CALL",
                            "errorMessage": "The turn does not request a ticket operation.",
                        }
                    elif tool_name == "create_ticket" and not _can_create_ticket(history):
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

                # A policy-deferred call never reached MCP. Return immediately
                # instead of spending a second model call on a synthetic error.
                if policy_reply and not tool_invocations:
                    conversation_store.add_message(
                        request.conversation_id,
                        role="assistant",
                        content=policy_reply,
                    )
                    logger.info(
                        "Turn completed without tools for conversation %s",
                        request.conversation_id,
                    )
                    return AgentTurnResponse(
                        conversation_id=request.conversation_id,
                        reply=policy_reply,
                        tool_invocations=[],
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
                    max_tokens=settings.llm_max_tokens,
                    temperature=0.2,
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
                # No function call: RAG turns use the grounded direct answer;
                # ticket turns use the model's conversational response.
                final_reply = strip_untrusted_links(
                    assistant_message.content or (
                        "I could not find enough relevant project documentation to answer that question."
                        if knowledge_turn
                        else "I'm here to help with support tickets."
                    )
                ) if knowledge_turn else (
                    assistant_message.content or "I'm here to help with support tickets."
                )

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
