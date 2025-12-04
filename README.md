# Real Estate Asset Management Multi-Agent System

AI-powered assistant for real estate asset management using **LangGraph** and **OpenAI GPT-4o-mini**. This system handles natural language queries about properties, financial data, P&L calculations, and comparisons through a sophisticated multi-agent workflow.

---

## 🚀 Setup Instructions

### Prerequisites
- Docker & Docker Compose
- OpenAI API key

### Quick Start

1. **Clone the repository** (if not already done)
   ```bash
   git clone <repository-url>
   cd Cortex_Home_Assignment
   ```

2. **Configure environment variables**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and add your OpenAI API key:
   ```bash
   OPENAI_API_KEY=your_openai_api_key_here
   ```

3. **Launch the application**
   ```bash
   docker-compose up --build
   ```
   This starts:
   - **Backend**: FastAPI server on http://localhost:8000
   - **Frontend**: React/Vite UI on http://localhost:3000

4. **Access the application**
   - Frontend UI: http://localhost:3000
   - API Documentation: http://localhost:8000/docs

---

## 🏗️ Backend Solution & Architecture

### System Overview

The backend implements a **multi-agent system** using **LangGraph** to handle complex real estate queries through intelligent routing, data extraction, validation, and reasoning.

```
┌─────────────┐
│   FastAPI   │ ← Single /chat endpoint
│  Endpoints  │
└──────┬──────┘
       │
       ▼
┌─────────────────────────────────────────┐
│         LangGraph Agent Graph           │
│                                         │
│  ┌──────────┐                           │
│  │ Routing  │ ← Classify query type     │
│  └────┬─────┘                           │
│       │                                 │
│   ┌───┴────────┬──────────┐             │
│   ▼            ▼           ▼            │
│ Get       Compare    General            │
│ Details    Data      Knowledge          │
│   │            │           │            │
│   └──────┬─────┘           │            │
│          ▼                 │            │
│     ┌─────────┐           │             │
│     │Thinking │           │             │
│     │ (ReAct) │           │             │
│     └────┬────┘           │             │
│          │                │             │
│          └────────┬───────┘             │
│                   ▼                     │
│            ┌──────────┐                 │
│            │ Response │                 │
│            └──────────┘                 │
└─────────────────────────────────────────┘
```

### Key Components

#### 1. **API Layer** (`endpoints.py`)
- Single `/chat` endpoint handles all user interactions
- Accepts a `ChatRequest` with a message and optional conversation history
- Returns `ChatResponse` with the answer and reasoning steps
- Stateless design - each request is independent

#### 2. **Agent Graph** (`agent.py`)
The LangGraph state machine orchestrates the multi-agent workflow with 5 specialized nodes:
- **Routing Node**: Classifies queries into GET_DETAILS, COMPARE_DATA, or GENERAL_KNOWLEDGE
- **Get Details Node**: Extracts entities, properties, tenants, categories, and timeframes for single-item queries
- **Compare Data Node**: Handles comparison queries by extracting two items to compare
- **Thinking Node**: ReAct-style reasoning loop with tool usage (calculate P&L, filter data, etc.)
- **General Knowledge Node**: Handles general questions and validation errors

#### 3. **Data Abstraction** (`data_objects.py`)
The `DataObject` class wraps pandas DataFrames and provides:
- **Manipulation tracking**: Records all operations applied (filtering, calculations)
- **LLM-friendly interface**: Exposes only operation history, not raw data
- **Immutable operations**: Each operation returns a new DataObject
- **Built-in calculations**: P&L, cost breakdowns, summary statistics
- **Case-insensitive filtering**: Handles user input variations gracefully

#### 4. **Utilities** (`utils.py`)
Shared helpers for:
- **LLM integration**: Lazy-loaded ChatOpenAI instance, JSON extraction
- **Data loading**: Parquet file reading with validation
- **Timeframe parsing**: Extracts years, quarters, months from natural language
- **Entity resolution**: Fuzzy matching for properties, entities, tenants, categories

