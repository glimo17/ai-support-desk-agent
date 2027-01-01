# AI Support Desk Agent

Python agent service using Azure OpenAI and MCP (Model Context Protocol) integration for the AI Support Desk PoC.

## Overview

This service acts as an AI-powered support agent that:
- Understands user support requests in natural language
- Invokes MCP tools to manage support tickets
- Provides conversational responses with tool execution details
- Maintains conversation history for context-aware interactions

## Architecture

- **Framework**: FastAPI (Python 3.12+)
- **AI Model**: Azure OpenAI (GPT-4o or compatible)
- **Tool Integration**: MCP Server over HTTP (JSON-RPC 2.0)
- **Conversation Storage**: In-memory (MVP scope)

## Prerequisites

- Python 3.12 or higher
- Azure OpenAI account with deployed model
- Running MCP Server (ai-support-desk-mcp)

## Installation

1. Clone the repository:
```bash
git clone https://github.com/glimo17/ai-support-desk-agent.git
cd ai-support-desk-agent
```

2. Create and activate a virtual environment:
```bash
python -m venv venv
# On Windows
venv\Scripts\activate
# On macOS/Linux
source venv/bin/activate
```

3. Install dependencies:
```bash
pip install -e .
```

For development with testing tools:
```bash
pip install -e ".[dev]"
```

## Configuration

1. Copy the example environment file:
```bash
cp .env.example .env
```

2. Edit `.env` and configure the following variables:

### Azure OpenAI Configuration
- `AZURE_OPENAI_ENDPOINT`: Your Azure OpenAI resource endpoint (e.g., `https://your-resource.openai.azure.com/`)
- `AZURE_OPENAI_DEPLOYMENT_NAME`: Name of your deployed model (e.g., `gpt-4o`)
- `AZURE_OPENAI_API_KEY`: Your Azure OpenAI API key

### MCP Server Configuration
- `MCP_ENDPOINT_URL`: URL to the MCP Server endpoint (default: `http://localhost:32000/mcp`)

### Agent Server Configuration
- `AGENT_PORT`: Port for the agent HTTP server (default: `8000`)
- `AGENT_HOST`: Host binding (default: `0.0.0.0`)

## Running the Service

### Development Mode

Run with auto-reload:
```bash
uvicorn agent.main:app --reload --host 0.0.0.0 --port 8000
```

Or use the main module:
```bash
python -m agent.main
```

### Production Mode

```bash
uvicorn agent.main:app --host 0.0.0.0 --port 8000 --workers 1
```

The service will be available at `http://localhost:8000`

## API Endpoints

### Health Check
```http
GET /health
```

Returns service health status.

**Response:**
```json
{
  "status": "healthy"
}
```

### Process Agent Turn
```http
POST /api/v1/agent/turns
Content-Type: application/json

{
  "conversation_id": "550e8400-e29b-41d4-a716-446655440000",
  "user_id": "650e8400-e29b-41d4-a716-446655440001",
  "message": "I cannot connect to the VPN. Please create a high-priority ticket."
}
```

**Response:**
```json
{
  "conversation_id": "550e8400-e29b-41d4-a716-446655440000",
  "reply": "I've created a high-priority ticket for your VPN connection issue...",
  "tool_invocations": [
    {
      "tool_name": "create_ticket",
      "arguments": "{\"title\":\"VPN Connection Issue\",\"description\":\"User cannot connect to VPN\",\"priority\":\"High\",\"userId\":\"650e8400-e29b-41d4-a716-446655440001\"}",
      "result_summary": "Success: Tool executed successfully"
    }
  ],
  "created_at": "2024-01-15T10:30:00Z"
}
```

## Agent Capabilities

The agent can handle the following ticket operations:

1. **Create Ticket**: Creates a new support ticket with appropriate priority
2. **Get Ticket**: Retrieves details of a specific ticket by ID
3. **List Tickets**: Lists tickets with optional status or priority filters
4. **Update Ticket Status**: Changes the status of an existing ticket

### Example Prompts

- "Create a high-priority ticket: My laptop won't turn on"
- "Show me all open tickets"
- "What's the status of ticket abc123?"
- "Close ticket abc123"
- "List all critical priority tickets"

## Architecture Details

### Components

1. **main.py**: FastAPI application and HTTP endpoints
2. **agent_handler.py**: Core agent logic with Azure OpenAI integration
3. **mcp_client.py**: MCP Server client for tool discovery and invocation
4. **conversation_store.py**: In-memory conversation history management
5. **instructions.py**: Agent system prompt and behavioral guidelines
6. **models.py**: Pydantic models for request/response validation
7. **config.py**: Application configuration from environment variables

### Flow

```
User Request → FastAPI Endpoint → Agent Handler
                                        ↓
                        Azure OpenAI (intent + tool selection)
                                        ↓
                        MCP Client → MCP Server → API
                                        ↓
                        Azure OpenAI (compose reply with tool results)
                                        ↓
                        Response with reply + tool invocations
```

## Testing

Run tests with pytest (when implemented):
```bash
pytest
```

Run with coverage:
```bash
pytest --cov=agent --cov-report=html
```

## Docker Support

Build and run with Docker:
```bash
docker build -t ai-support-desk-agent .
docker run -p 8000:8000 --env-file .env ai-support-desk-agent
```

## Troubleshooting

### MCP Connection Issues

If the agent cannot connect to MCP Server:
1. Verify MCP Server is running: `curl http://localhost:32000/health`
2. Check `MCP_ENDPOINT_URL` in `.env` matches MCP Server address
3. Review agent startup logs for connection errors

### Azure OpenAI Issues

If Azure OpenAI calls fail:
1. Verify credentials in `.env` are correct
2. Ensure the deployment name matches your Azure OpenAI deployment
3. Check Azure OpenAI service quotas and rate limits

### Tool Execution Errors

If tools fail to execute:
1. Check MCP Server logs for tool execution errors
2. Verify API service is running and accessible from MCP Server
3. Ensure API authentication key is configured correctly

## Development

### Project Structure

```
ai-support-desk-agent/
├── src/
│   └── agent/
│       ├── __init__.py
│       ├── main.py              # FastAPI application
│       ├── agent_handler.py     # Agent conversation logic
│       ├── mcp_client.py        # MCP Server client
│       ├── conversation_store.py # Conversation history
│       ├── instructions.py      # Agent prompts
│       ├── models.py            # Pydantic models
│       └── config.py            # Configuration
├── tests/                       # Test files
├── pyproject.toml              # Python project metadata
├── .env.example                # Example environment file
└── README.md                   # This file
```

## License

This is a Proof of Concept (PoC) project for demonstration purposes.

## Related Repositories

- [ai-support-desk-architecture](https://github.com/glimo17/ai-support-desk-architecture) - Architecture documentation
- [ai-support-desk-api](https://github.com/glimo17/ai-support-desk-api) - C# REST API
- [ai-support-desk-mcp](https://github.com/glimo17/ai-support-desk-mcp) - C# MCP Server
- [ai-support-desk-frontend](https://github.com/glimo17/ai-support-desk-frontend) - React frontend
- [ai-support-desk-infrastructure](https://github.com/glimo17/ai-support-desk-infrastructure) - Docker Compose orchestration
