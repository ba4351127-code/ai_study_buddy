# AI Study Buddy — Industry Upgrade Plan

## Top-Level Overview

**Goal:** Upgrade the existing AI Study Buddy Streamlit app from a functional prototype to an
industry-quality, demo-ready hackathon project.

**Scope:** All changes are contained inside `app.py`, `db.py`, `utils.py`, `requirements.txt`,
and new supporting files (`.env.example`, `schema.sql`). The single-file UI structure of `app.py`
is preserved. No Docker or CI/CD is added.

**Approach:** Work in 7 focused, independently-reviewable sub-tasks ordered from foundational
fixes (broken model, dependencies) up through security, reliability, multi-user data isolation,
and finally polish.

**Deployment target:** Hackathon demo — plain `pip install -r requirements.txt` + `streamlit run app.py`.

**Database:** Migrate from SQLite to PostgreSQL for proper multi-user data isolation.
User identity is session-based (username entered at app start).

**Non-goals:**
- No Docker / containerization
- No splitting `app.py` into multiple component files
- No CI/CD pipeline
- No frontend redesign beyond the existing Streamlit layout

---

## Sub-Tasks

---

### Sub-Task 1 — Fix Critical Bugs and Pin Dependencies

**Status:** `[x] done`

**Intent:**
Fix two issues that make the app completely broken for any new user:
the wrong model name in `utils.py`, and unpinned package versions in `requirements.txt`
that can break the app silently when dependencies update.
Also add the missing `.env.example` file that the README already references but does not exist.

**Expected Outcomes:**
- `MODEL` in `utils.py` is set to a real, valid Groq model (`llama-3.3-70b-versatile`)
- `requirements.txt` has every package pinned to a specific version
- `.env.example` exists in the repo root with all required environment variable names documented
- `max_tokens` in `utils.py` is raised from `1500` to `4096` so quiz JSON is never truncated

**Todo List:**
1. In `utils.py` line 7, change `MODEL = "openai/gpt-oss-120b"` to `MODEL = "llama-3.3-70b-versatile"`
2. In `utils.py` line 32, change `max_tokens=1500` to `max_tokens=4096`
3. Replace all bare package names in `requirements.txt` with pinned versions (run `pip freeze` mentally or use known stable versions): `streamlit==1.35.0`, `groq==0.9.0`, `scikit-learn==1.5.0`, `python-dotenv==1.0.1`, `pypdf==4.2.0`, `python-docx==1.1.2`, `pandas==2.2.2`, `streamlit-autorefresh==1.0.1`, `psycopg2-binary==2.9.9`, `sqlalchemy==2.0.30`
4. Create `.env.example` in the project root with: `GROQ_API_KEY=your_groq_api_key_here` and `DATABASE_URL=postgresql://user:password@localhost:5432/study_buddy`

**Relevant Context:**
- `utils.py` line 7: `MODEL = "openai/gpt-oss-120b"` — this model does not exist on Groq
- `utils.py` line 32: `max_tokens=1500` — too low; 5-question quiz JSON with feedback exceeds this
- `requirements.txt`: all 8 packages currently unpinned
- `Readme.md` line 26 references `.env.example` but the file does not exist in the repo

---

### Sub-Task 2 — Security: API Key Handling and Input Sanitisation

**Status:** `[ ] pending`

**Intent:**
Remove the unsafe pattern of storing the Groq API key in `st.session_state` where it persists
across reruns and can appear in debug logs. Enforce loading the key from the environment first,
with the sidebar as a fallback only. Also add a guard at the top of `app.py` that stops the app
immediately with a clear setup message if no key is present, instead of letting users click
buttons and see confusing runtime errors.
Additionally, sanitise user-supplied text before it is injected into LLM prompts to prevent
prompt injection from notes or chat input.

**Expected Outcomes:**
- API key is read from `os.environ` first; sidebar input is only a session-level override
- App calls `st.stop()` with a helpful setup message if no key is available
- A `sanitise_input(text)` helper in `utils.py` strips prompt-injection patterns before text
  enters any LLM prompt
- All prompt-building call sites in `app.py` pass notes/user text through `sanitise_input`

