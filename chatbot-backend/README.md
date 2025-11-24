# Market Intelligence Chatbot Backend

LangGraph-powered chatbot backend that connects to the MCP server for real-time market intelligence.

## 🎯 Features

- ✅ **Context-Aware Conversations**: Remembers conversation history using LangGraph's MemorySaver
- ✅ **Real-Time Market Data**: Connects to MCP server for live stock prices, news, and analysis
- ✅ **Agentic Workflow**: Uses LangGraph for intelligent tool selection and reasoning
- ✅ **RESTful API**: FastAPI endpoints for easy integration
- ✅ **Streaming Responses** ⭐: Real-time token-by-token streaming like ChatGPT (Server-Sent Events)
- ✅ **Session Management**: Maintains separate conversations per user
- ✅ **Tool Verification**: Returns which MCP tools were actually used
- ✅ **Production Ready**: Proper logging, error handling, and async operations

## 🚀 Quick Start

### Prerequisites

- Python 3.11 or higher
- `uv` package manager (recommended) or `pip`
- OpenAI API key
- MCP server running or available at `../mcp_server.py`

### Installation

#### Option 1: Using uv (Fast!)

```bash
# Navigate to chatbot-backend directory
cd chatbot-backend

# Create virtual environment
uv venv

# Activate virtual environment
source .venv/bin/activate  # macOS/Linux
# OR
.venv\Scripts\activate  # Windows

# Install dependencies
uv pip install -r requirements.txt
```

#### Option 2: Using pip

```bash
cd chatbot-backend

# Create virtual environment
python -m venv .venv

# Activate
source .venv/bin/activate  # macOS/Linux

# Install dependencies
pip install -r requirements.txt
```

### Configuration

1. **Copy environment template:**
   ```bash
   cp .env.example .env
   ```

2. **Edit `.env` and add your OpenAI API key:**
   ```bash
   OPENAI_API_KEY=sk-your-actual-key-here
   ```

   Get your API key from: https://platform.openai.com/api-keys

3. **Verify MCP server path** (optional):
   ```bash
   # Default is ../mcp_server.py
   # Adjust MCP_SERVER_PATH in .env if needed
   ```

### Running the Chatbot

```bash
# Make sure you're in chatbot-backend directory with venv activated
python main.py

# Or using uvicorn directly
uvicorn main:app --host 0.0.0.0 --port 8080 --reload
```

You should see:
```
🚀 Starting Market Intelligence Chatbot Backend...
✅ Agent initialized successfully
🎯 Ready to handle requests!
INFO:     Uvicorn running on http://0.0.0.0:8080
```

## 📡 API Endpoints

### POST /query

Send a message to the chatbot and get an AI-powered response (non-streaming).

**Request:**
```bash
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What is Apple stock trading at right now?"
  }'
```

**With Session ID (for context):**
```bash
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What is Apple stock trading at?",
    "session_id": "user-123"
  }'

# Follow-up in same session
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{
    "message": "How does that compare to yesterday?",
    "session_id": "user-123"
  }'
```

**Response:**
```json
{
  "response": "Apple (AAPL) is currently trading at $178.25, up $0.75 (+0.42%) from yesterday's close of $177.50. The stock has a market cap of $2.8 trillion.",
  "session_id": "user-123"
}
```

### POST /stream ⭐ NEW - Streaming Endpoint

**Real-time streaming responses** like ChatGPT! Responses are streamed token by token.

```bash
# Stream responses in real-time
curl -N -X POST http://localhost:8080/stream \
  -H "Content-Type: application/json" \
  -d '{"message": "What is Apple stock price?"}'
```

**Response Format (Server-Sent Events):**
```
event: message
data: {"type": "tool_call", "tool": "get_stock_price", "args": {"symbol": "AAPL"}}

event: message
data: {"type": "tool_executing", "message": "Fetching data..."}

event: message
data: {"type": "token", "content": "Apple "}

event: message
data: {"type": "token", "content": "(AAPL) "}

event: message
data: {"type": "token", "content": "is "}

event: message
data: {"type": "done", "tools_used": ["get_stock_price"], "session_id": "xxx"}
```

