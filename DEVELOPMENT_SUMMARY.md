# Development Summary

## Iteration 9 - BookingState and Llama prompt tuning

**Date:** November 28, 2025

**Goal:** Make Llama-3.1-8B behavior more deterministic by introducing explicit booking state tracking and simplifying the system prompt.

### Problem
Even after users provided all required details (city, party_size, date/time), Llama kept re-asking for the same information instead of calling tools. The prompt was trying to make the LLM do both intent detection and slot tracking, which led to inconsistent behavior.

### Solution
Introduced a server-side `BookingState` model that explicitly tracks known fields (city, party_size, time_iso, branch_id, cuisine) and passes this state into the system prompt as a structured block. The LLM is now explicitly told what fields are missing and must call tools when all required fields are present.

### Changes

#### 1. New File: `app/core/booking_state.py`
- **`BookingState` Pydantic model:** Tracks city, party_size, time_iso, branch_id, cuisine
- **`compute_booking_state()`:** Merges extracted values from current message with previous state from session metadata
- **`get_missing_fields()`:** Returns list of missing mandatory fields (city, party_size, time_iso)
- **`format_booking_state_for_prompt()`:** Formats state as a short block for system prompt

#### 2. Updated: `app/core/session.py`
- Added `metadata: dict[str, Any] = {}` field to `SessionState` for storing booking state across turns

#### 3. Updated: `app/api/routes_twilio.py`
- Compute booking state before creating/updating system message
- Inject `CURRENT BOOKING STATE` and `MISSING FIELDS` block into system prompt
- Update system message on each turn with latest booking state
- Store booking state in session metadata for persistence

#### 4. Simplified System Prompt
- Removed verbose pattern lists and step-by-step instructions
- Added explicit "INFORMATION STATE" section with rules:
  - Treat CURRENT BOOKING STATE as source of truth
  - Only ask about fields in MISSING FIELDS
  - Must call `search_restaurants` when MISSING FIELDS is empty
- Shortened tool descriptions
- Reduced examples from 4 to 2

#### 5. Updated: `app/llm/client.py`
- Lowered temperature from 0.3 to 0.2 for more deterministic tool calls

### Expected Behavior Change
**Before:** Bot would re-ask for city/party_size/time even after user provided all details.

**After:** 
1. User: "I want to make a reservation for 2"
   - Bot asks for city and/or time
2. User: "Book for 2 people in Delhi"
   - Bot asks only for date/time (city and party_size now known)
3. User: "Today 8 pm"
   - Bot calls `search_restaurants` immediately (all fields known, MISSING FIELDS is empty)

### Manual Testing Scenario
1. User: "I want to make a reservation for 2."
2. Bot: "Which city would you like to book in?"
3. User: "Book for 2 people in Delhi."
4. Bot: "What date and time would you like the reservation for?"
5. User: "Today 8 pm."
6. Bot: Should call `search_restaurants` with city=Delhi, party_size=2, time=2025-11-28T20:00:00+05:30

### Files Changed
- `app/core/booking_state.py` (new)
- `app/core/session.py` (added metadata field)
- `app/api/routes_twilio.py` (booking state computation and prompt injection)
- `app/llm/client.py` (temperature adjustment)
- `DEVELOPMENT_SUMMARY.md` (this section)

---

This file serves as a single source of truth for tracking all changes, iterations, and decisions made during the development of the GoodFoods WhatsApp Reservation Agent. Each iteration should be documented here with clear bullet points describing what was added, changed, or removed.

---

## Iteration 1 - Project skeleton

**Date:** Initial setup

**Goal:** Establish a clean, minimal FastAPI project structure with configuration management and logging.

### Files Created

- **Project structure:**
  - `app/` - Main application package
    - `__init__.py` - Package initialization with version
    - `main.py` - FastAPI application entrypoint with health check endpoint
    - `api/__init__.py` - Placeholder for future API route modules
    - `core/__init__.py` - Core application modules
    - `core/config.py` - Pydantic-based settings management for environment variables
    - `core/logging.py` - Structured logging configuration with environment-based log levels
    - `db/__init__.py` - Placeholder for database session and models
    - `llm/__init__.py` - Placeholder for LLM client and tool-calling logic
    - `mcp/__init__.py` - Placeholder for MCP-style tool registry and interfaces
  - `tests/__init__.py` - Placeholder for test suite

- **Configuration files:**
  - `pyproject.toml` - Modern Python project configuration with dependencies (FastAPI, uvicorn, Pydantic, pydantic-settings, python-dotenv)
  - `.env.example` - Template for environment variables with all required configuration fields
  - `.gitignore` - Standard Python gitignore patterns including .env files

- **Documentation:**
  - `README.md` - Project overview, quick start guide, and project structure
  - `DEVELOPMENT_SUMMARY.md` - This file, for tracking all development iterations

### Features Implemented

- **FastAPI application:**
  - Minimal FastAPI app instance with metadata (title, description, version)
  - Health check endpoint: `GET /health` returning `{"status": "ok"}`
  - Application is runnable with `uvicorn app.main:app --reload`

- **Configuration management:**
  - Pydantic Settings for type-safe environment variable handling
  - Configuration fields:
    - `APP_ENV` - Application environment (development/production)
    - `DATABASE_URL` - PostgreSQL connection string (placeholder)
    - `HUGGINGFACE_API_URL` - Hugging Face API endpoint (placeholder)
    - `HUGGINGFACE_API_KEY` - Hugging Face API key (placeholder)
    - `TWILIO_AUTH_TOKEN` - Twilio authentication token (placeholder)
    - `TWILIO_ACCOUNT_SID` - Twilio account SID (placeholder)
    - `TWILIO_WHATSAPP_NUMBER` - Twilio WhatsApp number (placeholder)
  - Automatic `.env` file loading via pydantic-settings

- **Logging:**
  - Structured logging setup with level, message, module, and timestamp
  - Environment-based log levels (DEBUG for development, WARNING for production)
  - Proper uvicorn logger configuration to reduce noise

### Design Decisions

- **Dependency management:** Chose `pyproject.toml` over `requirements.txt` for modern Python project standards and better tooling support
- **Settings management:** Used Pydantic Settings for type safety, validation, and automatic environment variable loading
- **Project structure:** Flat, conventional FastAPI structure with clear separation of concerns (api, core, db, llm, mcp)
- **Logging:** Centralized logging setup in `core/logging.py` called before app initialization to ensure all logs are captured
- **Minimal approach:** No database connections, Twilio webhooks, or LLM calls yet - just a solid, runnable skeleton

### Next Steps (Not Implemented)

- Database connection and models
- Twilio WhatsApp webhook integration
- LLM client implementation
- MCP-style tool registry
- API route modules

---

## Iteration 2 - Database layer and schema

**Date:** Database foundation implementation

**Goal:** Design and implement Postgres schema with pgvector integration, SQLAlchemy models, and seeding infrastructure.

### Files Created

