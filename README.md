# Central City Parking Assistant

A parking information and reservation system that combines a RAG chatbot, a human-in-the-loop administrator service, LangGraph orchestration, and a Model Context Protocol (MCP) filesystem writer.

---

## 1. Architecture Description

The system has four main parts connected over local HTTP, SQLite, and MCP stdio:

1. **User Assistant & RAG Layer (`parking_dude.py`, `guardrails.py`, `graph.py`)**
   - Screens user messages for prompt injection, data-extraction attempts, and PII (`guardrails.py`).
   - Answers parking questions from `.txt` files in `data/` indexed in a persistent Chroma vector store (`chroma_langchain_db/`) using `nomic-embed-text` embeddings and `qwen2.5:7b` (`parking_dude.py`).
   - Collects step-by-step reservation details, saves pending reservations to SQLite (`sql_db/parking.db`), and orchestrates execution across the graph (`graph.py`).
2. **Admin REST Server (`admin_side_llm.py`)**
   - FastAPI service running on `http://127.0.0.1:8001` that reads and updates `sql_db/parking.db`.
   - Generates short messages for the administrator and customer using `qwen2.5:7b`, exposes endpoints for pending requests and decisions, and calls `MCP_stuff.py` when a reservation is approved.
3. **Admin Assistant Agent (`admin_chat.py`)**
   - LangChain tool-calling agent backed by `qwen2.5:7b` and a `SqliteSaver` checkpointer (`sql_db/admin_checkpoints.db`).
   - Lets the administrator list pending requests and approve or reject reservations by ID through the FastAPI server.
4. **MCP Filesystem Storage (`MCP_stuff.py`)**
   - Spawns `@modelcontextprotocol/server-filesystem` over `stdio` via `npx`, scoped to `reservations_data/`.
   - Appends confirmed bookings to `reservations_data/confirmed_reservations.txt`.

### Data & Control Flow

```text
User message -> guardrails.py -> parking_dude.py / graph.py
  - Question / Guard block -> Chroma RAG (qwen2.5:7b) or block message -> reply
  - Reservation confirmed ("yes") -> insert 'pending' row in sql_db/parking.db
       -> POST /requests to admin_side_llm.py (:8001)
       -> Admin reviews via admin_chat.py or REST API (GET /requests/pending, POST /requests/{id}/decision)
       -> If approved: update status='approved' in SQLite + write_confirmed_reservation() via MCP
          -> append line to reservations_data/confirmed_reservations.txt
       -> If rejected: update status='rejected' in SQLite (no MCP write)
  - Customer checks in -> GET /requests/{id} -> updates local status and shows decision
```

### Project Files

| Path | Role |
|---|---|
| `parking_dude.py` | Customer assistant: incremental Chroma sync, RAG Q&A, multi-turn reservation form, SQLite helpers, and update polling. |
| `graph.py` | LangGraph workflow (`user_node`, `admin_node`, `record_node`) with `MemorySaver`. |
| `admin_side_llm.py` | FastAPI server on `:8001` bridging customer requests, admin decisions, SQLite, and MCP writes. |
| `admin_chat.py` | CLI agent for the administrator with `list_pending` and `decide` tools and `SqliteSaver` memory. |
| `MCP_stuff.py` | Field validation, duplicate checking, locking/retries, and MCP filesystem client writing confirmed reservations. |
| `guardrails.py` | Prompt-injection/data-extraction blocking and Presidio + regex PII redaction. |
| `evaluate.py` | `pytest` RAG evaluation suite writing `evaluation_report_stage1.md`. |
| `test_guardrails.py` | Guardrail check script. |
| `test_of_integration.py` | Integration tests for guardrails, RAG, admin approval/rejection, and MCP recording. |
| `load_tests.py` | Load and stress checks for chatbot turns, admin endpoints, and MCP storage. |
| `data/` | Source `.txt` documents for RAG. |
| `chroma_langchain_db/` | Persistent Chroma vector index (auto-built on startup). |
| `sql_db/parking.db` | Shared SQLite database storing reservations and `admin_note` messages. |
| `sql_db/admin_checkpoints.db` | SQLite checkpoint database for `admin_chat.py` threads. |
| `reservations_data/confirmed_reservations.txt` | Output log of approved reservations written via the MCP server. |

---

## 2. Agent and Server Logic

### Input Guardrails & Routing (`guardrails.py`, `parking_dude.py`)
- `apply_input_guard(text)` returns `("block", text)` if the text matches prompt-injection or data-extraction patterns, returning `BLOCK_MESSAGE` without calling the LLM or touching the database.
- Otherwise, `redact_pii` anonymizes PII (using Presidio when available plus regex rules for emails, phone numbers, cards, and license plates) and returns `("redact", cleaned)` or `("pass", text)`.
- Active reservation steps receive the original user text so valid names and license plates are not altered before validation, while new intents and RAG queries use the cleaned text.

