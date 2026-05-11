# Memory Agent — Changelog

All changes from the original mortgage-only chatbot to the current multi-variant memory system.

---

## Auth removal (latest)

| What | Detail |
|------|--------|
| Removed JWT login/register | `/auth/login` and `/auth/register` endpoints deleted from `chat_api.py` |
| Removed token validation | No more `Depends(get_current_user)` on any endpoint |
| `ChatRequest` now takes `user_id` | Client sends the username directly in the request body |
| Frontend: `LoginPage` → `UsernamePage` | Single name field stored in `localStorage`, no password |
| Frontend: `apiFetch` simplified | No `Authorization` header, no 401 auto-logout |
| `/memories` and `/search` use query param | `GET /memories?user_id=anush`, `GET /search?user_id=anush&q=...` |

---

## General-purpose rewrite

| File | Change |
|------|--------|
| `mem0_agent.py` | System prompt changed from mortgage advisor to personal AI assistant |
| `chat_api.py` | `SYSTEM_PROMPT` updated to general-purpose; demo uses SJSU student context |
| `memory_manager.py` | Added `collection_name` param so each variant uses its own ChromaDB collection |

---

## Memory architecture fixes

| What | Detail |
|------|--------|
| In-context memory made persistent | `_sessions: dict[str, InContextMemory]` — sessions live for the server process lifetime instead of being re-created per request |
| Variant agent caching | `_variant_agents: dict[str, object]` — agent instances reused across requests so memory accumulates correctly |
| ChromaDB isolation | Each variant uses its own collection name (`kastle`, `cair`, `dex`, `bud`, `eventual`, `memories` for main) |
| SQLite isolation | Each variant writes to its own `.db` file |

---

## New endpoints

| Endpoint | Purpose |
|----------|---------|
| `GET /memories?user_id=` | List all episodic memories for a user |
| `DELETE /memories/{id}` | Delete a specific memory row |
| `PUT /memories/{id}` | Edit key_facts on a memory row |
| `GET /search?user_id=&q=` | Keyword (SQLite LIKE) + semantic (ChromaDB) combined search |
| `POST /variant/chat` | Route message to a domain-specific variant agent |
| `GET /variant/state` | Fetch current domain-specific state (commitments, denials, tasks, etc.) |

---

## `memory_manager.py` additions

| Addition | Detail |
|----------|--------|
| `EpisodicMemory.search(user_id, query, limit)` | SQLite LIKE search across query + key_facts |
| `MemoryManager.search(query)` | Returns `{keyword: [...], semantic: [...]}` combined results |
| `collection_name` param on `MemoryManager` | Prevents cross-variant ChromaDB pollution |
| `EpisodicMemory.all_episodes()` | Returns all rows (used by `/memories` inspector) |
| `EpisodicMemory.delete_by_id(id)` | Hard delete by primary key |
| `EpisodicMemory.update_facts(id, facts)` | Overwrite key_facts list |

---

## 5 domain-specific variations (`variations/`)

### Kastle — `variations/kastle_agent.py`
- Per-borrower namespace: `kastle:borrower:<id>`
- `PaymentCommitmentMemory` SQLite table: `amount`, `due_date`, `status` (pending/fulfilled/broken), `notes`
- Claude auto-detects payment commitments from conversation and writes them to the table
- Commitment history injected into every prompt

### Cair Health — `variations/cair_agent.py`
- Per-patient namespace: `cair:patient:<id>`
- `ClaimDenialMemory` SQLite table: `claim_id`, `denial_reason`, `payer`, `status` (appealing/overturned/upheld)
- Same pattern as Kastle, vocabulary swapped to insurance/advocacy domain

### Dex — `variations/dex_agent.py`
- **Context compression**: when episodic count > 20, oldest 10 rows → Claude Haiku summary → 1 compressed row
- **Workflow pattern detection**: after each turn, last 20 queries are topic-labeled by Claude, bigram transitions counted, patterns with frequency ≥ 2 surfaced
- Patterns injected into prompt so agent can anticipate next steps

### Bud — `variations/bud_agent.py`
- `TaskMemory` SQLite table: `task`, `approach`, `outcome` (completed/failed/partial)
- `PreferenceMemory` SQLite table: UNIQUE per `(user_id, category)`, tracks `explicit` vs `inferred` source
- Recalled past task approaches help agent give consistent advice

### Eventual — `variations/eventual_agent.py`
- `DatasetMemory` SQLite table: upsert by `(user_id, name)` — tracks source, row_count, schema_hint, last_seen
- `CurationDecisionMemory` SQLite table: upsert by `(user_id, dataset, field)` — prevents contradictory advice across sessions
- Agent auto-detects dataset mentions and curation decisions (drop/flag/transform) from conversation

---

## Frontend (`frontend/app/page.tsx`)

| Addition | Detail |
|----------|--------|
| Variant pill selector | 6 pills in header: General, Kastle, Cair Health, Dex, Bud, Eventual |
| `VariantChat` component | Left: chat with entity ID input. Right: 58% live event feed / 42% domain state panel |
| `VariantStatePanel` | Renders domain-specific tables: commitments, denials, workflow patterns, tasks+preferences, datasets+decisions |
| `MemoryInspector` tab | Lists all episodic memories with edit/delete. Dual search: keyword (green) + semantic (purple) |
| Live Memory Feed | SSE events shown in real-time: in-context, episodic, semantic, prompt preview, extracted facts, save confirmation |
| Memory legend | Color-coded dots in feed header |
| Auth removed | No login page, no JWT — username stored in `localStorage`, passed as `user_id` in requests |

---

## Database files

| File | Used by |
|------|---------|
| `memory.db` | Main general chat |
| `kastle_memory.db` | Kastle variant |
| `cair_memory.db` | Cair Health variant |
| `dex_memory.db` | Dex variant |
| `bud_memory.db` | Bud variant |
| `eventual_memory.db` | Eventual variant |

---

## How to run

```bash
# Backend
cd "E:\personal resume  projects\agentic ai\memory-agent"
uvicorn chat_api:app --reload --port 8000

# Frontend (separate terminal)
cd frontend
npm run dev
# Open http://localhost:3000
```