- **Database session and connection:**
  - `app/db/session.py` - Database engine, SessionLocal, Base declarative base, `get_db()` FastAPI dependency, and `init_db()` function for pgvector extension and table creation

- **Database models:**
  - `app/db/models.py` - Complete SQLAlchemy 2.x models for all entities:
    - `Restaurant` - Restaurant brand/chain with cuisines array
    - `Branch` - Restaurant locations with coordinates, opening hours, features (JSONB)
    - `Table` - Tables per branch with capacity and zone
    - `User` - Customer profiles with preferences (arrays and JSONB)
    - `Reservation` - Reservations with status enum, timestamps, no-show probability
    - `WaitlistEntry` - Waitlist entries with status and estimated wait times
    - `UserVisitStats` - Composite key stats per user-branch
    - `RestaurantEmbedding` - Vector embeddings (384-dim) for branches
    - `UserMemoryEmbedding` - Vector embeddings for user memory/preferences
    - `BranchHourlyStats` - Hourly occupancy and wait time stats for peak prediction

- **Seeding script:**
  - `app/db/seed_restaurants.py` - Seeding function that creates ~10 restaurants and ~50 branches across multiple Indian cities (Bangalore, Mumbai, Delhi, Pune, Hyderabad) with realistic data including cuisines, capacities, tables, features, and opening hours. Includes CLI entry point (`if __name__ == "__main__"`)

### Files Modified

- **Dependencies:**
  - `pyproject.toml` - Added SQLAlchemy 2.x, psycopg2-binary, and pgvector dependencies

- **Application entrypoint:**
  - `app/main.py` - Added startup event hook to call `init_db()`, added `GET /health/db` endpoint for database connectivity check using `get_db()` dependency

### Features Implemented

- **Database session management:**
  - SQLAlchemy engine with connection pooling (`pool_pre_ping=True`)
  - SessionLocal factory for request-scoped sessions
  - `get_db()` FastAPI dependency for automatic session lifecycle management
  - Declarative Base for model definitions

- **pgvector integration:**
  - pgvector extension creation on startup (`CREATE EXTENSION IF NOT EXISTS vector`)
  - Vector column type (384 dimensions) for restaurant and user memory embeddings
  - Error handling that logs but doesn't crash in development

- **SQLAlchemy models:**
  - All core entities with proper relationships (one-to-many, many-to-one)
  - Python Enum classes for status fields (stored as strings, not DB ENUMs for flexibility)
  - JSONB columns for flexible data (opening_hours, features, notes)
  - ARRAY columns for cuisines and preferences
  - Proper indexes on frequently queried fields:
    - Branch: city, location (latitude/longitude composite)
    - Reservation: branch_id, start_time, composite index on (branch_id, start_time)
    - User: phone_number
    - BranchHourlyStats: composite unique constraint and index on (branch_id, day_of_week, hour)
  - Timestamps with timezone support for reservations/waitlist
  - Cascade deletes for related entities

- **Database initialization:**
  - Startup event hook that creates pgvector extension and all tables via `Base.metadata.create_all()`
  - No Alembic migrations yet (as per requirements - using `create_all` for simplicity)
  - Graceful error handling in development mode

- **Seeding infrastructure:**
  - Realistic seed data for ~10 restaurants and ~50 branches
  - Multiple cities with area-based branch names
  - Varied cuisines, capacities (30-100), turnover times (45-90 min)
  - Features JSONB (has_bar, outdoor, family_friendly combinations)
  - 5-10 tables per branch with varied capacities (2, 4, 6, 8) and zones
  - Get-or-create logic to prevent duplicates on multiple runs
  - CLI entry point for easy execution

- **Health check endpoint:**
  - `GET /health/db` - Executes `SELECT 1` query to verify database connectivity
  - Returns 503 error if database is unavailable
  - Uses FastAPI dependency injection for session management

### Design Decisions

- **No Alembic migrations:** Using `Base.metadata.create_all()` for simplicity in early development phase. Migrations can be added later when schema stabilizes.

- **String enums:** Using Python Enum classes but storing as VARCHAR in database (not PostgreSQL ENUM types) to avoid migration complexity and allow easier schema changes.

- **Vector dimension:** Chose 384 dimensions (common for sentence transformers like all-MiniLM-L6-v2). Can be adjusted later based on embedding model choice.

- **JSONB for flexible data:** Used JSONB for opening_hours, features, and notes to allow schema evolution without migrations. Provides good query performance with PostgreSQL JSONB indexing.

- **Composite primary keys:** Used for `UserVisitStats` (user_id, branch_id) to naturally enforce one record per user-branch combination.

- **Index strategy:** Added indexes on foreign keys, frequently filtered columns (city, phone_number), and composite indexes for common query patterns (branch + time).

- **Seeding approach:** Simple script with get-or-create logic rather than idempotent migrations. Easy to run multiple times during development.

- **Error handling:** Database initialization errors log but don't crash in development mode, allowing server to start even if DB is temporarily unavailable. Production mode fails fast.

### Schema Highlights

- **Restaurant hierarchy:** Restaurant → Branch → Table (clear multi-branch support)
- **User preferences:** Arrays for cuisines/branches, JSONB for flexible notes
- **Reservation system:** Status tracking, timezone-aware timestamps, no-show probability field
- **Waitlist:** Position tracking, estimated wait times, status workflow
- **Analytics foundation:** BranchHourlyStats for peak time prediction
- **Vector search ready:** Embedding tables for restaurant similarity and user memory retrieval

### How to Run Seeding

```bash
# From project root, after installing dependencies
python -m app.db.seed_restaurants
```

The script will:
1. Initialize database (create extension and tables if needed)
2. Seed restaurants and branches
3. Print summary of created entities

### Next Steps (Not Implemented)

- Alembic migrations (when schema stabilizes)
- Database connection pooling tuning
- Twilio WhatsApp webhook integration
- LLM client implementation
- MCP-style tool registry
- API route modules for reservations

---

## Iteration 3 - LLM client, MCP registry, and orchestrator

**Date:** Brain shell implementation

**Goal:** Implement the core "brain" infrastructure: LLM client, tool registry, and conversation orchestrator for intelligent tool-calling conversations.

### Files Created

- **Core types:**
  - `app/llm/types.py` - Core Pydantic models:
    - `Role` enum (system, user, assistant, tool)
    - `ChatMessage` - Message model with role, content, optional tool_name
    - `ToolDefinition` - Tool definition with name, description, input/output JSON schemas
    - `ToolCall` - Tool call request (tool name + arguments dict)
    - `LLMResponse` - Discriminated union (type="message" or type="tool_call") with helper factory methods

- **LLM client:**
  - `app/llm/client.py` - `LlamaClient` class:
    - Async HTTP client using httpx for Hugging Face Inference API
    - `generate()` method that accepts messages and optional tools
    - Prompt building that includes tool definitions in system message
    - JSON tool call protocol: LLM responds with `{"tool": "...", "arguments": {...}}` or plain text
    - Tool call parsing that extracts JSON from response text
    - Error handling for HTTP errors, timeouts, and parsing failures
    - Configurable via settings (HUGGINGFACE_API_URL, HUGGINGFACE_API_KEY)

