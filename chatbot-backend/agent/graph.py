"""
LangGraph Agent Implementation
Market intelligence agent with MCP tools and memory.
"""

import json
import logging
from typing import Literal

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from .state import AgentState
from mcp_client.client import MCPClientWrapper
from utils.cache import ResponseCache

logger = logging.getLogger(__name__)


class MarketIntelligenceAgent:
    """
    LangGraph-based market intelligence agent.
    
    Features:
    - Connects to MCP server for market data tools
    - Uses OpenAI for reasoning
    - Maintains conversation context with MemorySaver
    - Agentic tool calling workflow
    """
    
    def __init__(
        self,
        openai_api_key: str,
        model: str = "gpt-4o-mini",
        mcp_mode: str = "local",
        use_redis: bool = True
    ):
        """
        Initialize the market intelligence agent.
        
        Args:
            openai_api_key: OpenAI API key
            model: OpenAI model to use (default: gpt-4o-mini)
            mcp_mode: MCP connection mode (default: local)
            use_redis: Use Redis for state persistence (default: True)
        """
        self.openai_api_key = openai_api_key
        self.model = model
        self.mcp_mode = mcp_mode
        
        # Initialize LLM
        self.llm = ChatOpenAI(
            model=self.model,
            temperature=0.7,
            api_key=self.openai_api_key
        )
        
        # MCP client and graph will be initialized in setup
        self.mcp_client: MCPClientWrapper = None
        self.graph = None
        
        # Always use MemorySaver - simpler and works reliably
        self.memory = MemorySaver()
        logger.info("Using in-memory state management")
        
        # Initialize response cache for MCP tool results
        self.cache = ResponseCache()
        logger.info("Response caching enabled")
        
        logger.info(f"Agent initialized with model: {model}")
    
    async def initialize(self):
        """
        Initialize MCP connection and build the LangGraph workflow.
        Must be called before using the agent.
        """
        try:
            # Initialize MCP client with transport protocol from mcp_mode
            self.mcp_client = MCPClientWrapper(transport_protocol=self.mcp_mode)
            await self.mcp_client.__aenter__()
            
            logger.info("MCP client connected successfully")
            
            # Build the graph
            self._build_graph()
            
            logger.info("Agent graph built successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize agent: {e}")
            raise
    
    def _build_graph(self):
        """Build the LangGraph workflow."""
        workflow = StateGraph(AgentState)
        
        # Add nodes
        workflow.add_node("agent", self._agent_node)
        workflow.add_node("tools", self._tools_node)
        
        # Set entry point
        workflow.set_entry_point("agent")
        
        # Add conditional edges
        workflow.add_conditional_edges(
            "agent",
            self._should_continue,
            {
                "continue": "tools",
                "end": END
            }
        )
        
        # Tools always go back to agent
        workflow.add_edge("tools", "agent")
        
        # Compile with memory
        self.graph = workflow.compile(checkpointer=self.memory)
        
        logger.info("Graph compiled with memory checkpointer")
    
    async def _agent_node(self, state: AgentState) -> dict:
        """
        Agent reasoning node.
        
        Uses LLM to decide what to do next - respond or use tools.
        """
        messages = state["messages"]
        
        try:
            # Get MCP tools in OpenAI format
            tools = self.mcp_client.get_tools_for_openai()
            
            # System message for context
            system_msg = SystemMessage(
                content="""You are a market intelligence AI assistant specializing in 
financial markets, stocks, and investment insights.

You have access to real-time market data tools. Use them to provide accurate, 
up-to-date information when users ask about:
- Stock prices and company information
- Market news and financial headlines
- Historical price data and trends
- Stock comparisons
- Market indices (S&P 500, NASDAQ, etc.)

Be concise but informative. Always use tools when you need current data.
Never make up stock prices or market data - always fetch real data using tools.

When presenting numbers, format them clearly (e.g., "$178.25" for prices, 
"$2.8T" for market cap)."""
            )
            
            # Prepare messages for LLM
            llm_messages = [system_msg] + messages
            
            # Bind tools to LLM and invoke
            llm_with_tools = self.llm.bind_tools(tools)
            response = await llm_with_tools.ainvoke(llm_messages)
            
            logger.info(
                f"Agent response: {response.content[:100] if response.content else 'tool_calls'}"
            )
            
            return {"messages": [response]}
            
        except Exception as e:
            logger.error(f"Error in agent node: {e}")
            raise
    
    def _should_continue(
        self, 
        state: AgentState
    ) -> Literal["continue", "end"]:
        """
        Decide whether to continue to tools or end.
        
        Args:
            state: Current agent state
            
        Returns:
            "continue" if there are tool calls, "end" otherwise
        """
        messages = state["messages"]
        last_message = messages[-1]
        
        # If LLM made tool calls, continue to tools node
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            logger.info(
                f"Agent wants to call {len(last_message.tool_calls)} tool(s)"
            )
            return "continue"
        
        # Otherwise, we're done
        logger.info("Agent finished - no more tool calls")
        return "end"
    
    async def _tools_node(self, state: AgentState) -> dict:
        """
        Execute tool calls via MCP.
        
        Calls the MCP server to execute requested tools and returns results.
        """
        messages = state["messages"]
        last_message = messages[-1]
        
        tool_messages = []
        
        try:
            # Execute each tool call
            for tool_call in last_message.tool_calls:
                tool_name = tool_call["name"]
                tool_args = tool_call["args"]
                tool_call_id = tool_call["id"]
                
                logger.info(f"Executing tool: {tool_name}")
                
                # Create cache key from tool name and args
                cache_key = f"tool:{tool_name}"
                
                try:
                    # Check cache first (synchronous call)
                    cached_result = self.cache.get(cache_key, **tool_args)
                    
                    if cached_result:
                        logger.info(f"✅ Cache HIT for {tool_name}")
                        tool_result = json.dumps(cached_result) if isinstance(cached_result, dict) else cached_result
                    else:
                        logger.info(f"❌ Cache MISS for {tool_name} - calling MCP")
                        
                        # Call tool via MCP
                        result = await self.mcp_client.call_tool(
                            tool_name, 
                            tool_args
                        )
                        
                        # MCP returns a result object with content
                        # Extract the actual content
                        if hasattr(result, 'content'):
                            # content is a list of content items
                            content_items = result.content
                            if content_items and len(content_items) > 0:
                                # Get the text from the first content item
                                tool_result = content_items[0].text
                            else:
                                tool_result = json.dumps({"error": "No content"})
                        else:
                            tool_result = json.dumps(result)
                        
                        # Parse result for caching
                        try:
                            result_data = json.loads(tool_result)
                            # Store in cache (synchronous call)
                            self.cache.set(cache_key, result_data, **tool_args)
                            logger.info(f"💾 Cached result for {tool_name}")
                        except json.JSONDecodeError:
                            # If result isn't JSON, cache as-is
                            self.cache.set(cache_key, tool_result, **tool_args)
                            logger.info(f"💾 Cached result for {tool_name}")
                    
                    logger.info(f"Tool {tool_name} result: {tool_result[:200]}")
                    
                except Exception as e:
                    logger.error(f"Tool {tool_name} failed: {e}")
                    tool_result = json.dumps({
                        "error": str(e),
                        "tool": tool_name
                    })
                
                # Create tool message
                tool_msg = ToolMessage(
                    content=tool_result,
                    tool_call_id=tool_call_id
                )
                tool_messages.append(tool_msg)
            
            return {"messages": tool_messages}
            
        except Exception as e:
            logger.error(f"Error in tools node: {e}")
            raise
    
    async def invoke(self, message: str, session_id: str) -> tuple[str, list[str]]:
        """
        Invoke the agent with a user message.
        
        Args:
            message: User's message
            session_id: Session ID for context management
            
        Returns:
            Tuple of (agent's response, list of tools used)
        """
        if self.graph is None:
            raise RuntimeError("Agent not initialized. Call initialize() first.")
        
        try:
            # Create config with session ID for memory
            config = {"configurable": {"thread_id": session_id}}
            
            logger.info(f"Processing message for session {session_id}: {message}")
            
            # Invoke the graph
            result = await self.graph.ainvoke(
                {
                    "messages": [HumanMessage(content=message)],
                    "session_id": session_id
                },
                config=config
            )
            
            # Extract final response
            final_message = result["messages"][-1]
            response = final_message.content
            
            # Extract tools used from message history
            tools_used = []
            for msg in result["messages"]:
                if hasattr(msg, "tool_calls") and msg.tool_calls:
                    for tool_call in msg.tool_calls:
                        tools_used.append(tool_call["name"])
            
            logger.info(f"Agent response: {response[:200]}")
            if tools_used:
                logger.info(f"Tools used: {tools_used}")
            
            return response, tools_used
            
        except Exception as e:
            logger.error(f"Error invoking agent: {e}")
            raise
    
    async def stream(
        self, 
        message: str, 
        session_id: str
    ):
        """
        Stream the agent's response token by token.
        
        Args:
            message: User's message
            session_id: Session ID for context management
            
        Yields:
            Dictionary chunks with response tokens and metadata
        """
        if self.graph is None:
            raise RuntimeError("Agent not initialized. Call initialize() first.")
        
        try:
            # Create config with session ID for memory
            config = {"configurable": {"thread_id": session_id}}
            
            logger.info(
                f"Streaming message for session {session_id}: {message}"
            )
            
            tools_used = []
            final_response = ""
            
            # Stream the graph execution
            async for event in self.graph.astream(
                {
                    "messages": [HumanMessage(content=message)],
                    "session_id": session_id
                },
                config=config
            ):
                # Process different types of events
                for node_name, node_output in event.items():
                    if node_name == "agent":
                        # Agent is thinking/responding
                        messages = node_output.get("messages", [])
                        if messages:
                            last_msg = messages[-1]
                            
                            # Check for tool calls
                            if hasattr(last_msg, "tool_calls") and last_msg.tool_calls:
                                for tool_call in last_msg.tool_calls:
                                    tool_name = tool_call["name"]
                                    tools_used.append(tool_name)
                                    
                                    # Notify about tool usage
                                    yield {
                                        "type": "tool_call",
                                        "tool": tool_name,
                                        "args": tool_call.get("args", {})
                                    }
                            
                            # Check for content (final response)
                            elif hasattr(last_msg, "content") and last_msg.content:
                                content = last_msg.content
                                final_response = content
                                
                                # Stream the content in chunks
                                # Simulate token-by-token streaming
                                words = content.split()
                                for i, word in enumerate(words):
                                    yield {
                                        "type": "token",
                                        "content": word + (" " if i < len(words) - 1 else "")
                                    }
                    
                    elif node_name == "tools":
                        # Tools are being executed
                        yield {
                            "type": "tool_executing",
                            "message": "Fetching data..."
                        }
            
            # Final summary
            yield {
                "type": "done",
                "tools_used": tools_used,
                "session_id": session_id
            }
            
            logger.info(f"Streaming complete for session {session_id}")
            if tools_used:
                logger.info(f"Tools used: {tools_used}")
            
        except Exception as e:
            logger.error(f"Error streaming response: {e}")
            yield {
                "type": "error",
                "error": str(e)
            }
    
    async def cleanup(self):
        """Cleanup resources."""
        try:
            if self.mcp_client:
                await self.mcp_client.__aexit__(None, None, None)
                logger.info("MCP client cleaned up")
        except Exception as e:
            logger.error(f"Error during cleanup: {e}")