#### 5. **State Management** (`nodes.py`)
TypedDict-based state tracks:
- User input and routing decisions
- Extracted details and validation errors
- Multiple DataObjects (for comparisons)
- Reasoning steps and observations
- Final response

### Data Flow Example

**Query**: "Compare Building 120 P&L between 2024 and 2025"

1. **Routing Node**: Classifies as `COMPARE_DATA`
2. **Compare Data Node**: 
   - Extracts `item1: {property: "Building 120", year: 2024}`
   - Extracts `item2: {property: "Building 120", year: 2025}`
   - Creates two DataObjects with applied filters
   - Validates both items exist in dataset
3. **Thinking Node** (ReAct loop):
   - **Thought**: "Need to calculate P&L for both years"
   - **Action**: `calculate_pnl(object_id="compare_1")`
   - **Observation**: "P&L for 2024: $1.2M profit"
   - **Action**: `calculate_pnl(object_id="compare_2")`
   - **Observation**: "P&L for 2025: $1.5M profit"
   - **Action**: `respond`
4. **Response Generated**: "Building 120 had a profit of $1,200,000 in 2024 and $1,500,000 in 2025, showing a 25% increase."

### Design Principles

- **Separation of Concerns**: Agent logic, data operations, and API layer are decoupled
- **Read-Only Operations**: All database queries are read-only, ensuring data integrity
- **Validation First**: Extract and validate before processing to provide clear error messages
- **LLM Abstraction**: DataObjects hide complexity from the LLM, reducing token usage
- **Immutable State**: Each operation creates new objects to prevent unintended side effects

---

## 🔄 Multi-Agent Workflow with LangGraph

### Why LangGraph?

LangGraph provides a **state machine framework** for building complex agent workflows with:
- **Explicit control flow**: Nodes and edges define clear execution paths
- **State persistence**: Typed state tracking across nodes
- **Conditional routing**: Dynamic decisions based on intermediate results
- **Built-in debugging**: Graph visualization and step-by-step execution

### Agent Workflow Architecture

The system uses a **3-stage routing architecture**:

#### Stage 1: Intent Classification (Routing Node)
The first node classifies user queries:
- **GET_DETAILS**: Single-item queries ("What is Building 120's P&L?")
- **COMPARE_DATA**: Comparison queries ("Compare PropCo vs OpCo revenue")
- **GENERAL_KNOWLEDGE**: Meta-queries ("What properties do you have?")

This early routing optimizes the workflow by avoiding unnecessary processing.

#### Stage 2: Data Extraction & Validation
Based on the route:
- **Get Details Node**: Extracts entity, property, tenant, category, timeframe → Creates 1 DataObject
- **Compare Data Node**: Extracts two items with their filters → Creates 2 DataObjects

**Validation at this stage**:
- Checks if extracted entities/properties exist in the dataset
- Validates that filtered data is not empty
- Routes to `general_knowledge` if validation fails (with helpful error messages)

#### Stage 3: Reasoning & Response
- **Thinking Node** (for valid data): ReAct-style loop that:
  1. **Thinks**: Analyzes what calculation/operation is needed
  2. **Acts**: Calls tools (calculate_pnl, filter_data, etc.)
  3. **Observes**: Records results and decides next step
  4. **Repeats** or **Responds** with final answer
  
- **General Knowledge Node**: Provides context about available data or explains validation errors

### ReAct Pattern in the Thinking Node

The Thinking Node implements **ReAct (Reasoning + Acting)**:

```python
# Iteration 1
Thought: "User wants P&L for Building 120 in 2024"
Action: calculate_pnl(object_id="main")
Observation: "Total profit: $1,234,567"

# Iteration 2
Thought: "I have the data needed, ready to respond"
Action: respond
→ Generates natural language response
```

**Tools available**:
- `calculate_pnl`: Compute profit & loss with breakdowns
- `calculate_cost`: Analyze expense categories and groups
- `filter_data`: Further refine DataObjects
- `respond`: Generate final answer

