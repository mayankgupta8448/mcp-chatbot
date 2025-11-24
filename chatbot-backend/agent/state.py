"""
Agent State Schema
Defines the state structure for the LangGraph agent.
"""

from typing import Annotated
from typing_extensions import TypedDict

from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    """
    State schema for the market intelligence agent.
    
    Attributes:
        messages: List of conversation messages (automatically managed by LangGraph)
        session_id: Unique identifier for the conversation session
    """
    messages: Annotated[list, add_messages]
    session_id: str

