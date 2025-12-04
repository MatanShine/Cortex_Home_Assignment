from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, TypedDict, Literal

from langgraph.graph import END

from .data_objects import DataObject
from .utils import (
    df,
    get_available_categories,
    get_available_columns,
    get_available_entities,
    get_available_properties,
    get_available_tenants,
    get_llm,
    llm_json,
    parse_timeframe_hint,
    _resolve_from_text,
)


logger = logging.getLogger(__name__)


class State(TypedDict, total=False):
    user_input: str
    route: Literal["GET_DETAILS", "COMPARE_DATA", "GENERAL_KNOWLEDGE"]
    extracted_details: Dict[str, Any]
    validation_errors: List[str]
    data_objects: Dict[str, DataObject]  # Multiple DataObjects keyed by ID
    thinking_iterations: int
    thought: str
    action: str
    observation: str
    reasoning_steps: List[Dict[str, str]]  # List of reasoning steps: [{thought, action, observation}, ...]
    final: str


# -----------------------------
# Node: Routing
# -----------------------------
def routing_node(state: State) -> State:
    """First node: routes between GET_DETAILS, COMPARE_DATA, or GENERAL_KNOWLEDGE."""
    text = state["user_input"]
    logger.info(f"[routing_node] Processing: '{text[:100]}...'")

    system = (
        "You are a routing classifier for a real estate financial assistant.\n"
        "Classify user queries into one of three routes:\n\n"
        "GET_DETAILS: Single-item queries about specific data (e.g., 'show me Building 120 P&L for 2024', "
        "'what is PropCo profit this year?')\n\n"
        "COMPARE_DATA: Comparison queries involving multiple items (e.g., 'compare Building 120 P&L between 2024 and 2025', "
        "'show me PropCo vs OpCo revenue')\n\n"
        "GENERAL_KNOWLEDGE: Questions about available data, concepts, unclear queries, or requests for lists "
        "(e.g., 'what properties do you have?', 'what is P&L?', 'help')\n\n"
        'Return ONLY valid JSON: {"route": "GET_DETAILS|COMPARE_DATA|GENERAL_KNOWLEDGE", "reason": "..."}'
    )

    obj = llm_json(system, text)
    route = obj.get("route", "GENERAL_KNOWLEDGE")

    if route not in ["GET_DETAILS", "COMPARE_DATA", "GENERAL_KNOWLEDGE"]:
        route = "GENERAL_KNOWLEDGE"

    logger.info(f"[routing_node] Routed to: {route}")
    return {**state, "route": route, "validation_errors": []}