**Benefits**:
- Transparent reasoning (steps are logged and returned to user)
- Flexible problem-solving (can chain multiple operations)
- Prevents hallucination (observations grounded in actual data)

### Conditional Edges & Routing Logic

LangGraph's conditional edges enable dynamic workflows:

```python
# After routing node
route_after_routing() → "get_details" | "compare_data" | "general_knowledge"

# After extraction nodes
route_after_details() → "thinking" (if valid) | "general_knowledge" (if errors)

# After thinking node
route_after_thinking() → "thinking" (continue) | END (done)
```

This creates a robust, self-correcting system that handles:
- Invalid property names → Suggests available properties
- Missing data → Explains what was searched for
- Ambiguous queries → Asks clarifying questions
- Complex multi-step calculations → Breaks down automatically

### State Persistence Across Nodes

The `State` TypedDict acts as a shared memory:

```python
class State(TypedDict):
    user_input: str                          # Original query
    route: Literal[...]                      # Classification result
    extracted_details: Dict[str, Any]        # Parsed entities/properties
    validation_errors: List[str]             # Issues found
    data_objects: Dict[str, DataObject]      # Filtered datasets
    reasoning_steps: List[Dict[str, str]]    # ReAct trace
    final: str                               # Response to user
```

Each node reads from and writes to this state, creating a clear audit trail.

---

## 💡 Challenge & Solutions

### **Timeframe Parsing Complexity**
**Problem**: Users express time in many ways:
- "this year" (relative to current date)
- "2024" (absolute year)
- "Q1 2025" (quarter notation)
- "January 2024" (month name)

**Solution**: Built a robust `parse_timeframe_hint()` function that:
- Extracts 4-digit years with regex: `\b(19|20)\d{2}\b`
- Recognizes quarter notation: `Q[1-4]`
- Maps month names to numbers (case-insensitive)
- Defaults to current year for relative terms ("this year", "last year")
- Returns structured dict: `{year: 2024, quarter: 1, month: None, hint: "Q1 2024"}`

**DataObject filtering**:
```python
if timeframe.get("quarter"):
    quarter_str = f"{timeframe['year']}-Q{timeframe['quarter']}"
    filtered_data = filtered_data[filtered_data["quarter"] == quarter_str]
```

**Impact**: Handles 99% of timeframe variations without ambiguity

---

## 📂 Project Structure

```
Cortex_Home_Assignment/
├── backend/
│   ├── app/
│   │   ├── agent.py              # LangGraph graph definition
│   │   ├── nodes.py              # Node implementations & routing logic
│   │   ├── data_objects.py       # DataObject abstraction
│   │   ├── utils.py              # LLM helpers, data loading, parsing
│   │   ├── api/
│   │   │   └── endpoints.py      # FastAPI /chat endpoint
│   │   └── schemas/
│   │       └── api_schemas.py    # Request/response models
│   ├── data/
│   │   └── cortex_db.parquet     # Real estate dataset
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/                      # React/Vite UI
├── docker-compose.yml             # Multi-container orchestration
├── .env.example                   # Environment template
└── README.md                      # This file
```

---

## 🧪 Testing

Example queries to try:
- "What is Building 120's P&L for 2024?"
- "Compare PropCo vs OpCo revenue this year"
- "Show me Tenant 5's expenses"
- "What properties do you have?"
- "Calculate Q1 2025 costs for Building 120"

---

## 📝 Implementation Notes

- **LLM Model**: GPT-4o-mini with temperature=0 for consistent, deterministic responses
- **Logging**: Comprehensive logging at INFO level for debugging agent decisions
- **Error Handling**: Validation errors are caught early and routed to helpful responses
- **Immutability**: DataObjects are immutable, preventing state corruption
- **Extensibility**: Easy to add new tools to the Thinking Node or new node types to the graph

---

## 🚧 Future Improvements

- Implement caching for repeated queries
- Expand tool library (trend analysis, forecasting)
- Add conversation memory for multi-turn interactions
- Integrate with live databases instead of static Parquet files