- **Tool registry:**
  - `app/mcp/registry.py` - `ToolRegistry` class:
    - Internal storage: `dict[str, tuple[ToolDefinition, ToolFn]]`
    - `register_tool()` - Register tool with definition and handler
    - `get_definition()` / `get_handler()` - Lookup methods
    - `list_definitions()` - Get all tool definitions for LLM
    - `has_tool()` - Check if tool exists
    - Global `tool_registry` instance for application-wide access

- **Basic tools:**
  - `app/mcp/tools_basic.py` - Basic tools for testing:
    - `echo_tool()` - Echoes input text with "[Brain processed]" prefix
    - `register_basic_tools()` - Registers echo_tool in global registry
    - Tool definition includes JSON schema for input/output

- **Orchestrator:**
  - `app/llm/orchestrator.py` - `ConversationOrchestrator` class:
    - Takes `LlamaClient` and `ToolRegistry` as dependencies
    - `handle_conversation()` - Main orchestration method:
      - Gets tool definitions from registry
      - Calls LLM with messages and tools
      - If tool call: executes handler, adds tool message, calls LLM again for final answer
      - If message: returns directly
      - Single tool-call cycle (no multi-step chains yet)
      - Error handling for missing tools and execution failures

- **Debug endpoint:**
  - `app/api/routes_debug.py` - Test endpoint:
    - `POST /debug/brain` - Accepts `{"message": "..."}` and returns assistant response
    - Builds conversation with system + user messages
    - Uses orchestrator to process conversation
    - Returns response with tool usage detection (heuristic-based for now)
    - FastAPI router with dependency injection for orchestrator

- **Dependencies:**
  - `app/core/dependencies.py` - Global singleton management:
    - `get_llm_client()` / `get_orchestrator()` - Getter functions
    - `init_llm()` - Initialize LLM client and orchestrator
    - `cleanup_llm()` - Cleanup on shutdown

### Files Modified

- **Dependencies:**
  - `pyproject.toml` - Added `httpx>=0.25.0` for async HTTP requests

- **Application entrypoint:**
  - `app/main.py` - Updated startup/shutdown:
    - Calls `register_basic_tools()` on startup
    - Calls `init_llm()` to initialize client and orchestrator
    - Includes debug router
    - Calls `cleanup_llm()` on shutdown

### Features Implemented

- **LLM client with JSON tool-call protocol:**
  - Hugging Face Inference API integration for Llama 3.3 8B
  - Prompt engineering: tools described in system message with JSON format instructions
  - Response parsing: detects JSON tool calls vs plain text messages
  - Async/await pattern for non-blocking requests
  - Configurable timeout and error handling

- **MCP-style tool registry:**
  - Clean separation: tool definitions (metadata) vs handlers (execution)
  - Type-safe tool handler signature: `Callable[[dict], dict]`
  - Global registry pattern for easy tool discovery
  - Extensible: easy to add new tools in future iterations

- **Orchestrator with single tool-call cycle:**
  - Handles conversation flow: messages → LLM → (optional tool) → final response
  - Tool execution: looks up handler, executes with arguments, adds tool message
  - Second LLM call: uses tool result to generate user-facing response
  - Error handling: missing tools, execution failures, graceful fallbacks

- **Debug endpoint for end-to-end testing:**
  - Manual testing of full brain flow without Twilio/WhatsApp
  - Exercises: prompting, tool discovery, tool execution, final response generation
  - Simple JSON request/response interface
  - Tool usage detection (heuristic: looks for tool result patterns in response)

### Design Decisions

- **JSON tool-call protocol:** LLM responds with JSON `{"tool": "...", "arguments": {...}}` when it needs a tool, otherwise plain text. Simple and explicit, no complex function calling APIs needed.

- **Single tool-call cycle:** Orchestrator supports one tool call per conversation turn. Multi-step tool chains can be added later if needed. Keeps initial implementation simple and stable.

- **Global tool registry:** Singleton pattern for tool registry allows tools to be registered at startup and accessed throughout the application. Simple and explicit, avoids dependency injection complexity at this stage.

- **Prompt-based tool description:** Tools are described in the system message as text, not using structured function calling APIs. This works with any LLM that can follow instructions and output JSON.

- **Type safety:** Pydantic models throughout for validation and IDE support. Discriminated union for LLMResponse makes it clear whether response is a message or tool call.

- **Async HTTP client:** Using httpx for async requests to avoid blocking the event loop. Proper resource cleanup on shutdown.

- **Error handling:** LLM errors are caught and logged, with graceful fallbacks. Tool execution errors return user-friendly messages.

- **No LangChain/LlamaIndex:** Custom thin orchestration layer gives full control and avoids heavy framework dependencies. Matches requirement for no LangChain.

### Tool Call Flow

1. User sends message → `POST /debug/brain`
2. Orchestrator builds messages list (system + user)
3. Orchestrator calls `llm_client.generate(messages, tools)`
4. LLM responds with JSON tool call or plain text
5. If tool call:
   - Lookup handler in registry
   - Execute handler with arguments
   - Add tool message to conversation
   - Call LLM again with tool result
6. Return final assistant message

### Example Usage

**Request:**
```json
POST /debug/brain
{
    "message": "Please echo back: Hello world"
}
```

**Expected Response:**
```json
{
    "response": "Here's the echoed text: [Brain processed] Hello world",
    "tool_used": true,
    "tool_name": "echo_tool"
}
```

The LLM should recognize it needs to use `echo_tool`, call it with `{"text": "Hello world"}`, receive the result, and generate a natural language response incorporating the tool output.

### Next Steps (Not Implemented)

- Multi-step tool call chains
- Restaurant-specific tools (search_restaurants, check_availability, create_reservation, etc.)
- Database integration in tools
- Twilio WhatsApp webhook integration
- Session memory management
- Vector similarity search for recommendations

---

## Iteration 4 - Restaurant tools and basic recommendations

**Date:** Restaurant tools implementation

**Goal:** Implement the first set of real restaurant tools that connect the "brain" to the database, enabling intelligent search, availability checking, reservations, waitlist management, and user profile operations.

### Files Created

- **Restaurant tools:**
  - `app/mcp/tools_restaurants.py` - Complete implementation of 7 restaurant tools:
    - `search_restaurants` - Search branches with filters (city, cuisine, party size, time), compute occupancy, rank by score
    - `check_availability` - Check single branch availability for specific time and party size
    - `create_reservation` - Create a reservation with user lookup/creation, table assignment, and status tracking
    - `add_to_waitlist` - Add user to waitlist with position tracking and wait time estimation
    - `get_user_profile` - Retrieve user profile by phone number
    - `update_user_profile` - Update user preferences (upsert-style)
    - `get_peak_times` - Get peak hours for a branch from BranchHourlyStats