# -----------------------------
# Node: Get Details
# -----------------------------
def get_details_node(state: State) -> State:
    """Extract and validate details for single-item queries."""
    text = state["user_input"]
    logger.info(f"[get_details_node] Extracting details from: '{text[:100]}...'")

    available_entities = get_available_entities()
    available_properties = get_available_properties()
    available_categories = get_available_categories()
    available_tenants = get_available_tenants()

    system = (
        "You extract structured fields from user requests for a real-estate financial assistant.\n"
        "Return ONLY valid JSON.\n"
        "Fields:\n"
        "- entity_name: entity mentioned (e.g., 'PropCo') or null\n"
        "- property_name: specific property/building mentioned or null\n"
        "- tenant_name: tenant mentioned or null\n"
        "- ledger_category: expense/income category mentioned or null\n"
        "- timeframe_hint: short string like 'this year', '2024', 'Q1 2025' or null\n"
        f"Available entities: {available_entities}\n"
        f"Available properties: {available_properties}\n"
        f"Available categories: {available_categories}\n"
        'Format: {"entity_name":null,"property_name":null,"tenant_name":null,"ledger_category":null,"timeframe_hint":null}'
    )

    obj = llm_json(system, text)
    # If the LLM doesn't provide a timeframe_hint, fall back to parsing the
    # full user text so we still pick up explicit years/quarters/months.
    tf_hint = obj.get("timeframe_hint")
    if not tf_hint:
        tf_hint = text
    timeframe = parse_timeframe_hint(tf_hint)

    extracted: Dict[str, Any] = {
        "entity_name": obj.get("entity_name"),
        "property_name": obj.get("property_name"),
        "tenant_name": obj.get("tenant_name"),
        "ledger_category": obj.get("ledger_category"),
        "timeframe": timeframe,
    }

    # Validate extracted details
    errors: List[str] = []

    # Generic resolution from text for all categorical fields to avoid depending
    # solely on the LLM extraction.
    extracted["property_name"] = _resolve_from_text(
        text,
        extracted["property_name"],
        available_properties,
        label="Property",
        errors=errors,
        use_building_pattern=True,
    )
    extracted["entity_name"] = _resolve_from_text(
        text,
        extracted["entity_name"],
        available_entities,
        label="Entity",
        errors=errors,
    )
    extracted["tenant_name"] = _resolve_from_text(
        text,
        extracted["tenant_name"],
        available_tenants,
        label="Tenant",
        errors=errors,
    )
    extracted["ledger_category"] = _resolve_from_text(
        text,
        extracted["ledger_category"],
        available_categories,
        label="Category",
        errors=errors,
    )

    # Heuristic: detect explicit "entity X" mentions that the LLM or generic
    # matching might miss. If such an entity does not exist, we want this to
    # be surfaced as a validation error so the flow routes to general_knowledge.
    if not extracted["entity_name"]:
        import re as _re

        m = _re.search(r"\bentity\s+([A-Za-z0-9_\-]+)\b", text, _re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            matching_entity = next(
                (e for e in available_entities if e.lower() == candidate.lower()),
                None,
            )
            if matching_entity:
                extracted["entity_name"] = matching_entity
            else:
                errors.append(
                    f"Entity '{candidate}' not found. Available: {', '.join(available_entities)}"
                )

    if extracted["entity_name"] and extracted["entity_name"] not in available_entities:
        errors.append(
            f"Entity '{extracted['entity_name']}' not found. Available: {', '.join(available_entities)}"
        )

    if (
        extracted["property_name"]
        and extracted["property_name"] not in available_properties
    ):
        errors.append(
            f"Property '{extracted['property_name']}' not found. "
            f"Available: {', '.join(available_properties[:20])}"
        )

    if (
        extracted["ledger_category"]
        and extracted["ledger_category"] not in available_categories
    ):
        errors.append(
            f"Category '{extracted['ledger_category']}' not found. "
            f"Available: {', '.join(available_categories)}"
        )

    logger.info(f"[get_details_node] Extracted: {extracted}")
    logger.info(f"[get_details_node] Validation errors: {errors}")

    if errors:
        return {**state, "extracted_details": extracted, "validation_errors": errors}

    # Create DataObject with filters applied.
    # IMPORTANT: Use a stable object_id ("main") so the LLM can reliably reference it.
    # The object_id is also used as the key in state["data_objects"], so they must match.
    data_obj = DataObject(_data=df.copy(), object_id="main")

    if extracted["entity_name"]:
        data_obj = data_obj.filter_by("entity_name", extracted["entity_name"])

    if extracted["property_name"]:
        data_obj = data_obj.filter_by("property_name", extracted["property_name"])

    if extracted["ledger_category"]:
        data_obj = data_obj.filter_by("ledger_category", extracted["ledger_category"])

    if timeframe:
        data_obj = data_obj.filter_by_timeframe(timeframe)

    # Check if we have data after filtering
    if data_obj.is_empty:
        errors.append("No data found matching the specified criteria.")

    logger.info(
        f"[get_details_node] Created DataObject with {data_obj.record_count} records"
    )

    return {
        **state,
        "extracted_details": extracted,
        "validation_errors": errors,
        "data_objects": {"main": data_obj} if not errors else {},
        "thinking_iterations": 0,
        "reasoning_steps": [],
    }


# -----------------------------
# Node: Compare Data
# -----------------------------
def compare_data_node(state: State) -> State:
    """Extract and validate details for comparison queries (multiple items)."""
    text = state["user_input"]
    logger.info(
        f"[compare_data_node] Extracting comparison details from: '{text[:100]}...'"
    )

    available_entities = get_available_entities()
    available_properties = get_available_properties()
    available_columns = get_available_columns()
    available_tenants = get_available_tenants()
    system = (
        "You extract comparison details from user requests.\n"
        "The user wants to compare TWO items (e.g., two years, two properties, etc.).\n"
        "Return ONLY valid JSON with two item objects.\n"
        "Each item should have:\n"
        "- entity_name: entity mentioned or null\n"
        "- property_name: property mentioned or null\n"
        "- timeframe_hint: timeframe string or null\n"
        "- tenant_name: tenant mentioned or null\n"
        "- label: a short label for this item (e.g., '2024', 'Building 120', 'PropCo')\n"
        "IMPORTANT: At least one of entity_name or property_name or timeframe_hint or tenant_name MUST be provided for each item.\n"
        f"Available entities: {available_entities}\n"
        f"Available properties: {available_properties}\n"
        f"Available tenants: {available_tenants}\n"
        'Format: {"item1": {...}, "item2": {...}}'
    )

    obj = llm_json(system, text)

    item1 = obj.get("item1", {})
    item2 = obj.get("item2", {})

    errors: List[str] = []
    data_objects: Dict[str, DataObject] = {}

    # Process and validate each item
    for idx, item in enumerate([item1, item2], 1):
        # First, extract raw fields from the LLM output
        entity = item.get("entity_name")
        prop = item.get("property_name")
        tf_hint = item.get("timeframe_hint")
        tenant = item.get("tenant_name")
        label = item.get("label", f"item{idx}")

        # Then, apply the same generic text-based resolution we use in get_details_node
        # so that obvious mentions in the user text are not missed.
        prop = _resolve_from_text(
            text,
            prop,
            available_properties,
            label=f"Item {idx} ({label}) property",
            errors=errors,
            use_building_pattern=True,
        )
        entity = _resolve_from_text(
            text,
            entity,
            available_entities,
            label=f"Item {idx} ({label}) entity",
            errors=errors,
        )
        tenant = _resolve_from_text(
            text,
            tenant,
            available_tenants,
            label=f"Item {idx} ({label}) tenant",
            errors=errors,
        )
        item["entity_name"] = entity
        item["property_name"] = prop
        item["tenant_name"] = tenant

        # Require at least entity_name or property_name
        if not entity and not prop and not tf_hint and not tenant:
            errors.append(
                "You asked for a comparison but these are the available comparison "
                "options: entity, property, timeframe, tenant"
            )
            break

        # Validate
        if entity and entity not in available_entities:
            errors.append(
                f"Item {idx} ({label}): Entity '{entity}' not found. "
                f"Available: {', '.join(available_entities)}"
            )
            break

        if prop and prop not in available_properties:
            errors.append(
                f"Item {idx} ({label}): Property '{prop}' not found. "
                f"Available: {', '.join(available_properties)}"
            )
            break

        if tenant and tenant not in available_tenants:
            errors.append(
                f"Item {idx} ({label}): Tenant '{tenant}' not found. "
                f"Available: {', '.join(available_tenants)}"
            )
            break

        # Create DataObject with object_id
        obj_id = f"compare_{idx}"
        data_obj = DataObject(_data=df.copy(), object_id=obj_id)

        # Apply filters - at least one must be applied
        filters_applied = False
        if entity:
            data_obj = data_obj.filter_by("entity_name", entity)
            filters_applied = True
        if prop:
            data_obj = data_obj.filter_by("property_name", prop)
            filters_applied = True
        if tenant:
            data_obj = data_obj.filter_by("tenant_name", tenant)
            filters_applied = True
        # Timeframe: if the LLM didn't give a hint, fall back to parsing the full
        # user query so we still pick up explicit years/quarters/months.
        if not tf_hint:
            tf_hint = text
        if tf_hint:
            timeframe = parse_timeframe_hint(tf_hint)
            data_obj = data_obj.filter_by_timeframe(timeframe)

        if not filters_applied:
            errors.append(f"Item {idx} ({label}): No valid filters applied")
            break

        if data_obj.is_empty:
            errors.append(f"Item {idx} ({label}): No data found matching criteria")
            break

        # Use object_id as key, store label in a metadata field for display
        data_objects[obj_id] = data_obj
        logger.info(
            f"[compare_data_node] Created DataObject '{obj_id}' "
            f"({label}) with {data_obj.record_count} records"
        )

    # Only add a generic error if we didn't already capture a specific one
    if not errors and (not data_objects or len(data_objects) < 2):
        errors.append("Could not extract valid details for both comparison items")

    logger.info(f"[compare_data_node] Validation errors: {errors}")

    return {
        **state,
        "extracted_details": {"item1": item1, "item2": item2},
        "validation_errors": errors,
        "data_objects": data_objects if not errors else {},
        "thinking_iterations": 0,
        "reasoning_steps": [],
    }


# -----------------------------
# Node: Thinking (ReAct Loop)
# -----------------------------
def thinking_node(state: State) -> State:
    """ReAct-style reasoning loop. Decides whether to use tools or generate response."""
    data_objects = state.get("data_objects", {})
    iterations = state.get("thinking_iterations", 0)
    user_input = state["user_input"]

    logger.info(f"[thinking_node] Iteration {iterations + 1}")

    # Max iterations to prevent infinite loops
    if iterations >= 6:
        logger.warning(
            "[thinking_node] Max iterations reached, generating final response"
        )
        return generate_final_response(state)

    # Prepare context about available DataObjects
    data_context = "Available DataObjects:\n"
    for obj_id, obj in data_objects.items():
        data_context += obj.get_state_description() + "\n"

    system = (
        "You are a reasoning agent for a real estate financial assistant.\n"
        "Use the ReAct (Reasoning + Acting) approach.\n\n"
        "Available tools:\n"
        "- calculate_pnl: Calculate profit & loss for a DataObject\n"
        "- calculate_cost: Calculate cost breakdown for a DataObject\n"
        "- filter_data: Filter a DataObject by column and value\n"
        "- respond: Generate final response to user\n\n"
        f"{data_context}\n"
        "Decide the next action based on the user's question and current DataObject state.\n"
        'Return ONLY valid JSON: {"thought": "...", "action": "calculate_pnl|calculate_cost|filter_data|respond", '
        '"action_params": {"object_id": "...", ...}}'
    )

    obj = llm_json(system, user_input)

    thought = obj.get("thought", "Analyzing query...")
    action = obj.get("action", "respond")
    action_params = obj.get("action_params", {})

    logger.info(f"[thinking_node] Thought: {thought}")
    logger.info(f"[thinking_node] Action: {action} with params {action_params}")

    # Execute action
    observation = ""

    if action == "calculate_pnl":
        obj_id = action_params.get("object_id", "main")
        if obj_id in data_objects:
            result = data_objects[obj_id].calculate_pnl()
            observation = (
                f"P&L calculated for {obj_id}: {json.dumps(result, indent=2)}"
            )
        else:
            observation = f"Error: DataObject '{obj_id}' not found"

    elif action == "calculate_cost":
        obj_id = action_params.get("object_id", "main")
        if obj_id in data_objects:
            result = data_objects[obj_id].calculate_cost()
            observation = (
                f"Cost calculated for {obj_id}: {json.dumps(result, indent=2)}"
            )
        else:
            observation = f"Error: DataObject '{obj_id}' not found"

    elif action == "filter_data":
        obj_id = action_params.get("object_id", "main")
        column = action_params.get("column")
        value = action_params.get("value")
        if obj_id in data_objects and column and value:
            try:
                data_objects[obj_id] = data_objects[obj_id].filter_by(column, value)
                observation = (
                    f"Filtered {obj_id} by {column}={value}. "
                    f"Now {data_objects[obj_id].record_count} records."
                )
            except ValueError as e:
                observation = f"Error: {str(e)}"
        else:
            observation = "Error: Missing object_id, column, or value for filter"

    elif action == "respond":
        return generate_final_response(state)

    logger.info(f"[thinking_node] Observation: {observation}")

    # Accumulate reasoning steps
    reasoning_steps = state.get("reasoning_steps", [])
    reasoning_steps.append({
        "thought": thought,
        "action": action,
        "observation": observation,
    })

    return {
        **state,
        "thought": thought,
        "action": action,
        "observation": observation,
        "reasoning_steps": reasoning_steps,
        "thinking_iterations": iterations + 1,
        "data_objects": data_objects,
    }


def generate_final_response(state: State) -> State:
    """Generate final response based on DataObjects and user query."""
    data_objects = state.get("data_objects", {})
    user_input = state["user_input"]

    logger.info(
        f"[generate_final_response] Generating response for {len(data_objects)} DataObjects"
    )

    # Collect all data summaries
    summaries: List[str] = []
    for obj_id, obj in data_objects.items():
        # Try to calculate P&L if not already done
        if "P&L" not in " ".join(obj.manipulations):
            pnl_result = obj.calculate_pnl()
            summaries.append(f"{obj_id}: {json.dumps(pnl_result, indent=2)}")
        else:
            summary = obj.get_summary()
            summaries.append(f"{obj_id}: {json.dumps(summary, indent=2)}")

    combined_summary = "\n\n".join(summaries)

    system = (
        "You are a helpful real estate financial assistant.\n"
        "Generate a clear, concise response to the user's question based on the following data summaries.\n"
        "Format numbers nicely with currency symbols and commas.\n"
        "If comparing data, present it in a clear comparison format.\n"
    )

    user_msg = f"User question: {user_input}\n\nData summaries:\n{combined_summary}"

    response = (
        get_llm()
        .invoke([("system", system), ("user", user_msg)])
        .content
        or "Unable to generate response."
    )

    logger.info(
        f"[generate_final_response] Generated response: {response[:200]}..."
    )

    return {**state, "final": response}


# -----------------------------
# Node: General Knowledge
# -----------------------------
def general_knowledge_node(state: State) -> State:
    """Handle general queries, validation errors, and provide helpful information."""
    text = state["user_input"]
    errors = state.get("validation_errors", [])

    logger.info(
        f"[general_knowledge_node] Processing with {len(errors)} validation errors"
    )

    if errors:
        # There were validation errors - provide helpful error message
        error_msg = "I encountered some issues:\n\n"
        for error in errors:
            error_msg += f"- {error}\n"

        error_msg += "\nPlease check the details and try again."

        logger.info("[general_knowledge_node] Returning validation errors")
        return {**state, "final": error_msg, "reasoning_steps": []}

    # General knowledge query
    available_entities = get_available_entities()
    available_properties = get_available_properties()
    available_categories = get_available_categories()

    system = (
        "You are a helpful real estate financial assistant.\n"
        "Answer general questions about real estate, financial terms, or provide information about available data.\n"
        f"Available entities: {', '.join(available_entities)}\n"
        f"Available properties (sample): {', '.join(available_properties[:20])}\n"
        f"Available expense categories (sample): {', '.join(available_categories[:20])}\n"
        "Keep responses concise and helpful."
    )

    response = (
        get_llm().invoke([("system", system), ("user", text)]).content
        or "How can I help you?"
    )

    logger.info("[general_knowledge_node] Generated response")
    return {**state, "final": response, "reasoning_steps": []}


# -----------------------------
# Routing helpers for graph
# -----------------------------
def route_after_routing(state: State) -> str:
    """Route after initial routing node."""
    route = state.get("route", "GENERAL_KNOWLEDGE")
    logger.debug(f"[route_after_routing] Routing to: {route}")

    if route == "GET_DETAILS":
        return "get_details"
    elif route == "COMPARE_DATA":
        return "compare_data"
    else:
        return "general_knowledge"


def route_after_details(state: State) -> str:
    """Route after get_details or compare_data based on validation."""
    errors = state.get("validation_errors", [])

    if errors:
        logger.debug(
            "[route_after_details] Validation failed, routing to general_knowledge"
        )
        return "general_knowledge"
    else:
        logger.debug(
            "[route_after_details] Validation passed, routing to thinking"
        )
        return "thinking"


def route_after_thinking(state: State) -> str:
    """Decide whether to continue thinking or end."""
    action = state.get("action", "respond")
    iterations = state.get("thinking_iterations", 0)

    if action == "respond" or iterations >= 6 or state.get("final"):
        logger.debug(
            f"[route_after_thinking] Ending (action={action}, iterations={iterations})"
        )
        return END
    else:
        logger.debug("[route_after_thinking] Continuing thinking loop")
        return "thinking"


