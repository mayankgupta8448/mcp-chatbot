"""
Market Intelligence Chatbot Backend
FastAPI application with LangGraph agent and MCP integration.
"""

import os
import uuid
import json
from dotenv import load_dotenv
# Load environment variables
load_dotenv()

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from agent.graph import MarketIntelligenceAgent
from utils.rate_limiter import RateLimitPresets
from utils.redis_client import redis_client

# Configure logging
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Global agent instance
agent: MarketIntelligenceAgent = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.
    Handles startup and shutdown events.
    """
    global agent
    
    # Startup
    logger.info("🚀 Starting Market Intelligence Chatbot Backend...")
    
    try:
        # Get configuration
        openai_api_key = os.getenv("OPENAI_API_KEY")
        if not openai_api_key:
            raise ValueError("OPENAI_API_KEY environment variable is required")
        
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        
        # Get MCP transport protocol (stdio or http)
        mcp_transport = os.getenv("MCP_TRANSPORT_PROTOCOL", "stdio")
        
        logger.info(f"Configuration:")
        logger.info(f"  - Model: {model}")
        logger.info(f"  - MCP Transport: {mcp_transport}")
        
        if mcp_transport == "http":
            mcp_server_url = os.getenv("MCP_SERVER_URL")
            logger.info(f"  - MCP Server URL: {mcp_server_url}")
        
        # Initialize agent
        agent = MarketIntelligenceAgent(
            openai_api_key=openai_api_key,
            model=model,
            mcp_mode=mcp_transport
        )
        
        await agent.initialize()
        
        logger.info("✅ Agent initialized successfully")
        logger.info("🎯 Ready to handle requests!")
        
        yield
        
    except Exception as e:
        logger.error(f"❌ Failed to start application: {e}")
        raise
    
    # Shutdown
    logger.info("🛑 Shutting down...")
    
    if agent:
        await agent.cleanup()
        logger.info("✅ Agent cleaned up")
    
    logger.info("👋 Goodbye!")


# Initialize FastAPI app
app = FastAPI(
    title="Market Intelligence AI Chatbot",
    description="AI-powered market intelligence chatbot with real-time data",
    version="1.0.0",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Rate limiting middleware
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    """Apply rate limiting to all requests."""
    
    # Skip rate limiting for health check
    if request.url.path == "/health":
        return await call_next(request)
    
    # Get client identifier (IP address)
    client_ip = request.client.host
    
    # Determine rate limiter based on endpoint
    endpoint = request.url.path
    
    if endpoint == "/stream":
        rate_limiter = RateLimitPresets.STREAMING  # Stricter for streaming
    elif endpoint in ["/query", "/query/async"]:
        rate_limiter = RateLimitPresets.NORMAL  # Normal for regular queries
    else:
        rate_limiter = RateLimitPresets.LENIENT  # Lenient for other endpoints
    
    # Check rate limit
    allowed, info = rate_limiter.check_rate_limit(client_ip, endpoint)
    
    if not allowed:
        # Rate limited
        return JSONResponse(
            status_code=429,
            content={
                "error": "Rate limit exceeded",
                "message": f"Too many requests. Please try again in {info.get('retry_after', 60)} seconds.",
                "retry_after": info.get("retry_after"),
                "limit": rate_limiter.capacity,
                "window": "60 seconds"
            },
            headers={
                "Retry-After": str(info.get("retry_after", 60)),
                "X-RateLimit-Limit": str(rate_limiter.capacity),
                "X-RateLimit-Remaining": str(info.get("tokens_remaining", 0)),
                "X-RateLimit-Reset": str(info.get("reset_time", 0))
            }
        )
    
    # Add rate limit headers to response
    response = await call_next(request)
    response.headers["X-RateLimit-Limit"] = str(rate_limiter.capacity)
    response.headers["X-RateLimit-Remaining"] = str(info.get("tokens_remaining", 0))
    response.headers["X-RateLimit-Reset"] = str(info.get("reset_time", 0))
    
    return response


# Request/Response Models
class QueryRequest(BaseModel):
    """Request model for chat queries."""
    message: str = Field(
        ..., 
        min_length=1, 
        max_length=2000,
        description="User's message/question"
    )
    session_id: str | None = Field(
        None, 
        description="Optional session ID for conversation continuity"
    )
    
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "message": "What's the current price of Apple stock?",
                    "session_id": "user-123"
                }
            ]
        }
    }


class QueryResponse(BaseModel):
    """Response model for chat queries."""
    response: str = Field(..., description="AI assistant's response")
    session_id: str = Field(..., description="Session ID for this conversation")
    tools_used: list[str] | None = Field(
        None, 
        description="List of MCP tools that were called (for verification)"
    )
    
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "response": "Apple (AAPL) is currently trading at $178.25...",
                    "session_id": "user-123",
                    "tools_used": ["get_stock_price"]
                }
            ]
        }
    }


# API Endpoints
@app.get("/")
async def root():
    """Root endpoint with service information."""
    return {
        "service": "Market Intelligence AI Chatbot",
        "version": "1.0.0",
        "status": "running",
        "description": "AI-powered chatbot for market intelligence",
        "endpoints": {
            "query": "POST /query - Send a message to the chatbot",
            "health": "GET /health - Health check",
            "docs": "GET /docs - API documentation"
        }
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "Market Intelligence Chatbot",
        "agent_ready": agent is not None
    }


@app.post("/query", response_model=QueryResponse)
async def query(request: QueryRequest):
    """
    Process a user query and return AI response.
    
    The chatbot maintains conversation context using session_id.
    If no session_id is provided, a new one is generated.
    
    Features:
    - Context-aware responses
    - Real-time market data via MCP tools
    - Natural language understanding
    """
    try:
        # Validate agent is ready
        if agent is None:
            raise HTTPException(
                status_code=503,
                detail="Agent not initialized. Please try again later."
            )
        
        # Generate session ID if not provided
        session_id = request.session_id or str(uuid.uuid4())
        
        logger.info(
            f"Received query from session {session_id}: {request.message[:100]}"
        )
        
        # Invoke agent (now returns response and tools used)
        response, tools_used = await agent.invoke(request.message, session_id)
        
        logger.info(
            f"Responded to session {session_id}. Tools used: {tools_used}"
        )
        
        return QueryResponse(
            response=response,
            session_id=session_id,
            tools_used=tools_used if tools_used else None
        )
    
    except ValueError as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    
    except Exception as e:
        error_message = str(e)
        logger.error(f"Error processing query: {e}", exc_info=True)
        
        # Check for common OpenAI errors and provide helpful messages
        if "insufficient_quota" in error_message or "429" in error_message:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "OpenAI API quota exceeded",
                    "message": "Your OpenAI API key has insufficient credits. Please add credits to your OpenAI account at https://platform.openai.com/account/billing or use a different API key.",
                    "docs": "https://platform.openai.com/docs/guides/error-codes/api-errors"
                }
            )
        elif "invalid_api_key" in error_message or "401" in error_message:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "Invalid OpenAI API key",
                    "message": "Your OpenAI API key is invalid. Please check your .env file and ensure OPENAI_API_KEY is set correctly.",
                    "docs": "https://platform.openai.com/api-keys"
                }
            )
        else:
            raise HTTPException(
                status_code=500,
                detail="Internal server error. Please try again."
            )


@app.post("/stream")
async def stream_query(request: QueryRequest):
    """
    Stream AI responses in real-time (Server-Sent Events).
    
    This endpoint provides a ChatGPT-like streaming experience where
    responses are delivered token by token as they're generated.
    
    The stream sends JSON events with different types:
    - `tool_call`: When the agent decides to use a tool
    - `tool_executing`: When tools are fetching data
    - `token`: Individual response tokens/words
    - `done`: Final summary with tools_used
    - `error`: If something goes wrong
    
    Example usage:
    ```bash
    curl -N -X POST http://localhost:8080/stream \\
      -H "Content-Type: application/json" \\
      -d '{"message": "What is Apple stock price?"}'
    ```
    
    Returns:
        Server-Sent Events stream
    """
    try:
        # Validate agent is ready
        if agent is None:
            raise HTTPException(
                status_code=503,
                detail="Agent not initialized. Please try again later."
            )
        
        # Generate session ID if not provided
        session_id = request.session_id or str(uuid.uuid4())
        
        logger.info(
            f"Starting stream for session {session_id}: {request.message[:100]}"
        )
        
        async def event_generator():
            """Generate Server-Sent Events."""
            try:
                # Stream from agent
                async for chunk in agent.stream(request.message, session_id):
                    # Send each chunk as JSON
                    yield {
                        "event": "message",
                        "data": json.dumps(chunk)
                    }
                
                # Send final session_id
                yield {
                    "event": "session",
                    "data": json.dumps({"session_id": session_id})
                }
                
            except Exception as e:
                logger.error(f"Error in stream: {e}", exc_info=True)
                yield {
                    "event": "error",
                    "data": json.dumps({
                        "error": str(e),
                        "message": "Stream error occurred"
                    })
                }
        
        return EventSourceResponse(event_generator())
    
    except ValueError as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    
    except Exception as e:
        logger.error(f"Error starting stream: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="Failed to start stream. Please try again."
        )


if __name__ == "__main__":
    import uvicorn
    
    port = int(os.getenv("PORT", 8080))
    
    logger.info(f"Starting server on port {port}")
    
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=port,
        reload=False  # Set to True for development
    )