### Files Modified

- **Application entrypoint:**
  - `app/main.py` - Added `register_restaurant_tools()` call in startup event alongside `register_basic_tools()`

- **Debug endpoint:**
  - `app/api/routes_debug.py` - Updated system message to include restaurant context and list all available tools with usage guidelines

### Features Implemented

- **Search and availability logic:**
  - **Occupancy calculation:** For a given time, finds overlapping reservations (CONFIRMED/PENDING) and computes `occupancy_ratio = reserved_party_size / max_capacity`
  - **Wait time estimation:** Uses `BranchHourlyStats` if available, otherwise applies heuristic:
    - `occupancy_ratio < 0.7` → 0 minutes
    - `0.7 <= occupancy_ratio < 0.9` → 15 minutes
    - `>= 0.9` → 30 minutes
  - **Scoring for search:** `score = (1 - occupancy_ratio) * 0.6 + (has_matching_cuisine ? 0.4 : 0.0)`
  - **Ranking:** Results sorted by score DESC, limited to `max_results`

- **Reservation creation:**
  - User lookup/creation by phone number
  - Availability check (occupancy-based)
  - Table assignment: selects first table with `capacity >= party_size`, sorted by ascending capacity
  - End time calculation: `start_time + branch.avg_turnover_minutes`
  - Status set to `CONFIRMED`, channel set to `DEBUG` (will be `WHATSAPP` later)

- **Waitlist management:**
  - Position calculation: count of existing `WAITING` entries + 1
  - Wait time from `BranchHourlyStats` or default 25 minutes
  - Status tracking with `position_when_added` and `estimated_wait_minutes`

- **User profile operations:**
  - Get profile: returns user data including preferred cuisines, branch IDs, notes
  - Update profile: upsert-style, updates only provided fields (name, cuisines, branch_ids, notes)

- **Peak times:**
  - Queries `BranchHourlyStats` for branch, ordered by `avg_occupancy DESC`, limited to top 5
  - Returns day_of_week, hour, avg_occupancy, avg_wait_minutes

### Design Decisions

- **SQL-only logic (no vectors yet):** All search and filtering uses deterministic SQL queries. Vector similarity search will be added in a future iteration.

- **Branch-level capacity:** Capacity checks are done at the branch level, not table level. Table assignment is simple (first available table with sufficient capacity). No table-level conflict checking yet.

- **Simple occupancy model:** Occupancy is calculated by summing party sizes of overlapping reservations. No complex time-slot booking or table-specific availability yet.

- **Heuristic-based wait times:** When `BranchHourlyStats` is not available, uses simple occupancy-based heuristics. More sophisticated prediction can be added later.

- **In-memory cuisine filtering:** Cuisine filtering is done in Python after fetching branches (to avoid complex SQLAlchemy array operations). Simple substring matching.

- **User auto-creation:** Tools automatically create users if they don't exist when phone number is provided. This simplifies the flow for new customers.

- **Error handling:** All tools use try/except with proper DB session cleanup. Errors are logged and returned in response dicts.

- **DB session management:** Each tool handler creates its own `SessionLocal()` session and ensures cleanup in `finally` blocks. No FastAPI dependency injection in tools (keeps them independent).

### Tool Input/Output Schemas

- **search_restaurants:**
  - Input: `party_size` (int), `time` (ISO string), `city` (optional), `cuisine` (optional), `max_results` (optional)
  - Output: List of branches with `branch_id`, `restaurant_name`, `branch_name`, `city`, `cuisines`, `max_capacity`, `estimated_occupancy`, `estimated_wait_minutes`, `score`

- **check_availability:**
  - Input: `branch_id`, `party_size`, `time`
  - Output: `is_available`, `estimated_wait_minutes`, `occupancy_ratio`, `can_overbook_safely`

- **create_reservation:**
  - Input: `branch_id`, `party_size`, `time`, `phone_number`, `name` (optional), `special_requests` (optional)
  - Output: `reservation_id`, `status`, `branch_id`, `start_time`, `end_time`, `table_id`

- **add_to_waitlist:**
  - Input: `branch_id`, `party_size`, `time`, `phone_number`
  - Output: `waitlist_id`, `position`, `estimated_wait_minutes`

- **get_user_profile:**
  - Input: `phone_number`
  - Output: `exists`, `user_id`, `name`, `preferred_cuisines`, `preferred_branch_ids`, `notes`

- **update_user_profile:**
  - Input: `phone_number`, `name` (optional), `preferred_cuisines` (optional), `preferred_branch_ids` (optional), `notes` (optional)
  - Output: `user_id`, `updated`

- **get_peak_times:**
  - Input: `branch_id`
  - Output: `peak_hours` (list of `{day_of_week, hour, avg_occupancy, avg_wait_minutes}`)

### Simplifications and Assumptions

- **No table-level conflict checking:** Table assignment doesn't check if table is already reserved at that time. Capacity is branch-level only.

- **No timezone handling:** ISO strings are parsed but timezone handling is basic. Production should use proper timezone-aware logic.

- **Simple scoring:** Search ranking uses basic heuristic. No machine learning or complex recommendation logic yet.

- **No reservation validation:** Doesn't check if branch is open at requested time (opening_hours not validated).

- **No overbooking prevention:** `can_overbook_safely` is informational only. Actual overbooking logic not implemented.

- **Channel hardcoded:** Reservations created with `channel="DEBUG"`. Will be updated to `WHATSAPP` when Twilio integration is added.

### Example Usage

**Search restaurants:**
```json
POST /debug/brain
{
    "message": "Find a place for 4 people in Bangalore at 8 PM for North Indian food"
}
```

**Create reservation:**
```json
POST /debug/brain
{
    "message": "Book a table for 4 at branch 5 on 2024-01-15T20:00:00+05:30. My number is +919876543210"
}
```

**Add to waitlist:**
```json
POST /debug/brain
{
    "message": "If branch 5 is not available, put me on the waitlist. Party of 4, time 2024-01-15T20:00:00+05:30, phone +919876543210"
}
```

**Get peak times:**
```json
POST /debug/brain
{
    "message": "What are the peak times for branch 3?"
}
```

### Next Steps (Not Implemented)

- Table-level conflict checking and availability
- Opening hours validation
- Overbooking prevention logic
- Vector similarity search for recommendations
- LLM re-ranking of search results
- Multi-step tool call chains (e.g., search → check availability → create reservation)
- Twilio WhatsApp webhook integration
- Session memory management
- Long-term user preference learning

---

## Iteration 5 - Session memory and Twilio WhatsApp webhook

**Date:** WhatsApp integration and conversational memory

**Goal:** Add session memory and Twilio WhatsApp webhook integration to enable multi-turn conversations with users via WhatsApp, preserving context across messages.

### Files Created

- **Session memory:**
  - `app/core/session.py` - Session memory abstraction:
    - `SessionState` Pydantic model with `messages` list and timestamps
    - `SessionStore` abstract base class interface
    - `InMemorySessionStore` implementation using `dict[str, SessionState]`
    - `append_message()` helper function for adding messages with history trimming