**Todo List:**
1. In `utils.py`, update `get_client()` to read key from `os.environ.get("GROQ_API_KEY")` first,
   then fall back to `st.session_state.get("api_key")` — same logic, better priority order
2. In `app.py`, after loading session state and the sidebar, add an API key availability check:
   if neither env var nor session state has a key, render a styled `st.error` with setup
   instructions and call `st.stop()`
3. Add `sanitise_input(text: str) -> str` to `utils.py` — strips leading/trailing whitespace,
   removes null bytes, and truncates to 12000 characters (safe token budget for GPT-class models)
4. In `app.py`, wrap every `notes`, `topic`, `fy_explanation`, `fy_topic`, and `doubt` variable
   with `sanitise_input(...)` before it is included in any prompt string

**Relevant Context:**
- `utils.py` `get_client()` lines 13–17: current key resolution logic
- `app.py` line 58: sidebar API key input stored directly into `st.session_state["api_key"]`
- `app.py` lines 147–157, 203–216, 407–412, 452–464, 551–563, 602–611: all prompt construction sites
- `utils.py` `ask()` lines 20–34: entry point for all LLM calls

---

### Sub-Task 3 — Reliability: Retry Logic and JSON Parse Safety

**Status:** `[ ] pending`

**Intent:**
The app currently crashes on any transient Groq API error (rate limit, 500, timeout) and
on any malformed JSON response. Both are common in production. Add automatic retry with
exponential backoff for API calls, and safe JSON parsing that shows a user-friendly error
instead of a raw exception traceback.

**Expected Outcomes:**
- `ask()` in `utils.py` retries up to 3 times with exponential backoff on `RateLimitError`
  and transient HTTP errors before raising to the caller
- A `safe_json_parse(raw, context)` helper in `utils.py` wraps `json.loads` and raises a
  clean `ValueError` with a user-readable message on failure
- All `json.loads(raw)` call sites in `app.py` use `safe_json_parse` instead
- Retry behaviour is logged using Python's `logging` module (not printed)

**Todo List:**
1. Add `import logging` and `import time` (already present) to `utils.py`; configure a module-level
   logger: `logger = logging.getLogger(__name__)`
2. Wrap the `client.chat.completions.create(...)` call in `ask()` with a retry loop:
   catch `groq.RateLimitError` and `groq.APIStatusError`, wait `2 ** attempt` seconds,
   retry up to 3 times, then re-raise on the final attempt
3. Add `safe_json_parse(raw: str, context: str = "") -> dict` to `utils.py` — tries
   `json.loads(raw)`, on `JSONDecodeError` logs the raw string and raises
   `ValueError(f"Could not parse AI response for {context}. Try again.")`
4. In `app.py`, replace all `json.loads(raw)` calls (quiz, flashcards, Feynman, concept map)
   with `safe_json_parse(raw, context="quiz")` etc.
5. Add `import logging` to `app.py` and configure the root logger at startup:
   `logging.basicConfig(level=logging.INFO)`

**Relevant Context:**
- `utils.py` lines 27–34: `ask()` function — single `create()` call with no error handling
- `app.py` line 218: `data = json.loads(raw)` — quiz parse
- `app.py` line 489: `data = json.loads(raw)` — flashcards parse
- `app.py` line 564: `data = json.loads(raw)` — Feynman parse
- `app.py` line 612: `data = json.loads(raw)` — concept map parse

---

### Sub-Task 4 — Multi-User Identity: Session-Based Username

**Status:** `[ ] pending`

**Intent:**
Currently, all quiz history, streaks, and weak topics are global — every person who opens the
app shares the same data. Add a lightweight username system: the user types a name once at the
top of the app (stored in session state), and all database reads/writes are scoped to that
username. No passwords, no auth — just identity for data isolation, appropriate for a hackathon
demo.

**Expected Outcomes:**
- A username input is shown at the top of the app (before the tabs) with a "Start session" button
- Until a username is entered, the tabs are not rendered (replaced by an instruction message)
- All `db.*` function signatures accept a `username: str` parameter
- All database queries filter by `username` so each user's data is fully isolated

**Todo List:**
1. Add `"username": None` to the session state initialisation block in `app.py`
2. After the sidebar, add a username entry section: `st.text_input("Your name", key="username_input")`
   and a "Start session" button that sets `st.session_state["username"]`