### RAG & Reservation Flow (`parking_dude.py`)
- **RAG**: `sync_index()` loads `data/**/*.txt`, splits text with `RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=100)`, computes SHA-1 chunk IDs (`source\x00text`), and incrementally adds/removes chunks in Chroma. `retrieve_stuff()` keeps top-`K` (`K=3`) chunks with relevance score `>= 0.45` (`THRESHOLD`), and `answer()` prompts `qwen2.5:7b` to answer strictly from `<context>` or refuse if missing.
- **Reservations**: `STEPS` walks through `first_name`, `last_name`, `car_number`, `start_time`, and `end_time` with format and future/end-after-start checks. Typing a cancel word or `"no"` at confirmation discards the draft. Confirming `"yes"` saves a `'pending'` row to `sql_db/parking.db`, posts to `/requests` on the admin server, adds the reservation ID to `WATCHING`, and resets the active draft. Because `input()` blocks in terminal mode, `check_updates()` polls `GET /requests/{id}` whenever the user sends a message.

### LangGraph Orchestration (`graph.py`)
- `StateGraph` compiles with `MemorySaver` around three nodes:
  - `user_node`: Checks updates, applies input guardrails, runs RAG or advances the reservation form, and saves confirmed reservations to SQLite.
  - `admin_node`: Sends the request to `/requests` and polls `GET /requests/{id}` until the status becomes `"approved"` or `"rejected"` (or timeout).
  - `record_node`: Runs only when the decision is `"approved"`, calling `write_confirmed_reservation()` to record the booking via MCP.

### Admin Server & Admin Agent (`admin_side_llm.py`, `admin_chat.py`)
- **FastAPI server (`:8001`)**:
  - `GET /` redirects to `/docs`.
  - `POST /requests` formats a brief admin prompt with `qwen2.5:7b` and prints `[NEW] ...` on the server console.
  - `GET /requests/pending` returns all rows in `reservations` with `status='pending'` formatted via `to_api()` (`id -> reservation_id`, `admin_note -> user_message`).
  - `POST /requests/{reservation_id}/decision` checks that the row exists (`404`) and is still pending (`409`), updates `status` to `"approved"` or `"rejected"`, generates a short customer `user_message` saved in `admin_note`, and—when `approve=True`—calls `write_confirmed_reservation(result)` and attaches `file_written` and `file_message`.
  - `GET /requests/{reservation_id}` returns the current record for polling.
- **Admin agent (`admin_chat.py`)**: Uses `create_agent` with `qwen2.5:7b` and `SqliteSaver` keyed by `thread_id` (default `"admin-main"`). It exposes `list_pending` and `decide(reservation_id, approve, reason)` and is instructed not to guess IDs or decide without explicit administrator instruction.

### MCP Filesystem Recording (`MCP_stuff.py`)
- `write_confirmed_reservation(row, attempts=3)` validates `first_name`, `last_name`, `car_number`, `start_time`, and `end_time`, and verifies `end_time > start_time`.
- Acquires `file_lock` and runs `append_reservation()` over `MultiServerMCPClient` (`npx -y @modelcontextprotocol/server-filesystem <DATA_DIR>`), listing `reservations_data/`, reading `confirmed_reservations.txt` if present, skipping if the `Name | Plate | Start -> End | ` prefix already exists, and writing the updated file with retries on failure.

---

## 3. Setup and Deployment Guidelines

### Prerequisites
- Python 3.10+ and `pip`
- Node.js with `npx` available on `PATH` (so `npx -y @modelcontextprotocol/server-filesystem` can run)
- [Ollama](https://ollama.com) installed locally with required models pulled:
  ```bash
  ollama pull qwen2.5:7b
  ollama pull nomic-embed-text
  ```
- Python dependencies installed in your environment:
  ```bash
  pip install fastapi uvicorn requests \
              langchain-ollama langchain-core langchain-text-splitters \
              langchain-chroma langchain-community langchain \
              langchain-mcp-adapters langgraph chromadb pytest
  ```

### Running the System
1. **Start Ollama** (if not already running as a service):
   ```bash
   ollama serve
   ```
2. **Start the Admin REST Server** from the project directory (`Practical-Task`):
   ```bash
   uvicorn admin_side_llm:app --host 127.0.0.1 --port 8001
   ```
3. **Start the Admin Chat Agent** in a second terminal:
   ```bash
   python admin_chat.py
   ```
   Optional thread name: `python admin_chat.py shift-1`
4. **Start the Customer Assistant** in a third terminal:
   ```bash
   python parking_dude.py
   ```

### Testing & Verification
- Guardrails check: `python test_guardrails.py`
- RAG evaluation (generates `evaluation_report_stage1.md`): `pytest evaluate.py -v`
- Integration tests (requires `admin_side_llm:app` running on `:8001`): `pytest test_of_integration.py -v`
- Load tests: `python load_tests.py`

### Deployment & Persistence Notes
- **Local binding & ports**: By default, `parking_dude.py` and `admin_chat.py` point to `ADMIN_URL = "http://127.0.0.1:8001"`. Keep the FastAPI server bound to `127.0.0.1` unless you intentionally configure network access and authentication.
- **Persistent state**: Keep `sql_db/parking.db`, `sql_db/admin_checkpoints.db`, `chroma_langchain_db/`, `data/`, and `reservations_data/confirmed_reservations.txt` across restarts. Delete `chroma_langchain_db/` if you need a full index rebuild from `data/`.
- **Clean up test data**: Remove synthetic test entries from `sql_db/parking.db` and `reservations_data/confirmed_reservations.txt` before production or demo use.