- **Twilio webhook:**
  - `app/api/routes_twilio.py` - Twilio WhatsApp webhook endpoint:
    - `POST /webhooks/twilio/whatsapp` endpoint
    - Parses Twilio form data (From, Body, ProfileName)
    - Normalizes phone number to session ID
    - Loads/creates session with system message
    - Calls orchestrator with conversation history
    - Returns TwiML XML response

### Files Modified

- **Dependencies:**
  - `app/core/dependencies.py` - Added session store singleton:
    - `get_session_store()` getter function
    - `init_session_store()` initialization function
    - Global `_session_store` instance

- **Application entrypoint:**
  - `app/main.py` - Added:
    - Import and include Twilio router
    - `init_session_store()` call in startup event

- **Reservation tool:**
  - `app/mcp/tools_restaurants.py` - Updated `create_reservation`:
    - Added optional `channel` parameter (defaults to "WHATSAPP")
    - Tool definition updated to include channel in input schema

### Features Implemented

- **In-memory session store:**
  - Per-phone-number session management
  - Session state contains list of `ChatMessage` objects
  - Automatic history trimming: keeps last 12 messages (preserves system message)
  - Timestamps for created_at and updated_at
  - Simple dict-based storage (can be swapped with Redis/DB later)

- **Session helper function:**
  - `append_message()` - Loads session, appends message, trims history, saves state
  - Preserves system message when trimming
  - Configurable max_history (default 12)

- **Twilio webhook flow:**
  1. Receives form-encoded POST from Twilio
  2. Extracts `From` (phone number) and `Body` (message text)
  3. Normalizes phone: removes "whatsapp:" prefix → session_id
  4. Loads existing session or creates new one with system message
  5. Appends user message to session
  6. Calls orchestrator with full conversation history
  7. Appends assistant response to session
  8. Returns TwiML XML response to Twilio

- **System message for WhatsApp:**
  - Includes restaurant context and available tools
  - Mentions user's phone number
  - Instructs to ask clarifying questions and be concise

- **TwiML response format:**
  - XML structure: `<Response><Message>...</Message></Response>`
  - Uses `PlainTextResponse` with `media_type="application/xml"`
  - Error handling returns generic fallback message

### Design Decisions

- **In-memory session store:** Chose simple dict-based storage for development. Easy to swap with Redis or DB-backed implementation later using the same `SessionStore` interface. No external dependencies needed.

- **History trimming:** Keeps last 12 messages to prevent unbounded growth. System message is always preserved. This balances context retention with memory efficiency.

- **Session ID = Phone number:** Uses normalized phone number as session identifier. Simple and natural for WhatsApp conversations. No separate session management needed.

- **No Twilio signature validation:** Skipped for this iteration (dev/demo). Code is structured to add validation later. Production should validate Twilio signatures for security.

- **Channel parameter in reservations:** Added optional `channel` field to `create_reservation` tool. Defaults to "WHATSAPP" but can be overridden. Allows tracking reservation source.

- **Error handling:** Generic error messages returned to users via Twilio. Detailed errors logged server-side. Prevents exposing internal errors to users.

- **System message per session:** System message created once per new session and preserved. Includes user's phone number for context. Can be customized per user in future.

### Current Limitations

- **No Twilio signature validation:** Webhook doesn't verify requests are from Twilio. Should be added for production security.

- **In-memory storage:** Sessions lost on server restart. Not suitable for multi-instance deployments. Can be swapped with Redis/DB later.

- **No error reporting to Twilio:** Errors return generic message. No retry logic or error tracking. Could add webhook status callbacks later.

- **Fixed history length:** Always keeps 12 messages. No dynamic adjustment based on conversation length or token limits.

- **No session expiration:** Sessions persist indefinitely. Could add TTL for inactive sessions in future.

### Webhook URL and Testing

**Twilio webhook URL:**
```
POST /webhooks/twilio/whatsapp
```

**Example curl command to simulate Twilio webhook locally:**
```bash
curl -X POST http://localhost:8000/webhooks/twilio/whatsapp \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "From=whatsapp:+919876543210" \
  -d "Body=Hello, I need a table for 4 people tonight" \
  -d "ProfileName=John Doe"
```

**Expected response (TwiML XML):**
```xml
<?xml version='1.0' encoding='UTF-8'?>
<Response>
  <Message>I'd be happy to help you find a table for 4 people tonight. What time would you prefer, and which city are you in?</Message>
</Response>
```

**Multi-turn conversation example:**
```bash
# First message
curl -X POST http://localhost:8000/webhooks/twilio/whatsapp \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "From=whatsapp:+919876543210" \
  -d "Body=Find me a restaurant in Bangalore"

# Second message (session preserved)
curl -X POST http://localhost:8000/webhooks/twilio/whatsapp \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "From=whatsapp:+919876543210" \
  -d "Body=For 4 people at 8 PM"
```

### Next Steps (Not Implemented)

- Twilio signature validation for webhook security
- Redis or DB-backed session store for production
- Session expiration and cleanup
- Error tracking and reporting
- Webhook status callbacks
- Multi-instance session synchronization
- Dynamic history length based on token limits
- User-specific system message customization

---

## Iteration 6 - Embeddings and vector-based restaurant search

**Date:** Vector similarity search implementation

**Goal:** Introduce embeddings and vector search for restaurant recommendations using pgvector, enabling semantic matching for natural language queries like "cozy veg place" or "family-friendly Italian".

### Files Created

- **Embedding client:**
  - `app/llm/embeddings.py` - `EmbeddingClient` class:
    - Async HTTP client using httpx (similar to LlamaClient)
    - `embed()` method that takes list of texts and returns list of float vectors
    - Validates embedding dimensions match expected (384)
    - Supports Hugging Face Inference API style endpoints
    - Error handling for HTTP/timeout/parsing errors

- **Embedding seeding:**
  - `app/db/seed_embeddings.py` - Script to seed restaurant branch embeddings:
    - Queries all active branches with restaurants
    - Builds descriptive text for each branch (name, city, cuisines, features)
    - Generates embeddings in batches (32 at a time)
    - Upserts into `RestaurantEmbedding` table
    - CLI entry point: `python -m app.db.seed_embeddings`

### Files Modified

- **Configuration:**
  - `app/core/config.py` - Added embedding settings:
    - `EMBEDDING_API_URL` (optional)
    - `EMBEDDING_API_KEY` (optional)
    - `EMBEDDING_MODEL_DIM` (default 384, must match pgvector column)

- **Dependencies:**
  - `app/core/dependencies.py` - Added embedding client management:
    - `get_embedding_client()` - Returns client or None if not configured
    - `init_embedding_client()` - Initializes client if API URL/key provided
    - Logs warning if embedding API not configured (graceful degradation)

- **Application startup:**
  - `app/main.py` - Added `init_embedding_client()` call in startup event