3. Wrap all tab rendering in `if st.session_state["username"]:` — if no username, show
   `st.info("Enter your name above to start your session.")` and call `st.stop()`
4. Add `username TEXT NOT NULL DEFAULT 'default'` column to both tables in `db.py`'s
   `CREATE TABLE IF NOT EXISTS` statements (use `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`
   migration pattern for existing databases)
5. Update all `db.py` functions to accept `username: str` and add `WHERE username = ?`
   (or `AND username = ?`) to all SELECT queries, and include `username` in all INSERT statements
6. Update all call sites in `app.py` to pass `st.session_state["username"]` to every `db.*` call

**Relevant Context:**
- `app.py` lines 31–50: session state initialisation block
- `app.py` line 16: `conn = db.get_connection()` — connection is global, username must be passed per-call
- `db.py` lines 35–110: all functions that read/write data — all need `username` param
- `app.py` lines 160, 382, 334, 414, 469, 493, 586, 614: all `db.log_*` and `db.get_*` call sites

---

### Sub-Task 5 — Migrate Database from SQLite to PostgreSQL

**Status:** `[ ] pending`

**Intent:**
Replace the SQLite backend with PostgreSQL using `psycopg2` and `SQLAlchemy` for proper
multi-user production-grade data storage. The app must still work locally (developer runs
a local Postgres or uses a free cloud DB like Supabase/Neon). Connection string is loaded
from `DATABASE_URL` environment variable.

**Expected Outcomes:**
- `db.py` uses `sqlalchemy` engine instead of `sqlite3.connect`
- All raw SQL queries are updated to PostgreSQL syntax (e.g., `SERIAL` instead of `AUTOINCREMENT`,
  `%s` placeholders instead of `?`)
- `get_connection()` reads `DATABASE_URL` from environment; raises a clear error if not set
- `schema.sql` file is created with the full table schema for manual DB setup
- `study_buddy.db` is no longer created or used
- The app README is updated with PostgreSQL setup instructions

**Todo List:**
1. Create `schema.sql` in the project root with `CREATE TABLE IF NOT EXISTS` statements for
   `quiz_attempts` and `activity`, both with `username` column, using PostgreSQL syntax
2. Rewrite `db.py` to use `sqlalchemy.create_engine` and `sqlalchemy.text`:
   - `get_connection()` reads `os.environ["DATABASE_URL"]`, creates engine, runs schema creation,
     returns the engine (cached via `@st.cache_resource`)
   - All functions accept `engine` instead of `conn` and use `engine.connect()` context managers
   - All `?` placeholders replaced with `:param` named parameters (SQLAlchemy style)
   - `INTEGER PRIMARY KEY AUTOINCREMENT` replaced with `SERIAL PRIMARY KEY`
3. Remove `import sqlite3` from `db.py`; add `from sqlalchemy import create_engine, text`
4. Update `app.py` variable name from `conn` to `engine` throughout (rename `conn = db.get_connection()`
   to `engine = db.get_connection()` and all call sites)
5. Add PostgreSQL connection instructions to `Readme.md`:
   - How to create a local Postgres DB
   - How to set `DATABASE_URL` in `.env`
   - Link to free cloud options (Supabase, Neon)

**Relevant Context:**
- `db.py` lines 1–14: current SQLite setup
- `db.py` lines 13–32: `get_connection()` using `sqlite3.connect` and raw DDL
- `db.py` line 9: `DB_PATH` — no longer needed after migration
- `app.py` line 16: `conn = db.get_connection()` — rename to `engine`
- All `db.*` call sites in `app.py` pass `conn` — must become `engine`
- `.env.example`: `DATABASE_URL` already planned in Sub-Task 1

---

### Sub-Task 6 — Fix Remaining Bugs and UX Issues

**Status:** `[ ] pending`

**Intent:**
Fix the small but visible bugs and UX rough edges that would be noticed immediately in a
hackathon demo: the missing `kahoot_results` session state key, the chat history growing
unbounded into the LLM context, and the CDN-dependent concept map that silently breaks
if unpkg.com is unavailable.

