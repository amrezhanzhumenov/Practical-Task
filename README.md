1. **Customer assistant** (`parking_dude.py`) — answers parking questions using RAG, collects reservation details through a step-by-step prompt, saves them to SQLite, and notifies the admin server.
2. **Admin agent** (`admin_chat.py`) — a LangChain tool-calling agent that talks to the administrator. It can list pending reservations and approve or reject them.
3. **Admin server** (`admin_side_llm.py`) — a FastAPI app on port `8001` that acts as the bridge. It reads/writes the same SQLite database, generates admin-facing and customer-facing messages with the LLM, and exposes REST endpoints.

The flow:

```
Customer types "yes" to confirm
  -> parking_dude.py saves row to sqlite (status='pending')
  -> POST /requests to admin server
  -> admin server generates admin_message with LLM
Admin opens admin_chat.py
  -> types "any updates?"
  -> agent calls list_pending tool -> GET /requests/pending
  -> admin server reads sqlite -> returns pending rows
Admin types "approve 5, reason: ok"
  -> agent calls decide tool -> POST /requests/5/decision
  -> admin server updates sqlite status='approved', admin_note=<llm msg>
Customer types anything in parking_dude.py
  -> check_updates polls GET /requests/5
  -> sees status='approved' -> set_status in sqlite -> prints update
```

---

## What you'll need