- **Search tool:**
  - `app/mcp/tools_restaurants.py` - Updated `search_restaurants`:
    - Added optional `query_text` parameter to tool definition
    - Vector similarity search when `query_text` provided and embedding client available
    - Falls back to SQL-only logic if embeddings unavailable
    - Combined scoring: 50% vector similarity + 50% availability (occupancy)

- **System prompts:**
  - `app/api/routes_debug.py` - Updated to mention `query_text` parameter
  - `app/api/routes_twilio.py` - Updated to mention semantic matching capability

### Features Implemented

- **Embedding client:**
  - Async HTTP client for embedding API calls
  - Batch processing support (can embed multiple texts at once)
  - Dimension validation (ensures 384-dim vectors)
  - Flexible response parsing (handles different API formats)
  - Graceful error handling

- **Vector similarity search:**
  - Uses pgvector `<->` operator for cosine distance
  - Filters candidates by capacity and city first
  - Ranks top 30 candidates by vector similarity
  - Combines vector rank with occupancy-based scoring
  - Falls back to SQL-only search if embeddings unavailable

- **Scoring algorithm:**
  - **With vector search:** `score = 0.5 * normalized_similarity + 0.5 * (1 - occupancy_ratio)`
  - **Without vector search:** Original logic `score = (1 - occupancy_ratio) * 0.6 + (cuisine_match ? 0.4 : 0.0)`
  - Normalized similarity: converts distance to 0-1 scale (1 = best match)

- **Branch description generation:**
  - Combines restaurant name, branch name, city, cuisines, features
  - Format: "Restaurant: X. Branch: Y in Z. Cuisines: A, B. Features: bar, outdoor seating."
  - Used for embedding generation during seeding

### Design Decisions

- **384-dimension embeddings:** Matches pgvector column definition and common sentence transformer models (e.g., all-MiniLM-L6-v2). Can be adjusted if needed.

- **Graceful degradation:** System works without embeddings. If `EMBEDDING_API_URL` not set, falls back to SQL-only search. No hard dependency on embedding service.

- **Batch embedding:** Seeds embeddings in batches of 32 to avoid API rate limits and improve efficiency.

- **Combined scoring:** 50/50 split between semantic similarity and availability. Balances user intent with practical availability. Can be tuned later.

- **Top-K candidate filtering:** Vector search returns top 30 candidates, then applies occupancy/availability logic. Prevents over-filtering while maintaining relevance.

- **Async in sync context:** Uses `asyncio.run()` to call async embedding client from sync tool handler. Simple and works, though not ideal for high concurrency (acceptable for now).

- **Upsert pattern:** Seeding script updates existing embeddings or creates new ones. Safe to run multiple times.

### How to Run

**1. Seed embeddings:**
```bash
# Set embedding API URL and key in .env first
# Example: EMBEDDING_API_URL=https://api-inference.huggingface.co/models/sentence-transformers/all-MiniLM-L6-v2
#          EMBEDDING_API_KEY=your_key_here

python -m app.db.seed_embeddings
```

**2. Test vector-based search:**
```bash
# Via debug endpoint
curl -X POST http://localhost:8000/debug/brain \
  -H "Content-Type: application/json" \
  -d '{"message": "Find me a cozy veg place in Bangalore for 4 people at 8 PM"}'
```

**Expected flow:**
1. LLM calls `search_restaurants` with `query_text="cozy veg place"`
2. Tool generates embedding for query text
3. Performs vector similarity search in pgvector
4. Combines similarity scores with occupancy
5. Returns ranked results

### Example Queries

- "Find me a cozy veg place in Bangalore for 4 at 8 PM"
- "Family-friendly Italian restaurant with outdoor seating"
- "Quiet place for a date night in Mumbai"
- "Veg restaurant near Indiranagar with good ambiance"

### Current Limitations

- **No embedding model training:** Uses pre-trained models via API. No fine-tuning for restaurant domain.

- **Simple distance normalization:** Vector distance normalization is basic. Could use more sophisticated similarity functions.

- **Fixed scoring weights:** 50/50 split is hardcoded. Could be made configurable or learned.

- **No re-ranking:** Results from vector search are not re-ranked by LLM. Could add LLM-based re-ranking in future.

- **Single embedding per branch:** Each branch has one embedding. Could have multiple embeddings for different aspects (ambiance, cuisine, etc.).

- **No user preference embeddings:** Only branch embeddings implemented. User preference embeddings (UserMemoryEmbedding) not yet used.

### Next Steps (Not Implemented)

- LLM-based re-ranking of vector search results
- Fine-tuned embedding models for restaurant domain
- Multiple embeddings per branch (ambiance, cuisine, etc.)
- User preference embeddings for personalized recommendations
- Configurable scoring weights
- More sophisticated similarity functions
- Embedding cache for frequently queried texts

---

## Iteration 7 - Long-term user preferences and personalization

**Date:** User preference memory and personalization

**Goal:** Add long-term user preference memory and lightweight personalization so the system can remember and reuse user preferences across sessions, providing personalized restaurant recommendations.

### Files Created

- **User memory helpers:**
  - `app/db/user_memory.py` - User preference memory management:
    - `build_user_preference_summary()` - Builds human-readable text summary from user data and visit stats
    - `update_user_memory_embedding()` - Updates/creates UserMemoryEmbedding with summary text and vector embedding

### Files Modified

- **Restaurant tools:**
  - `app/mcp/tools_restaurants.py` - Enhanced tools:
    - `update_user_profile` - Now calls `update_user_memory_embedding()` after profile updates to maintain memory
    - `search_restaurants` - Added optional `phone_number` parameter for personalization:
      - Loads user preferences if phone_number provided
      - Adds preference bonus to scoring (up to 0.3 points)
      - Boosts preferred branches and cuisines in results
    - `get_user_preferences` - New tool to get user preferences with human-readable summary

- **System prompts:**
  - `app/api/routes_debug.py` - Updated to mention:
    - Including phone_number in search_restaurants for personalization
    - Using update_user_profile when user states preferences
  - `app/api/routes_twilio.py` - Updated with same guidance for WhatsApp context

### Features Implemented

- **User preference summary:**
  - Combines preferred cuisines, preferred branch IDs, notes (veg, seating preferences)
  - Includes visit statistics (most visited branches)
  - Generates concise text like: "User likes North Indian and Chinese, prefers branches [1, 2, 3], vegetarian, frequently visits branch 5"

- **Memory embedding updates:**
  - Automatically updates UserMemoryEmbedding when profile changes
  - Generates embedding for summary text (384-dim vector)
  - Upsert pattern: updates existing or creates new embedding
  - Non-blocking: embedding failures don't break profile updates (logged as warnings)

- **Personalization in search:**
  - Preference bonus calculation:
    - +0.2 for preferred branch match
    - +0.2 for preferred cuisine match
    - Capped at 0.3 total bonus
  - Applied to both vector-based and SQL-only search paths
  - Final score includes preference bonus: `base_score + pref_bonus`

