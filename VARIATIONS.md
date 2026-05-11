# Memory Agent — Variations

Each variation extends the base 3-layer memory system (in-context + episodic SQLite + semantic ChromaDB)
with domain-specific memory layers. All variations are in `variations/`.

---

## Base Changes (applied to all)

| File | Change |
|------|--------|
| `memory_manager.py` | Added `collection_name` param to `MemoryManager` so each variation uses an isolated ChromaDB collection |
| `mem0_agent.py` | Updated from mortgage-specific to general-purpose personal AI assistant |
| `chat_api.py` | Added JWT auth, general-purpose system prompt, `/search` endpoint, fixed in-context memory |

---

## 1. Kastle — `variations/kastle_agent.py`

**Domain:** Mortgage advisory

**What was implemented:**

### Per-borrower namespace
All memory keys are prefixed with `kastle:borrower:<id>` before being stored.
This means borrower B001's memories never appear in B002's context, even though they share the same SQLite and ChromaDB files.

```python
def make_borrower_id(raw: str) -> str:
    return f"kastle:borrower:{raw}"
```

### Payment Commitment Memory (new SQLite table)
Every time a borrower makes a payment commitment during conversation, Claude auto-detects it and writes a row to `payment_commitments`:

| Column | Description |
|--------|-------------|
| `borrower_id` | Raw borrower ID (e.g. B001) |
| `amount` | Committed amount in dollars |
| `due_date` | ISO date (YYYY-MM-DD) |
| `status` | `pending` / `fulfilled` / `broken` |
| `notes` | Brief description |

The agent injects the borrower's full commitment history into every prompt, so it always knows what's outstanding.

**How to run:**
```bash
cd memory-agent
python variations/kastle_agent.py
```
Tests with borrower ID `B001` across 4 turns including a payment commitment.

---

## 2. Cair Health — `variations/cair_agent.py`

**Domain:** Health insurance / patient advocacy

**What was implemented:**

Identical pattern to Kastle with domain vocabulary renamed:

| Kastle | Cair Health |
|--------|-------------|
| `borrower` | `patient` |
| `payment commitment` | `claim denial` |
| `mortgage advisor` | `patient advocate` |
| `PaymentCommitmentMemory` | `ClaimDenialMemory` |
| `kastle:borrower:<id>` | `cair:patient:<id>` |

### Claim Denial Memory (new SQLite table)
Tracks every claim denial a patient faces:

| Column | Description |
|--------|-------------|
| `patient_id` | Raw patient ID (e.g. P001) |
| `claim_id` | Insurance claim ID |
| `denial_reason` | Why the claim was denied |
| `payer` | Insurance company |
| `status` | `appealing` / `overturned` / `upheld` |

**How to run:**
```bash
python variations/cair_agent.py
```
Tests with patient ID `P001` — MRI claim denied by Blue Cross.

---

## 3. Dex — `variations/dex_agent.py`

**Domain:** Developer assistant

**What was implemented:**

### Context Compression
When a user accumulates more than 20 episodic memories, the system automatically:
1. Takes the oldest 10 memories
2. Sends them to Claude Haiku with a summarization prompt
3. Deletes the original 10 rows from SQLite
4. Inserts the compressed summary as a single row

This keeps the database lean forever without losing important information.

```
threshold: 20 memories
compress:  oldest 10 → 1 summary
```

Compression happens automatically at the start of each `chat()` call. The agent reports whether compression triggered.

### Workflow Pattern Detection
After each turn, the agent:
1. Fetches the last 20 queries from SQLite
2. Asks Claude to label each query with a 2-4 word topic
3. Counts recurring bigrams (A → B topic transitions)
4. Returns patterns that appear 2+ times

Example output:
```
"setup question → error debugging" (×3)
```

The agent injects detected workflows into its prompt so it can anticipate the next step.

**How to run:**
```bash
python variations/dex_agent.py
```
Demo shows setup→error pattern across Python, Node.js, and Docker turns.

---

## 4. Bud — `variations/bud_agent.py`

**Domain:** Personal productivity assistant

**What was implemented:**

### Task Memory (new SQLite table)
Every time the user describes completing a task with a specific approach, it's saved:

| Column | Description |
|--------|-------------|
| `task` | What was done |
| `approach` | How it was done |
| `outcome` | `completed` / `failed` / `partial` |

Next time a similar task comes up, the agent recalls: *"Last time you did X this way and it worked."*

### Preference Memory (new SQLite table, upsert by category)
Tracks user preferences — both stated explicitly and inferred from behavior:

| Category | Example value |
|----------|--------------|
| `output_format` | `bullet points` |
| `tool_preference` | `VS Code` |
| `communication_style` | `concise` |
| `language` | `Python` |
| `detail_level` | `high-level` |

When the same category is updated, the row is overwritten (always latest preference wins).
Source is `explicit` if the user stated it, `inferred` if Claude detected it.

**How to run:**
```bash
python variations/bud_agent.py
```
Demo shows preference learning and task approach recall.

---

## 5. Eventual / AfterQuery — `variations/eventual_agent.py`

**Domain:** Data curation / data team assistant

**What was implemented:**

### Dataset Memory (new SQLite table, upsert by name)
Tracks every dataset the user mentions:

| Column | Description |
|--------|-------------|
| `name` | Dataset name (e.g. `sales_data`) |
| `source` | Where it lives (Snowflake, S3, etc.) |
| `row_count` | Approximate size |
| `schema_hint` | Key columns |
| `last_seen` | Most recent mention |

When the same dataset is mentioned again, its record is updated in place.

### Curation Decision Memory (new SQLite table, upsert by dataset+field)
Stores every curation decision made, keyed by `(dataset, field)`:

| Column | Description |
|--------|-------------|
| `dataset` | Dataset the decision applies to |
| `field` | Column or field name |
| `decision` | What to do: drop nulls, flag negatives, normalize, etc. |
| `rationale` | Why the decision was made |

Because decisions upsert by `(dataset, field)`, the agent's advice is always consistent — it won't tell you to drop nulls in `age` in one session and keep them in another.

The agent flags contradictions when a new recommendation conflicts with a past decision.

**How to run:**
```bash
python variations/eventual_agent.py
```
Demo walks through `sales_data` curation: flagging negative revenue, dropping null ages.

---

## Running any variation

```bash
# From the memory-agent directory
cd "E:\personal resume  projects\agentic ai\memory-agent"

python variations/kastle_agent.py
python variations/cair_agent.py
python variations/dex_agent.py
python variations/bud_agent.py
python variations/eventual_agent.py
```

Each variation uses its own isolated database file and ChromaDB collection — they don't interfere with each other or the main app.

| Variation | DB file | ChromaDB collection |
|-----------|---------|---------------------|
| Kastle | `kastle_memory.db` | `kastle` |
| Cair | `cair_memory.db` | `cair` |
| Dex | `dex_memory.db` | `dex` |
| Bud | `bud_memory.db` | `bud` |
| Eventual | `eventual_memory.db` | `eventual` |
| Main app | `memory.db` | `memories` |