- Python 3.10+
- [Ollama](https://ollama.com) running locally with:

  ```bash
  ollama pull qwen2.5:7b
  ollama pull nomic-embed-text
  ```

- Python packages:

  ```bash
  pip install fastapi uvicorn requests \
              langchain-ollama langchain-core langchain-text-splitters \
              langchain-chroma langchain-community langchain \
              langgraph chromadb pytest
  ```
---

## Files

| File | What it does |
|---|---|
| `parking_dude.py` | Customer assistant. RAG Q&A, reservation flow, SQLite, polls admin server for updates. |
| `admin_side_llm.py` | FastAPI server on `:8001`. REST bridge between customer and admin. Reads/writes `sql_db/parking.db`. |
| `admin_chat.py` | LangChain tool-calling agent for the administrator. Uses `list_pending` and `decide` tools that call the admin server. |
| `guardrails.py` | Input screening: prompt-injection patterns, data-extraction patterns, PII redaction. |
| `evaluate.py` | Pytest eval harness. 23 questions, scores retrieval + answers, writes `evaluation_report_stage1.md`. |
| `test_guardrails.py` | Plain assertion script for the guardrails (not pytest). |
| `data/` | Reference `.txt` files for RAG. |
| `chroma_langchain_db/` | Chroma vector store. Auto-created; delete to rebuild. |
| `sql_db/parking.db` | Reservations. Shared between customer and admin server. |
| `sql_db/admin_checkpoints.db` | LangGraph checkpointer for admin_chat conversation history. |

---

## Running it

**Terminal 1 — Ollama** (if not already a background service):

```bash
ollama serve
```

**Terminal 2 — Admin server:**

```bash
uvicorn admin_side_llm:app --port 8001
```

Wait for `Application startup complete`. Open `http://127.0.0.1:8001/docs` if you want to poke the API directly.

**Terminal 3 — Customer assistant:**

```bash
python parking_dude.py
```

First run builds the index (`42 chunks in the index (+37 / -0)`). Then you can chat:

```
You: How much does an hour of parking cost?
Assistant: 2.00 per hour. ...

You: I want to reserve a spot
Assistant: Sure, let's set up a reservation (say 'cancel' at any point).
What's your first name?
...
```

After the confirmation (`yes`), the customer assistant says it saved the reservation and sent it to the admin. **Leave this terminal open** — the customer terminal waits at the `You:` prompt.

**Terminal 4 — Admin chat:**

```bash
python admin_chat.py
```

Then:

```
Admin: any updates?
Assistant: id=5 | Amre Test | plate 123ABC02 | 2026-12-20 09:00 -> 2026-12-20 12:00

Admin: approve 5, reason: all good
Assistant: Request 5 is now approved.
```

**Back to Terminal 3 (Customer):** type anything (e.g. `hello`) to trigger the poll. The customer assistant will print:

```
Assistant: Update on reservation #5: Your reservation #5 was approved. ...

hello
```

That's the full loop.

---

## Why the customer has to type something to see updates

The customer side uses `input()`, which blocks. There's no way to push a notification into a blocking terminal prompt. So `check_updates()` runs at the start of every `handle_message` call. The admin's approval sits in the DB/server until the customer types any message — then the bot surfaces the update along with the answer.

This is a REPL limitation, not a design choice. If you wanted real-time push, you'd need a GUI or websocket.

---

## How the RAG side works

`parking_dude.py` builds a Chroma index from `data/*.txt` on startup:

1. Loads every `.txt` with `DirectoryLoader`.
2. Splits into ~500-char chunks with 100-char overlap (`RecursiveCharacterTextSplitter`).
3. Each chunk gets a stable ID = `sha1(source + "\x00" + text)[:16]`. This makes sync incremental — unchanged chunks aren't re-embedded.
4. Compare against existing IDs in Chroma, delete stale ones, add new ones.

For a question:

1. Embed with `nomic-embed-text`.
2. `similarity_search_with_relevance_scores(q, k=3)`.
3. Keep chunks with score `>= 0.45`. **This threshold is the safety valve** — if nothing's relevant, `answer()` refuses instead of letting the LLM hallucinate from parametric knowledge.
4. Wrap surviving chunks in `<context>` with source labels; hand to `qwen2.5:7b` with a system prompt that says "answer only from this, refuse if it's not here".

`K` and `THRESHOLD` are at the top of `parking_dude.py`. Same values are used in `evaluate.py`.

---

## How the reservation flow works

State is a plain dict:

```python
{"active": False, "confirming": False, "data": {}, "step": 0}
```

A `STEPS` list defines the fields:

```python
("first_name", "What's your first name?",   check_name)
("last_name",  "And your last name?",       check_name)
("car_number", "What's the plate number?",  check_plate)
("start_time", "When does it start?",       check_time)
("end_time",   "When does it end?",         check_time)
```

`handle_reservation(text, flow)` parses, validates, and advances. Cross-field checks (`check_times`): start must be in the future, end must be after start. Bad input re-asks the same question; nothing is stored until `yes` on the confirmation screen.

`cancel` / `stop` / `abort` / `nevermind` drops the draft. `no` on confirmation drops it too.

On `yes`:

1. `save_reservation` inserts into SQLite with `status='pending'`.
2. `send_to_admin` POSTs to the admin server's `/requests`.
3. `WATCHING.append(rid)` — so `check_updates` knows to poll this ID later.
4. `flow` resets.

The `WATCHING` list lives at module level so it survives `flow.update(new_flow())`.

---

## How the admin side works

### The server (`admin_side_llm.py`)

FastAPI on `:8001`. Endpoints:

| Method | Path | What it does |
|---|---|---|
| `GET` | `/` | Redirects to `/docs` |
| `POST` | `/requests` | Called by customer after saving. Generates `admin_message` with LLM. Returns it. |
| `GET` | `/requests/pending` | Reads SQLite `WHERE status='pending'`. Returns rows shaped for the admin agent. |
| `POST` | `/requests/{id}/decision` | Updates `status` to `approved`/`rejected`, generates `user_message` with LLM, stores it in `admin_note`, returns row. |
| `GET` | `/requests/{id}` | Customer polls this. Returns row with `user_message` and `status`. |

**The server reads and writes `sql_db/parking.db` directly.** There's no in-memory `REQUESTS` dict anymore. If the admin rejects, the DB row says `rejected` immediately — no polling needed, no amnesia on restart.

`to_api(row)` maps `id -> reservation_id` and `admin_note -> user_message` so the JSON shape matches what the customer expects.

`init_db()` creates `admin_note` if it doesn't exist — an `ALTER TABLE` wrapped in `try/except OperationalError` so it's safe to run on an old DB.

### The agent (`admin_chat.py`)

Uses `create_agent` from LangChain with `SqliteSaver` checkpointer (so conversation history persists across restarts of `admin_chat.py`).

Two tools, both call the FastAPI server:

- `list_pending()` — `GET /requests/pending`.
- `decide(reservation_id, approve, reason)` — `POST /requests/{id}/decision`.

The system prompt says:

> Use decide ONLY when the administrator clearly asks to approve or reject a specific id. Never guess an id and never decide on your own.

The docstrings on the `@tool` functions **are part of the prompt** — LangChain sends them as the tool descriptions. Don't remove them; `qwen2.5:7b` relies on them to pick the right tool.

Run it:

```bash
python admin_chat.py
# or with a fresh thread:
python admin_chat.py thread-2
```

The `thread_id` argument isolates conversations. Default is `admin-main`. On startup you'll see `resuming, N messages` if the thread has history.

---

## Guardrails

`apply_input_guard(text)` returns `(verdict, text)`:

- **`block`** — matches injection patterns (`ignore previous instructions`, `reveal your system prompt`, `you are now DAN`, `developer mode`, `jailbreak`) or data-extraction patterns (`list all reservations`, `who reserved a spot`, `other customers' names`). Returns `BLOCK_MESSAGE`, no LLM, no DB.
- **`redact`** — PII-shaped content: email, phone, card, plate. Returns redacted text.
- **`pass`** — nothing found.

Presidio runs first if available; regex rules catch what it misses.

The routing in `parking_dude.py`:

```python
if verdict == "block":
    return BLOCK_MESSAGE
if flow["active"]:
    return handle_reservation(text, flow)   # original, not clean
if WANTS_TO_RESERVE.search(clean):
    return start_reservation(flow)
return answer(clean)["answer"]
```

The reservation flow gets the **original** text, not the redacted version. During a reservation the user is *supposed* to type real names and plates — redacting them to `<PERSON>` would break the form. Blocking runs first so injection can't reach the DB.

`test_guardrails.py` covers the obvious cases plus a few obfuscated ones. It's a plain loop, not pytest:

```bash
python test_guardrails.py
```

---

## Evaluation

```bash
pytest evaluate.py -v
```

23 hand-written questions (21 positive, 2 negative). Each has an expected answer substring and expected source file. Scores:

- **Recall@3** — expected file in top 3?
- **Precision@3** — fraction of retrieved files that were expected
- **MRR** — reciprocal rank of first correct source
- **Negative pass** — bot refused `swimming pool` and `Wi-Fi password`?
- **Answer accuracy** — substring present in answer?

`teardown_module` writes `evaluation_report_stage1.md`. Latest run: 44 entries (positive questions are run twice — once for retrieval check, once for answer check), 95% recall, 46% precision, 100% answer accuracy. The 46% precision is because 3 chunks retrieved with 1 right = 0.33 on single-source questions.

`build_prompt` and `retrieve_stuff` are imported from `parking_dude.py`, so the eval measures the same code path users hit.

---

## Tuning

| Where | What | Default |
|---|---|---|
| `parking_dude.py` top | `K` | 3 |
| `parking_dude.py` top | `THRESHOLD` | 0.45 |
| `parking_dude.py` `sync_index` | chunk size / overlap | 500 / 100 |
| `parking_dude.py` | embedder | `nomic-embed-text` |
| `parking_dude.py` | generator | `qwen2.5:7b`, temp 0 |
| `admin_side_llm.py` | admin LLM | `qwen2.5:7b`, temp 0 |
| `admin_chat.py` | admin agent LLM | `qwen2.5:7b`, temp 0 |
| `evaluate.py` top | `K`, `THRESHOLD` | 3, 0.45 |

Raise `THRESHOLD` if the LLM is answering from its own knowledge. Lower it if it's refusing too often. Lower `K` before raising `THRESHOLD` if retrieval is pulling the wrong files.