- **New tool: get_user_preferences:**
  - Returns structured preferences (cuisines, branch IDs, notes)
  - Includes human-readable summary text
  - Useful for LLM to understand user context

### Design Decisions

- **Embedding failures don't break tools:** Memory embedding updates are wrapped in try/except. If embedding fails, profile update still succeeds. This ensures robustness when embedding API is unavailable.

- **Simple preference bonus:** Fixed bonus amounts (0.2 per match, 0.3 cap) keep scoring predictable and debuggable. No complex ML-based weighting yet.

- **Summary text structure:** Combines structured fields (cuisines, branches) with visit stats. Simple concatenation format. Can be enhanced later with templates or more sophisticated summarization.

- **Non-intrusive personalization:** Preference bonus is additive, not replacing base scoring. Users without preferences get same results as before. Personalization is a "nice to have" enhancement.

- **Memory updated on profile changes:** Every `update_user_profile` call triggers memory refresh. Keeps embeddings in sync with structured preferences. Could be optimized to only update when relevant fields change, but current approach is simpler and more reliable.

- **Optional phone_number in search:** Personalization is opt-in via phone_number parameter. LLM decides when to use it. Doesn't break existing flows that don't provide phone_number.

### How It Works

**1. User states preferences:**
```
User: "I am vegetarian and prefer North Indian places around Indiranagar."
```

**2. LLM calls update_user_profile:**
```json
{
  "phone_number": "+919876543210",
  "preferred_cuisines": ["North Indian"],
  "notes": {"veg": true},
  "preferred_branch_ids": [1, 2, 3]  // Indiranagar branches
}
```

**3. Tool updates profile and memory:**
- Updates User.preferred_cuisines, notes, preferred_branch_ids
- Calls `update_user_memory_embedding()`:
  - Builds summary: "User likes North Indian, prefers branches [1, 2, 3], vegetarian"
  - Generates embedding for summary
  - Upserts into UserMemoryEmbedding

**4. Later search query:**
```
User: "Find me a place for dinner today"
```

**5. LLM calls search_restaurants with phone_number:**
```json
{
  "party_size": 2,
  "time": "2024-01-15T20:00:00+05:30",
  "phone_number": "+919876543210"
}
```

**6. Tool personalizes results:**
- Loads user preferences (North Indian, branches [1,2,3], veg)
- For each branch:
  - Base score calculated (availability + similarity)
  - Preference bonus added:
    - If branch_id in [1,2,3] → +0.2
    - If cuisine matches "North Indian" → +0.2
  - Final score = base_score + pref_bonus (capped at 0.3)
- Results ranked with personalized scores

**7. User sees personalized recommendations:**
- North Indian restaurants in Indiranagar appear higher
- Vegetarian-friendly options boosted
- Preferred branches ranked higher even if slightly less available

### Example User Conversation

**Conversation 1 - Setting preferences:**
```
User: "I am vegetarian and prefer North Indian places around Indiranagar."

Assistant: "Got it! I've saved your preferences. You prefer vegetarian North Indian restaurants in Indiranagar. I'll keep this in mind for future recommendations."
```

**Conversation 2 - Personalized search:**
```
User: "Find me a place for dinner today"

Assistant: "I found some great options for you! Based on your preferences for North Indian vegetarian food in Indiranagar, here are my top recommendations:
1. Spice Garden - Indiranagar Outlet (North Indian, vegetarian-friendly)
2. Curry Leaf - Indiranagar Outlet (South Indian, but has good veg options)
..."
```

The system remembers the user's preferences and personalizes the search results accordingly.

### Current Limitations

- **Fixed bonus amounts:** Preference bonus is hardcoded (0.2 per match, 0.3 cap). Could be made configurable or learned from user behavior.

- **No visit-based learning:** UserVisitStats exist but aren't automatically used to infer preferences. Could add logic to update preferences based on frequent visits.

- **Simple summary format:** Summary text is basic concatenation. Could use templates or more sophisticated NLP for better summaries.

- **No preference decay:** Preferences never expire. Could add time-based decay for old preferences.

- **Memory embedding not used in search yet:** UserMemoryEmbedding exists but isn't used for semantic matching yet. Could add vector similarity between user memory and restaurant embeddings.

### Next Steps (Not Implemented)

- Automatic preference learning from visit patterns
- Vector similarity between user memory and restaurant embeddings
- Preference decay and time-based weighting
- More sophisticated summary generation
- Configurable preference bonus weights
- Preference conflict resolution (e.g., user says "I don't like X" after previously preferring it)

---

## Iteration 8 - Production hardening (logging, security, rate limiting)

**Date:** Production readiness improvements

**Goal:** Make the system production-ready by adding observability, robust error handling, Twilio webhook security, rate limiting, and deployment documentation.

### Files Created

- **Logging utilities:**
  - `app/core/log_utils.py` - Structured logging helpers:
    - `generate_request_id()` - UUID4 request ID generation
    - `get_logger()` - Module-level logger wrapper
    - `set_request_id()` / `get_request_id()` - Context variable management for request IDs
    - `format_log_message()` - Helper to format messages with context fields
    - `RequestContextFilter` - Logging filter that adds request_id to all log records

- **Twilio security:**
  - `app/core/twilio_security.py` - Twilio signature validation:
    - `validate_twilio_signature()` - HMAC-SHA1 signature validation per Twilio docs
    - Uses constant-time comparison to prevent timing attacks

- **Rate limiting:**
  - `app/core/rate_limit.py` - Simple in-memory rate limiter:
    - `SimpleRateLimiter` class with sliding window algorithm
    - Configurable max_requests and window_seconds
    - Methods: `allow()`, `reset()`, `get_count()`

- **Docker:**
  - `Dockerfile` - Production Docker image:
    - Based on python:3.11-slim
    - Installs dependencies from pyproject.toml
    - Exposes port 8000
    - Runs uvicorn server

### Files Modified

- **Logging configuration:**
  - `app/core/logging.py` - Updated to include RequestContextFilter in all log handlers
  - Log format now includes `[req_id=...]` in every message

- **Twilio webhook:**
  - `app/api/routes_twilio.py` - Enhanced with:
    - Request ID generation and context setting
    - Structured logging (incoming message, phone, request_id, tool usage)
    - Twilio signature validation (production only)
    - Rate limiting check before processing
    - Improved error handling with TwiML responses

- **Debug endpoint:**
  - `app/api/routes_debug.py` - Added structured logging with request IDs

- **Orchestrator:**
  - `app/llm/orchestrator.py` - Enhanced logging:
    - Logs LLM calls with tool count
    - Logs response type (message vs tool_call)
    - Logs tool execution with argument keys (not values for privacy)
    - Logs errors with full context

- **Application entrypoint:**
  - `app/main.py` - Added:
    - Global exception handlers (HTTPException, ValidationError, catch-all)
    - Rate limiter initialization
    - TwiML error responses for Twilio routes
    - JSON error responses for other routes

