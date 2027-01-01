"""Data models for agent HTTP API."""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class AgentTurnRequest(BaseModel):
    """Request model for agent conversation turn."""

    conversation_id: UUID = Field(..., description="Unique conversation identifier")
    user_id: UUID = Field(..., description="User who sent the message")
    message: str = Field(..., min_length=1, max_length=2000, description="User message")


class ToolInvocation(BaseModel):
    """Details of a tool invocation during the agent turn."""

    tool_name: str = Field(..., description="Name of the MCP tool invoked")
    arguments: str = Field(..., description="JSON string of tool arguments")
    result_summary: str = Field(..., description="Summary of tool execution result")


class AgentTurnResponse(BaseModel):
    """Response model for agent conversation turn."""

    conversation_id: UUID = Field(..., description="Conversation identifier")
    reply: str = Field(..., description="Agent's natural language response")
    tool_invocations: List[ToolInvocation] = Field(
        default_factory=list, description="Tools invoked during this turn"
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow, description="Timestamp of response"
    )


class ErrorResponse(BaseModel):
    """Standard error response model."""

    error_code: str = Field(..., description="Machine-readable error code")
    message: str = Field(..., description="Human-readable error message")
    details: Optional[str] = Field(None, description="Additional error details")


class HealthResponse(BaseModel):
    """Health check response model."""

    status: str = Field(default="healthy", description="Service health status")
