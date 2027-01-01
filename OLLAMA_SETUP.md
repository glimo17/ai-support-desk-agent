# Using Ollama with AI Support Desk Agent

This guide explains how to run the agent with Ollama instead of Azure OpenAI for fully local execution.

## Why Ollama?

- ✅ **Fully Local**: No cloud dependencies or API costs
- ✅ **Privacy**: All data stays on your machine
- ✅ **Fast**: No network latency
- ✅ **Free**: No API usage costs
- ✅ **Offline**: Works without internet connection

## Prerequisites

### Install Ollama

**Windows/Mac/Linux:**
Visit [ollama.com](https://ollama.com) and download the installer.

Or use command line:

**Windows (PowerShell):**
```powershell
winget install Ollama.Ollama
```

**Mac:**
```bash
brew install ollama
```

**Linux:**
```bash
curl -fsSL https://ollama.com/install.sh | sh
```

### Verify Installation

```bash
ollama --version
```

## Setup Steps

### 1. Start Ollama Service

**Windows/Mac:** Ollama starts automatically after installation.

**Linux:**
```bash
ollama serve
```

Verify it's running:
```bash
curl http://localhost:11434/api/tags
```

### 2. Pull a Model

Download a model (one-time setup):

**Recommended for this project:**
```bash
# Llama 3.2 (3B) - Fast, good for tool calling
ollama pull llama3.2

# OR Llama 3.1 (8B) - Better quality, slower
ollama pull llama3.1

# OR Mistral (7B) - Good balance
ollama pull mistral
```

Verify the model is installed:
```bash
ollama list
```

### 3. Configure Agent

Edit `.env` file:

```bash
# LLM Provider - Set to ollama
LLM_PROVIDER=ollama

# Ollama Configuration
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2

# MCP Server Configuration
MCP_ENDPOINT_URL=http://localhost:32000/mcp

# Agent Server Configuration
AGENT_PORT=8000
```

**Note**: If running in Docker, use `host.docker.internal` instead of `localhost`:
```bash
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

## Running the Agent

### Option 1: Local Development

```bash
# Activate virtual environment
python -m venv venv
source venv/bin/activate  # Mac/Linux
# or
venv\Scripts\activate  # Windows

# Install dependencies
pip install -e .

# Run the agent
python -m agent.main
```

### Option 2: Docker

Make sure Ollama is accessible from Docker. Update `docker-compose.yml`:

```yaml
agent:
  environment:
    LLM_PROVIDER: ollama
    OLLAMA_BASE_URL: http://host.docker.internal:11434
    OLLAMA_MODEL: llama3.2
```

Then run:
```bash
docker-compose up --build agent
```

## Testing

### Test Ollama Directly

```bash
curl http://localhost:11434/api/generate -d '{
  "model": "llama3.2",
  "prompt": "What is the capital of France?",
  "stream": false
}'
```

### Test Agent with Ollama

```bash
curl -X POST http://localhost:8000/api/v1/agent/turns \
  -H "Content-Type: application/json" \
  -d '{
    "conversationId": "550e8400-e29b-41d4-a716-446655440000",
    "userId": "550e8400-e29b-41d4-a716-446655440001",
    "message": "List all open tickets"
  }'
```

Expected: Agent responds with natural language reply and tool invocations.

## Recommended Models

| Model | Size | Speed | Quality | Tool Calling |
|-------|------|-------|---------|--------------|
| llama3.2 | 2GB | ⚡⚡⚡ | ⭐⭐⭐ | ✅ Good |
| llama3.1 | 4.7GB | ⚡⚡ | ⭐⭐⭐⭐ | ✅ Excellent |
| mistral | 4.1GB | ⚡⚡ | ⭐⭐⭐⭐ | ✅ Excellent |
| qwen2.5 | 4.4GB | ⚡⚡ | ⭐⭐⭐⭐ | ✅ Excellent |

**For this project, llama3.2 or llama3.1 are recommended.**

## Performance Tuning

### GPU Acceleration

Ollama automatically uses GPU if available (CUDA/Metal/ROCm).

Check GPU usage:
```bash
ollama ps
```

### Model Parameters

Adjust in `.env` or directly in code:

```python
# In agent_handler.py, you can add:
response = await self.openai_client.chat.completions.create(
    model=self.model_name,
    messages=messages,
    tools=tools,
    temperature=0.7,  # Lower = more deterministic
    max_tokens=1000,  # Limit response length
)
```

## Troubleshooting

### Ollama Not Running

**Symptom**: Agent fails with connection error

**Solution**:
```bash
# Check if Ollama is running
curl http://localhost:11434/api/tags

# If not, start it
ollama serve
```

### Model Not Found

**Symptom**: Agent fails with "model not found"

**Solution**:
```bash
# List installed models
ollama list

# Pull the model
ollama pull llama3.2
```

### Slow Response

**Symptom**: Agent takes 30+ seconds to respond

**Solutions**:
1. Use a smaller model (llama3.2 instead of llama3.1)
2. Ensure GPU is being used: `ollama ps`
3. Reduce max_tokens in agent configuration
4. Use a faster model like `mistral`

### Tool Calling Not Working

**Symptom**: Agent doesn't use tools, just responds with text

**Solutions**:
1. Use a model with better function calling (llama3.1, mistral)
2. Check agent logs for tool discovery errors
3. Verify MCP Server is running and reachable

### Docker Connection Issues

**Symptom**: Agent in Docker can't reach Ollama on host

**Solution**:
Update `.env` for Docker:
```bash
# For Docker on Windows/Mac
OLLAMA_BASE_URL=http://host.docker.internal:11434

# For Docker on Linux
OLLAMA_BASE_URL=http://172.17.0.1:11434
```

## Switching Between Azure and Ollama

Just change one variable in `.env`:

```bash
# Use Ollama
LLM_PROVIDER=ollama

# Use Azure OpenAI
LLM_PROVIDER=azure
```

The agent automatically uses the correct provider based on this setting.

## Performance Comparison

| Aspect | Azure OpenAI | Ollama (Local) |
|--------|--------------|----------------|
| **Setup** | Cloud account required | Local install |
| **Cost** | Pay per token | Free |
| **Speed** | 500-2000ms | 1000-5000ms (CPU) / 200-1000ms (GPU) |
| **Quality** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ |
| **Privacy** | Data sent to cloud | Fully local |
| **Availability** | Internet required | Offline OK |

## Next Steps

After setting up Ollama:

1. Test the agent standalone: `python -m agent.main`
2. Test with MCP Server running
3. Run full stack with Docker Compose
4. Experiment with different models
5. Tune temperature and max_tokens for your use case

## Resources

- [Ollama Documentation](https://github.com/ollama/ollama)
- [Model Library](https://ollama.com/library)
- [OpenAI Compatibility](https://github.com/ollama/ollama/blob/main/docs/openai.md)
- [Function Calling Guide](https://github.com/ollama/ollama/blob/main/docs/api.md#generate-a-chat-completion)

---

**Ollama Integration Status**: ✅ Complete and Ready
