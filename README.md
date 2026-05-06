# Memory Agent

A mortgage advisor chatbot with **3-layer persistent memory** — remembers borrowers across sessions using in-context, episodic, and semantic memory.

Built with FastAPI + Next.js + Claude Haiku + ChromaDB + SQLite.

---

## Demo

Ask the agent anything about your mortgage. Come back the next day — it still knows your budget, rate preference, and everything you discussed.

```
John: "Hi, I want to refinance my $450k mortgage"
John: "My monthly budget is around $3,200"
John: "I prefer a fixed rate"

[New session, next day]

John: "Hey, what were my options again?"
Agent: "Hey! You have a $450k mortgage, $3,200/month budget,
        and prefer fixed rates. Here are your two options..."
```

---

## Memory Architecture

```
User Message
     │
     ▼
┌─────────────────────────────────────────────┐
│              MemoryManager.retrieve()        │
│                                             │
│  ┌──────────────┐  ┌──────────────────────┐ │
│  │ Layer 1      │  │ Layer 2              │ │
│  │ In-Context   │  │ Episodic Memory      │ │
│  │              │  │                      │ │
│  │ Python list  │  │ SQLite               │ │
│  │ Last 10 msgs │  │ Full Q&A history     │ │
│  │ RAM only     │  │ Persists forever     │ │
│  │ Dies on      │  │ Retrieved by         │ │
│  │ refresh      │  │ user_id + recency    │ │
│  └──────────────┘  └──────────────────────┘ │
│                                             │
│  ┌──────────────────────────────────────┐   │
│  │ Layer 3                              │   │
│  │ Semantic Memory                      │   │
│  │                                      │   │
│  │ ChromaDB (vector DB)                 │   │
│  │ Key facts → embeddings               │   │
│  │ (all-MiniLM-L6-v2, local, no API)   │   │
│  │ Cosine similarity search             │   │
│  │ Finds related facts even if          │   │
│  │ exact words differ                   │   │
│  └──────────────────────────────────────┘   │
└─────────────────────────────────────────────┘
     │
     ▼
Build Prompt (system + memory context + message)
     │
     ▼
Claude Haiku  ──► Response
     │
     ▼
extract_facts() — Claude Haiku extracts key facts
     │
     ▼
MemoryManager.add()
  ├─ Layer 1: append to Python list
  ├─ Layer 2: INSERT INTO episodes (SQLite)
  └─ Layer 3: embed each fact → upsert to ChromaDB
```

### Why 3 layers?

| Layer | Storage | Scope | Why |
|-------|---------|-------|-----|
| In-Context | Python list (RAM) | Current session only | Zero latency, no I/O — feeds directly into the LLM call |
| Episodic | SQLite | Permanent | Full conversation history — survives server restarts |
| Semantic | ChromaDB | Permanent | Finds related facts by meaning, not exact match — handles paraphrasing |

---

## Stack

- **Backend** — FastAPI + Python, streaming SSE responses
- **LLM** — Claude Haiku (chat + fact extraction)
- **In-Context** — Python list, max 10 messages
- **Episodic** — SQLite (`memory.db`)
- **Semantic** — ChromaDB with `all-MiniLM-L6-v2` embeddings (runs locally, no API key)
- **Frontend** — Next.js 15, Tailwind CSS

---

## Setup

**Backend**

```bash
cd memory-agent
pip install -r requirements.txt
cp .env.example .env   # add ANTHROPIC_API_KEY
uvicorn chat_api:app --reload --port 8000
```

**Frontend**

```bash
cd memory-agent/frontend
npm install
npm run dev
```

Open `http://localhost:3000`

---

## Project Structure

```
memory-agent/
├── memory_manager.py   # 3-layer memory system (InContext, Episodic, Semantic)
├── chat_api.py         # FastAPI — /chat streaming endpoint, /memories CRUD
├── frontend/           # Next.js UI with live memory visualization
├── requirements.txt
└── .env.example
```

---

## Key Files

- `memory_manager.py` — the entire memory system: `InContextMemory`, `EpisodicMemory`, `SemanticMemory`, `MemoryManager`
- `chat_api.py` — streaming chat API; shows each memory retrieval step live to the frontend
