"""FastAPI application entry point for AI Support Desk Agent."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import JSONResponse

from agent.agent_handler import agent_handler
from agent.config import settings
from agent.mcp_client import mcp_client
from agent.models import (
    AgentTurnRequest,
    AgentTurnResponse,
    ErrorResponse,
    HealthResponse,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown events."""
    # Startup
    logger.info("Starting AI Support Desk Agent...")
    try:
        await mcp_client.initialize()
        logger.info("Agent startup complete")
    except Exception as e:
        logger.error(f"Failed to start agent: {e}")
        raise

    yield

    # Shutdown
    logger.info("Shutting down AI Support Desk Agent...")
    await mcp_client.close()
    await rag_client.close()
    logger.info("Agent shutdown complete")


# Create FastAPI application
app = FastAPI(
    title="AI Support Desk Agent",
    description="Python agent service using Azure OpenAI and MCP integration",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """Health check endpoint."""
    return HealthResponse(status="healthy")


@app.post(
    "/api/v1/agent/turns",
    response_model=AgentTurnResponse,
    status_code=status.HTTP_200_OK,
    tags=["Agent"],
)
async def process_agent_turn(request: AgentTurnRequest):
    """Process an agent conversation turn."""
    try:
        logger.info(
            f"Received turn request for conversation {request.conversation_id} from user {request.user_id}"
        )

        response = await agent_handler.process_turn(request)

        logger.info(f"Turn request completed for conversation {request.conversation_id}")

        return response

    except Exception as e:
        logger.error(f"Error processing agent turn: {e}", exc_info=True)

        error_response = ErrorResponse(
            error_code="AGENT_INTERNAL_ERROR",
            message="An internal error occurred while processing the request",
            details=str(e),
        )

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_response.model_dump(),
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "agent.main:app",
        host=settings.agent_host,
        port=settings.agent_port,
        log_level="info",
    )