**Event Types:**
- `tool_call` - Agent decides to use a tool
- `tool_executing` - Tools are fetching data
- `token` - Individual response tokens (real-time!)
- `done` - Final summary with tools_used
- `error` - If something goes wrong

**Test with Python:**
```bash
# Run the interactive test
cd chatbot-backend
python test_streaming.py

# Or use the simple shell script
./test_stream.sh
```

### GET /health

Health check endpoint.

```bash
curl http://localhost:8080/health
```

**Response:**
```json
{
  "status": "healthy",
  "service": "Market Intelligence Chatbot",
  "agent_ready": true
}
```

### GET /

Service information.

```bash
curl http://localhost:8080/
```

### GET /docs

Interactive API documentation (Swagger UI).

Open in browser: http://localhost:8080/docs

## 🧠 Architecture

```
┌─────────────────────────────────────────────┐
│         FastAPI Application (main.py)       │
│  ┌────────────┐         ┌────────────┐    │
│  │ POST /query│         │ GET /health│    │
│  └──────┬─────┘         └────────────┘    │
│         │                                  │
│         v                                  │
│  ┌──────────────────────────────────────┐ │
│  │   MarketIntelligenceAgent            │ │
│  │   (LangGraph + MemorySaver)          │ │
│  │                                       │ │
│  │  ┌─────────┐      ┌──────────────┐  │ │
│  │  │ Agent   │◄────►│ Tools Node   │  │ │
│  │  │ Node    │      │              │  │ │
│  │  └─────────┘      └──────┬───────┘  │ │
│  │                          │          │ │
│  └──────────────────────────┼──────────┘ │
│                             │            │
└─────────────────────────────┼────────────┘
                              │
                              v
                    ┌──────────────────┐
                    │  MCP Client      │
                    │  (stdio)         │
                    └────────┬─────────┘
                             │
                             v
                    ┌──────────────────┐
                    │  MCP Server      │
                    │  (mcp_server.py) │
                    │                  │
                    │  5 Market Tools  │
                    └──────────────────┘
```

### Components

1. **FastAPI Application** (`main.py`):
   - HTTP server with REST endpoints
   - Request/response validation
   - Lifecycle management

2. **LangGraph Agent** (`agent/graph.py`):
   - Agentic workflow with OpenAI
   - Tool calling and reasoning
   - Memory for context preservation

3. **MCP Client** (`mcp_client/client.py`):
   - Connects to MCP server via stdio
   - Converts MCP tools to OpenAI format
   - Handles tool execution

4. **State Management** (`agent/state.py`):
   - Defines conversation state schema
   - Message history with LangGraph annotations

## 💬 Example Conversations

### Basic Query
```bash
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{"message": "What is Tesla stock price?"}'
```

### With Context
```bash
# First message
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Compare Apple and Microsoft",
    "session_id": "demo-session"
  }'

# Follow-up (remembers context)
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Which one has better P/E ratio?",
    "session_id": "demo-session"
  }'
```

### Market News
```bash
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{"message": "Give me the latest tech stock news"}'
```

### Historical Data
```bash
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{"message": "Show me Apple stock performance over the last month"}'
```

## 🔧 Configuration Options

### Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `OPENAI_API_KEY` | ✅ Yes | - | Your OpenAI API key |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | Model to use (gpt-4o-mini, gpt-4, etc.) |
| `MCP_MODE` | No | `local` | MCP connection mode (only `local` supported now) |
| `MCP_SERVER_PATH` | No | `../mcp_server.py` | Path to MCP server script |
| `PYTHON_PATH` | No | `python` | Python executable for MCP server |
| `PORT` | No | `8080` | Server port |
| `LOG_LEVEL` | No | `INFO` | Logging level |

### Model Selection

