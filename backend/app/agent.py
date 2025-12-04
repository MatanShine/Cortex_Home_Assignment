"""
Prototype: Multi-agent real estate asset manager assistant (LangGraph + OpenAI)

New Architecture:
- First node routes between: get_details, compare_data, general_knowledge
- Detail extraction nodes validate and route to thinking or general_knowledge
- Thinking node uses ReAct structure with tools
- DataObject abstraction tracks manipulations instead of exposing raw data

This module now focuses only on wiring the LangGraph graph, while the
domain and reasoning logic lives in dedicated modules:
- `data_objects.py`   – DataObject and data operations
- `utils.py`          – dataset loading, LLM helpers, and shared utilities
- `nodes.py`          – graph State, nodes, and routing helpers
"""

from __future__ import annotations

from langgraph.graph import StateGraph, START, END

from .nodes import (
    State,
    routing_node,
    get_details_node,
    compare_data_node,
    thinking_node,
    general_knowledge_node,
    route_after_routing,
    route_after_details,
    route_after_thinking,
)


# -----------------------------
# Build graph
# -----------------------------
graph = StateGraph(State)

# Add nodes
graph.add_node("routing", routing_node)
graph.add_node("get_details", get_details_node)
graph.add_node("compare_data", compare_data_node)
graph.add_node("thinking", thinking_node)
graph.add_node("general_knowledge", general_knowledge_node)

# Add edges
graph.add_edge(START, "routing")
graph.add_conditional_edges("routing", route_after_routing, ["get_details", "compare_data", "general_knowledge"])
graph.add_conditional_edges("get_details", route_after_details, ["thinking", "general_knowledge"])
graph.add_conditional_edges("compare_data", route_after_details, ["thinking", "general_knowledge"])
graph.add_conditional_edges("thinking", route_after_thinking)
graph.add_edge("general_knowledge", END)

app = graph.compile()