- **Dependencies:**
  - `app/core/dependencies.py` - Added rate limiter singleton:
    - `get_rate_limiter()` getter
    - `init_rate_limiter()` initialization (20 requests per 60 seconds)

- **Documentation:**
  - `README.md` - Added production deployment section:
    - Configuration requirements
    - Twilio signature validation behavior
    - Rate limiting policy
    - Session store limitations
    - Docker deployment instructions
  - `.env.example` - Added embedding API configuration fields

### Features Implemented

- **Structured logging with request correlation:**
  - Every request gets unique request_id (UUID4)
  - Request ID propagated via context variables
  - All logs include request_id for traceability
  - Logs capture: phone_number, tool usage, errors, response previews
  - Full flow traceable: webhook → orchestrator → LLM → tool → response

- **Twilio signature validation:**
  - HMAC-SHA1 signature validation per Twilio documentation
  - Validates URL + sorted POST parameters
  - Constant-time comparison to prevent timing attacks
  - Enforced only in production when TWILIO_AUTH_TOKEN is set
  - Returns 403 with TwiML message if invalid
  - Skipped in development for easier local testing

- **Rate limiting:**
  - In-memory sliding window rate limiter
  - Policy: 20 requests per 60 seconds per phone number
  - Applied before heavy processing (orchestrator calls)
  - Returns polite TwiML message when limit exceeded
  - Prevents spam and runaway loops

- **Centralized error handling:**
  - Global exception handler catches all unhandled exceptions
  - HTTPException handler for expected errors
  - ValidationError handler for request validation
  - Twilio routes always return 200 with TwiML (prevents retries)
  - Debug routes return JSON with 500 status
  - All errors logged with full stack traces and request IDs

- **Docker support:**
  - Production-ready Dockerfile
  - Multi-stage build (if needed later)
  - Exposes port 8000
  - Runs uvicorn server

### Design Decisions

- **Request ID via context variables:** Uses Python `contextvars` for thread-safe request ID propagation. Works with async FastAPI without issues.

- **Logging format:** Simple text format with `[req_id=...]` prefix. Easy to grep and parse. Could be enhanced to JSON format later for log aggregation tools.

- **Twilio validation in production only:** Signature validation skipped in development to avoid fighting with local testing. Production enforces it when token is set.

- **In-memory rate limiting:** Simple dict-based implementation. Sufficient for single-instance deployments. Can be swapped with Redis later for multi-instance.

- **Error responses:** Twilio always gets 200 with TwiML to prevent retry loops. Other endpoints get proper HTTP status codes. User-friendly error messages hide internal details.

- **Privacy in logs:** Tool arguments logged as keys only, not values. Prevents logging sensitive data (phone numbers, personal info) in tool arguments.

- **Non-blocking error handling:** Errors in logging/rate limiting don't break the main flow. System degrades gracefully.

### Rate Limit Policy

- **Limit:** 20 requests per 60 seconds per phone number
- **Window:** Sliding 60-second window
- **Action on exceed:** Returns TwiML message asking user to wait
- **Scope:** Per phone number (session_id)

### Twilio Signature Validation

- **When enforced:** `APP_ENV=production` AND `TWILIO_AUTH_TOKEN` is set
- **Algorithm:** HMAC-SHA1 of (URL + sorted POST params), base64-encoded
- **Header:** `X-Twilio-Signature`
- **On failure:** Returns 403 with "Unauthorized request." TwiML message
- **In development:** Validation skipped, logged as debug message

### Example Log Lines

**Typical WhatsApp request flow:**
```
2024-01-15 20:30:45 - app.api.routes_twilio - INFO - [req_id=abc123-def456] Received WhatsApp message phone_number=+919876543210 body_preview=Find me a restaurant...
2024-01-15 20:30:45 - app.api.routes_twilio - INFO - [req_id=abc123-def456] Starting conversation handling phone_number=+919876543210
2024-01-15 20:30:45 - app.llm.orchestrator - INFO - [req_id=abc123-def456] Calling LLM tool_count=8
2024-01-15 20:30:46 - app.llm.orchestrator - INFO - [req_id=abc123-def456] LLM returned tool call tool_name=search_restaurants
2024-01-15 20:30:46 - app.llm.orchestrator - INFO - [req_id=abc123-def456] Executing tool tool_name=search_restaurants arg_keys=party_size,time,city,query_text
2024-01-15 20:30:46 - app.llm.orchestrator - INFO - [req_id=abc123-def456] Tool executed successfully tool_name=search_restaurants
2024-01-15 20:30:47 - app.llm.orchestrator - INFO - [req_id=abc123-def456] Calling LLM with tool result
2024-01-15 20:30:47 - app.api.routes_twilio - INFO - [req_id=abc123-def456] Conversation completed phone_number=+919876543210 response_preview=I found some great options...
```

### Error Scenarios

**1. Invalid Twilio signature in production:**
```
Request: POST /webhooks/twilio/whatsapp (with invalid signature)
Response: 403, TwiML: "Unauthorized request."
Log: WARNING - [req_id=xyz] Invalid Twilio signature phone_number=+919876543210
```

**2. Rate limit exceeded:**
```
Request: POST /webhooks/twilio/whatsapp (21st request in 60 seconds)
Response: 200, TwiML: "You're sending messages too quickly. Please wait a moment and try again."
Log: WARNING - [req_id=xyz] Rate limit exceeded phone_number=+919876543210
Orchestrator: NOT called (rate limited before processing)
```

**3. Unhandled exception in orchestrator:**
```
Request: POST /webhooks/twilio/whatsapp
Error: Database connection lost during tool execution
Response: 200, TwiML: "Sorry, something went wrong on our end. Please try again in a moment."
Log: ERROR - [req_id=xyz] Unhandled exception path=/webhooks/twilio/whatsapp error=... (full stack trace)
```

### Current Limitations

- **In-memory rate limiting:** Only works for single-instance deployments. Multiple instances don't share rate limit state. Need Redis for true distributed rate limiting.

- **In-memory session store:** Sessions lost on restart. Not suitable for high availability. Need Redis or DB-backed store.

- **No log aggregation:** Logs go to stdout. No automatic log shipping to external systems (CloudWatch, Datadog, etc.). Can be added via logging handlers.

- **Simple error messages:** Generic error messages to users. No detailed error reporting or retry logic. Could add error tracking (Sentry, etc.) later.

- **No metrics:** No Prometheus/metrics endpoint. Can't track request rates, error rates, latency, etc. Could add later.

- **Twilio validation skipped in dev:** Makes local testing easier but could hide validation bugs. Consider adding test mode with validation.

### Next Steps (Not Implemented)

- Redis-based rate limiting and session store
- JSON structured logging for log aggregation
- Metrics endpoint (Prometheus)
- Error tracking integration (Sentry, etc.)
- Request tracing (OpenTelemetry)
- Health check improvements (check LLM, embedding client availability)
- Graceful shutdown handling
- Request timeout configuration
- Log rotation and retention policies