Choose based on your needs:
- **gpt-4o-mini** (recommended): Fast, cost-effective, great for most queries
- **gpt-4o**: More capable, better reasoning
- **gpt-4-turbo**: Balanced performance and cost
- **gpt-4**: Most capable, higher cost

## 📦 Dependencies

Core dependencies:
- `fastapi` - Web framework
- `uvicorn` - ASGI server
- `langchain` - LLM framework
- `langchain-openai` - OpenAI integration
- `langgraph` - Agentic workflows
- `mcp` - Model Context Protocol client
- `pydantic` - Data validation

See `requirements.txt` for complete list with versions.

## 🐛 Troubleshooting

### "OPENAI_API_KEY environment variable is required"
**Solution**: Make sure you've added your OpenAI API key to `.env` file.

### "Agent not initialized"
**Solution**: Check that the MCP server path is correct and accessible.

### "Failed to connect to MCP server"
**Solution**: 
- Verify `MCP_SERVER_PATH` points to the correct location
- Ensure MCP server dependencies are installed
- Check that `NEWS_API_KEY` is set in parent `.env` if using news features

### MCP Connection Issues
**Solution**:
- Make sure you're using the same virtual environment for both services
- Try absolute path for `MCP_SERVER_PATH`: `/Users/username/.../mcp_server.py`
- Check `PYTHON_PATH` points to the correct Python executable

### Port Already in Use
**Solution**: Change the port in `.env` or use a different port:
```bash
PORT=8081 python main.py
```

## 🧪 Testing

### Manual Testing
```bash
# Test health endpoint
curl http://localhost:8080/health

# Test basic query
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{"message": "Hello!"}'

# Test with market data
curl -X POST http://localhost:8080/query \
  -H "Content-Type: application/json" \
  -d '{"message": "What is AAPL trading at?"}'
```

### Interactive Testing
Use the Swagger UI at http://localhost:8080/docs for interactive API testing.

## 🚢 Deployment

### Railway

1. **Install Railway CLI:**
   ```bash
   npm install -g @railway/cli
   ```

2. **Login and deploy:**
   ```bash
   railway login
   cd chatbot-backend
   railway init
   railway up
   ```

3. **Set environment variables:**
   ```bash
   railway variables set OPENAI_API_KEY=your_key
   railway variables set NEWS_API_KEY=your_news_key
   ```

### Docker (Future)

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["python", "main.py"]
```

## 📝 Project Structure

```
chatbot-backend/
├── agent/
│   ├── __init__.py
│   ├── state.py           # Agent state schema
│   └── graph.py           # LangGraph agent implementation
├── mcp_client/
│   ├── __init__.py
│   └── client.py          # MCP client wrapper
├── main.py                # FastAPI application
├── requirements.txt       # Dependencies
├── .env.example          # Environment template
├── .env                  # Your configuration (gitignored)
├── .gitignore           # Git ignore rules
└── README.md            # This file
```

## 🎓 How It Works

1. **User sends a message** via POST /query
2. **FastAPI receives** and validates the request
3. **LangGraph agent** processes the message:
   - Agent node decides what to do
   - If data needed, calls MCP tools
   - Tools node executes via MCP client
   - Results flow back to agent
   - Agent formulates response
4. **Response returned** to user
5. **Context saved** in MemorySaver for future messages

## 🌟 Key Features Explained

### Context Preservation
The chatbot remembers conversation history using LangGraph's MemorySaver:
- Each session has a unique `thread_id`
- Previous messages are maintained
- Follow-up questions work naturally

### Agentic Behavior
The agent autonomously:
- Decides when to use tools
- Selects appropriate tools
- Chains multiple tool calls
- Synthesizes information

### MCP Integration
Tools are provided by the MCP server:
- Clean separation of concerns
- Reusable tool definitions
- Easy to extend

## 🤝 Contributing

This is an internship assignment project. Feedback and suggestions welcome!

## 📄 License

Educational project for internship selection process.

---

**Next Steps**: Deploy to Railway/Render and share the public URL! 🚀