**Expected Outcomes:**
- `kahoot_results` is initialised in the session state block at the top of `app.py`
- Chat history sent to the LLM is capped at the last 10 messages to prevent context overflow
- The concept map no longer depends on an external CDN — replaced with `streamlit-agraph`
  which is a pip-installable Streamlit component
- `requirements.txt` includes `streamlit-agraph`

**Todo List:**
1. In `app.py` session state initialisation block (lines 31–50), add `"kahoot_results": []`
2. In the doubt chat section of `app.py` (line 458), slice chat history to last 10 messages:
   `history = "\n".join(f"{m['role']}: {m['text']}" for m in st.session_state["chat"][-10:])`
3. In `requirements.txt`, add `streamlit-agraph==0.0.45`
4. In `app.py` concept map tab, replace the raw `st.components.v1.html(...)` vis-network block
   with `streamlit-agraph` API calls:
   - Import `from streamlit_agraph import agraph, Node, Edge, Config` at top of `app.py`
   - Build `Node` and `Edge` lists from `graph["nodes"]` and `graph["edges"]`
   - Call `agraph(nodes=..., edges=..., config=Config(width=700, height=500, directed=True))`

**Relevant Context:**
- `app.py` lines 31–50: session state block — `kahoot_results` missing
- `app.py` line 279: `st.session_state.setdefault("kahoot_results", [])` — ad-hoc workaround
- `app.py` lines 458–459: chat history concatenation — no length cap
- `app.py` lines 619–650: entire vis-network CDN HTML block — to be replaced
- `app.py` line 1: imports block — `streamlit_agraph` import to be added

---

### Sub-Task 7 — Add Type Hints and Update README

**Status:** `[ ] pending`

**Intent:**
Add Python type hints to all functions in `utils.py` and `db.py` for IDE support,
self-documentation, and catching bugs early. Update `Readme.md` to reflect all the
new setup steps (PostgreSQL, username system, `.env` config) so a new developer or
hackathon judge can get the app running from scratch.

**Expected Outcomes:**
- Every function in `utils.py` and `db.py` has full parameter and return type annotations
- `Readme.md` has an updated Setup section covering: `.env` setup, PostgreSQL setup,
  running `schema.sql`, and the username login flow
- `Readme.md` has a Files section updated to mention `schema.sql` and `.env.example`

**Todo List:**
1. Add type hints to all functions in `utils.py`:
   - `get_client() -> Groq | None`
   - `ask(prompt: str, json_mode: bool = False) -> str`
   - `sanitise_input(text: str) -> str`
   - `safe_json_parse(raw: str, context: str = "") -> dict`
   - `extract_text_from_file(uploaded_file) -> str`
   - `extract_keywords(text: str, top_n: int = 10) -> list[str]`
2. Add type hints to all functions in `db.py`:
   - `get_connection()` return type
   - `log_activity(engine, username: str, action: str) -> None`
   - `log_quiz_attempt(engine, username: str, score: int, total: int, weak_topics: list[str]) -> None`
   - `get_recent_weak_topics(engine, username: str, attempts: int = 5, limit: int = 5) -> list[str]`
   - `get_last_score_percentage(engine, username: str) -> int | None`
   - `get_score_history(engine, username: str) -> list`
   - `get_quiz_stats(engine, username: str) -> tuple[int, int | None]`
   - `get_streak(engine, username: str) -> int`
   - `get_active_days(engine, username: str) -> list[str]`
3. Rewrite `Readme.md` Setup section with 6 clear steps:
   - Clone repo
   - `pip install -r requirements.txt`
   - Copy `.env.example` to `.env` and fill in `GROQ_API_KEY` and `DATABASE_URL`
   - Create the PostgreSQL database and run `psql ... < schema.sql`
   - `streamlit run app.py`
   - Enter a username at the app start screen
4. Update the Files section in `Readme.md` to list `schema.sql` and `.env.example`

**Relevant Context:**
- `utils.py` lines 13–74: all functions, currently no type hints
- `db.py` lines 35–110: all functions, currently no type hints
- `Readme.md` lines 19–41: Setup section — references `.env.example` that now exists,
  but has no mention of PostgreSQL or username system
