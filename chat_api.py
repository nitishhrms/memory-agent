import os
import json
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from memory_manager import MemoryManager, EpisodicMemory
import anthropic

load_dotenv()

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

claude = anthropic.Anthropic()

SYSTEM_PROMPT = """You are a helpful mortgage advisor at Kastle.
You have access to the borrower's memory from past sessions.
Always reference what you remember about them. Be concise."""


def event(type: str, **data) -> str:
    return f"data: {json.dumps({'type': type, **data})}\n\n"


def extract_facts(query: str, response: str) -> list[str]:
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=300,
        system=(
            "Extract key facts about the borrower from this conversation. "
            "Return ONLY a JSON array of short fact strings. "
            'Example: ["borrower has $450k mortgage", "prefers fixed rate"]'
        ),
        messages=[{
            "role": "user",
            "content": f"User said: {query}\nAgent replied: {response}"
        }],
    )
    try:
        text = result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        return json.loads(text)
    except Exception:
        return []


class ChatRequest(BaseModel):
    user_id: str
    message: str


def stream_chat(user_id: str, message: str):
    mm = MemoryManager(user_id=user_id)

    # ── STEP 1: Retrieve from all 3 layers ───────────────────
    yield event("step", label="Retrieving memories...")

    memories = mm.retrieve(message)

    # In-context
    ctx_msgs = memories["in_context"]
    yield event(
        "memory",
        layer="in_context",
        label="In-Context Memory",
        description=f"Last {len(ctx_msgs)} messages from this session (RAM — lost on refresh)",
        data=[f"[{m['role']}] {m['content'][:80]}" for m in ctx_msgs],
        count=len(ctx_msgs),
    )

    # Episodic
    episodes = memories["episodic"]
    yield event(
        "memory",
        layer="episodic",
        label="Episodic Memory (SQLite)",
        description=f"Found {len(episodes)} past sessions from database",
        data=[
            {
                "date": e["timestamp"][:10],
                "query": e["query"],
                "facts": e["key_facts"],
            }
            for e in episodes
        ],
        count=len(episodes),
    )

    # Semantic
    semantic = memories["semantic"]
    yield event(
        "memory",
        layer="semantic",
        label="Semantic Memory (ChromaDB)",
        description=f"Vector similarity search for: \"{message[:50]}\"",
        data=[
            {
                "similarity": round(s["similarity"], 3),
                "fact": s["text"],
            }
            for s in semantic
        ],
        count=len(semantic),
    )

    # ── STEP 2: Build prompt with memory context ──────────────
    yield event("step", label="Building prompt with memory context...")

    memory_parts = []
    if episodes:
        lines = [f"  [{e['timestamp'][:10]}] {e['query']}" for e in episodes[:3]]
        memory_parts.append("Past sessions:\n" + "\n".join(lines))
    if semantic:
        facts = [s["text"] for s in semantic]
        memory_parts.append("Known facts:\n" + "\n".join(f"  - {f}" for f in facts))

    system = SYSTEM_PROMPT
    if memory_parts:
        system += "\n\nBorrower memory:\n" + "\n\n".join(memory_parts)

    messages = ctx_msgs + [{"role": "user", "content": message}]

    yield event(
        "prompt",
        label="Prompt Sent to Claude",
        system_preview=system[:300] + ("..." if len(system) > 300 else ""),
        message_count=len(messages),
    )

    # ── STEP 3: Call Claude ───────────────────────────────────
    yield event("step", label="Claude is thinking...")

    response = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=400,
        system=system,
        messages=messages,
    )
    reply = response.content[0].text

    yield event("response", content=reply)

    # ── STEP 4: Extract facts and save to all 3 layers ────────
    yield event("step", label="Extracting key facts from conversation...")

    facts = extract_facts(message, reply)

    yield event(
        "extracted",
        label="Facts Auto-Extracted by Claude",
        facts=facts,
    )

    mm.add(query=message, response=reply, key_facts=facts)

    yield event(
        "saved",
        label="Saved to Memory",
        layers={
            "in_context": f"Added 2 messages (now {len(ctx_msgs) + 2} total)",
            "episodic": f"New SQLite row: query + {len(facts)} facts",
            "semantic": f"{len(facts)} facts embedded into ChromaDB",
        },
    )

    yield event("done")


@app.post("/chat")
def chat(req: ChatRequest):
    return StreamingResponse(
        stream_chat(req.user_id, req.message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class UpdateMemoryRequest(BaseModel):
    key_facts: list[str]


@app.get("/memories")
def get_memories(user_id: str = None):
    ep = EpisodicMemory()
    rows = ep.all_episodes()
    if user_id:
        rows = [r for r in rows if r["user_id"] == user_id]
    return rows


@app.delete("/memories/{memory_id}")
def delete_memory(memory_id: str):
    ep = EpisodicMemory()
    ep.delete_by_id(memory_id)
    return {"deleted": memory_id}


@app.put("/memories/{memory_id}")
def update_memory(memory_id: str, req: UpdateMemoryRequest):
    ep = EpisodicMemory()
    ep.update_facts(memory_id, req.key_facts)
    return {"updated": memory_id, "key_facts": req.key_facts}


@app.get("/users")
def get_users():
    ep = EpisodicMemory()
    rows = ep.all_episodes()
    return list({r["user_id"] for r in rows})


@app.get("/health")
def health():
    return {"status": "ok"}
