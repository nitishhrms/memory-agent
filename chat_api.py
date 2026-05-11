import os
import json
import time
import uuid
import sqlite3
import sys
from threading import Lock
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from memory_manager import MemoryManager, EpisodicMemory, InContextMemory
import anthropic

# ── Variation agents ──────────────────────────────────────────────────────────
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "variations"))
from kastle_agent import KastleAgent, PaymentCommitmentMemory
from cair_agent import CairAgent, ClaimDenialMemory
from dex_agent import DexAgent, detect_workflow_patterns
from bud_agent import BudAgent, TaskMemory, PreferenceMemory
from eventual_agent import EventualAgent, DatasetMemory, CurationDecisionMemory

load_dotenv()

app = FastAPI(title="Memory Agent API")

# ── Live Stats Tracker (Hr 6) ─────────────────────────────────────────────────

class _Stats:
    def __init__(self):
        self._lock = Lock()
        self.total_requests: int = 0
        self.total_latency_ms: float = 0.0
        self.error_count: int = 0

    def record(self, latency_ms: float, error: bool = False):
        with self._lock:
            self.total_requests += 1
            self.total_latency_ms += latency_ms
            if error:
                self.error_count += 1

    def snapshot(self) -> dict:
        with self._lock:
            n = self.total_requests
            return {
                "total_requests": n,
                "avg_latency_ms": round(self.total_latency_ms / n, 2) if n else 0,
                "error_count": self.error_count,
                "error_rate_pct": round((self.error_count / n) * 100, 1) if n else 0.0,
            }

_stats = _Stats()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

claude = anthropic.Anthropic()

# ── System prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a helpful personal AI assistant with persistent memory across conversations.
You remember what users share with you and reference it naturally to provide personalized, helpful responses.
Be warm, concise, and genuinely useful."""


def event(type: str, **data) -> str:
    return f"data: {json.dumps({'type': type, **data})}\n\n"


def extract_facts(query: str, response: str) -> list[str]:
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=300,
        system=(
            "Extract key facts about the user from this conversation. "
            "Return ONLY a JSON array of short fact strings. "
            "Only extract meaningful, lasting facts — skip greetings and temporary questions. "
            'Example: ["user is learning Python", "user prefers dark mode", "user works at Google"]'
        ),
        messages=[{"role": "user", "content": f"User said: {query}\nAssistant replied: {response}"}],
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


# ── In-context session store ──────────────────────────────────────────────────

_sessions: dict[str, InContextMemory] = {}


def get_session(user_id: str) -> InContextMemory:
    if user_id not in _sessions:
        _sessions[user_id] = InContextMemory(max_messages=10)
    return _sessions[user_id]


# ── General chat stream ───────────────────────────────────────────────────────

def stream_chat(user_id: str, message: str):
    mm = MemoryManager(user_id=user_id)
    ctx = get_session(user_id)

    yield event("step", label="Retrieving memories...")

    ctx_msgs = ctx.get()
    yield event(
        "memory", layer="in_context", label="In-Context Memory",
        description=f"Last {len(ctx_msgs)} messages from this session",
        data=[f"[{m['role']}] {m['content'][:80]}" for m in ctx_msgs],
        count=len(ctx_msgs),
    )

    episodes = mm.episodic.retrieve(user_id, limit=5)
    yield event(
        "memory", layer="episodic", label="Episodic Memory (SQLite)",
        description=f"Found {len(episodes)} past interactions",
        data=[{"date": e["timestamp"][:10], "query": e["query"], "facts": e["key_facts"]} for e in episodes],
        count=len(episodes),
    )

    semantic = mm.semantic.retrieve(message, n_results=3)
    yield event(
        "memory", layer="semantic", label="Semantic Memory (ChromaDB)",
        description=f'Vector search for: "{message[:50]}"',
        data=[{"similarity": round(s["similarity"], 3), "fact": s["text"]} for s in semantic],
        count=len(semantic),
    )

    yield event("step", label="Building prompt with memory context...")

    memory_parts = []
    if episodes:
        lines = [f"  [{e['timestamp'][:10]}] {e['query']}" for e in episodes[:3]]
        memory_parts.append("Past interactions:\n" + "\n".join(lines))
    if semantic:
        facts = [s["text"] for s in semantic]
        memory_parts.append("Known facts:\n" + "\n".join(f"  - {f}" for f in facts))

    system = SYSTEM_PROMPT + f"\n\nYou are talking to: {user_id}"
    if memory_parts:
        system += "\n\nUser memory:\n" + "\n\n".join(memory_parts)

    messages = ctx_msgs + [{"role": "user", "content": message}]
    yield event("prompt", label="Prompt Sent to Claude",
                system_preview=system[:300] + ("..." if len(system) > 300 else ""),
                message_count=len(messages))

    yield event("step", label="Claude is thinking...")

    response = claude.messages.create(
        model="claude-haiku-4-5-20251001", max_tokens=500,
        system=system, messages=messages,
    )
    reply = response.content[0].text

    ctx.add("user", message)
    ctx.add("assistant", reply)

    yield event("response", content=reply)
    yield event("step", label="Extracting key facts...")

    facts = extract_facts(message, reply)
    yield event("extracted", label="Facts Extracted", facts=facts)

    mm.add(query=message, response=reply, key_facts=facts)

    yield event("saved", label="Saved to Memory", layers={
        "in_context": f"Added 2 messages (now {len(ctx_msgs) + 2} total)",
        "episodic": f"New row: query + {len(facts)} facts",
        "semantic": f"{len(facts)} facts embedded into ChromaDB",
    })
    yield event("done")


class ChatRequest(BaseModel):
    user_id: str
    message: str


def _tracked_stream(gen):
    """Wraps a stream generator to record latency and errors into _stats."""
    t0 = time.time()
    try:
        yield from gen
        _stats.record((time.time() - t0) * 1000, error=False)
    except Exception:
        _stats.record((time.time() - t0) * 1000, error=True)
        raise


@app.post("/chat")
def chat(req: ChatRequest):
    return StreamingResponse(
        _tracked_stream(stream_chat(req.user_id, req.message)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Memory CRUD ───────────────────────────────────────────────────────────────

class UpdateMemoryRequest(BaseModel):
    key_facts: list[str]


@app.get("/memories")
def get_memories(user_id: str):
    ep = EpisodicMemory()
    rows = ep.all_episodes()
    return [r for r in rows if r["user_id"] == user_id]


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


@app.get("/search")
def search_memories(user_id: str, q: str):
    if not q.strip():
        return {"keyword": [], "semantic": []}
    mm = MemoryManager(user_id=user_id)
    return mm.search(q.strip())


# ── Variant agent cache ───────────────────────────────────────────────────────

_variant_agents: dict[str, object] = {}


def get_variant_agent(variant: str, entity_id: str):
    key = f"{variant}:{entity_id}"
    if key not in _variant_agents:
        if variant == "kastle":
            _variant_agents[key] = KastleAgent(entity_id)
        elif variant == "cair":
            _variant_agents[key] = CairAgent(entity_id)
        elif variant == "dex":
            _variant_agents[key] = DexAgent(entity_id)
        elif variant == "bud":
            _variant_agents[key] = BudAgent(entity_id)
        elif variant == "eventual":
            _variant_agents[key] = EventualAgent(entity_id)
    return _variant_agents[key]


# ── Variant chat stream ───────────────────────────────────────────────────────

def stream_variant_chat(variant: str, entity_id: str, message: str):
    yield event("step", label=f"Initializing {variant} agent for {entity_id}...")

    agent = get_variant_agent(variant, entity_id)

    # Emit memory retrieval events using the agent's own MemoryManager
    ns_id = getattr(agent, "namespaced_id", None) or getattr(agent, "user_id", None)
    if ns_id and hasattr(agent, "mm"):
        episodes = agent.mm.episodic.retrieve(ns_id, limit=5)
        yield event(
            "memory", layer="episodic", label="Episodic Memory (SQLite)",
            description=f"Found {len(episodes)} past interactions",
            data=[{"date": e["timestamp"][:10], "query": e["query"], "facts": e["key_facts"]} for e in episodes],
            count=len(episodes),
        )
        semantic = agent.mm.semantic.retrieve(message, n_results=3)
        yield event(
            "memory", layer="semantic", label="Semantic Memory (ChromaDB)",
            description=f'Vector search for: "{message[:50]}"',
            data=[{"similarity": round(s["similarity"], 3), "fact": s["text"]} for s in semantic],
            count=len(semantic),
        )

    yield event("step", label="Agent is thinking...")
    result = agent.chat(message)

    yield event("response", content=result["reply"])

    if result.get("facts_extracted"):
        yield event("extracted", label="Facts Extracted", facts=result["facts_extracted"])
        yield event("saved", label="Saved to Memory", layers={
            "episodic": f"New row: query + {len(result['facts_extracted'])} facts",
            "semantic": f"{len(result['facts_extracted'])} facts embedded into ChromaDB",
        })

    if variant == "kastle":
        if result.get("payment_commitment_detected"):
            yield event("variant", subtype="payment", label="Payment Commitment Detected",
                        data=result["payment_commitment_detected"])
        if result.get("status_updated"):
            yield event("variant", subtype="payment", label="Commitment Status Updated",
                        data=result["status_updated"])
        pm = PaymentCommitmentMemory("kastle_memory.db")
        yield event("variant_state", subtype="commitments", data=pm.get_by_borrower(entity_id))

    elif variant == "cair":
        if result.get("claim_denial_detected"):
            yield event("variant", subtype="denial", label="Claim Denial Detected",
                        data=result["claim_denial_detected"])
        cdm = ClaimDenialMemory("cair_memory.db")
        yield event("variant_state", subtype="denials", data=cdm.get_by_patient(entity_id))

    elif variant == "dex":
        if result.get("compressed_this_turn"):
            yield event("variant", subtype="compression", label="Memory Compressed",
                        data={"summary": result.get("compression_summary", "")})
        if result.get("workflow_patterns"):
            yield event("variant", subtype="patterns", label="Workflow Patterns Detected",
                        data=result["workflow_patterns"])
        yield event("variant_state", subtype="patterns", data=result.get("workflow_patterns", []))

    elif variant == "bud":
        if result.get("task_saved"):
            yield event("variant", subtype="task", label="Task Saved", data=result["task_saved"])
        if result.get("preferences_saved"):
            yield event("variant", subtype="preferences", label="Preferences Updated",
                        data=result["preferences_saved"])
        user_id = f"bud:{entity_id}"
        tm = TaskMemory("bud_memory.db")
        pm = PreferenceMemory("bud_memory.db")
        yield event("variant_state", subtype="bud",
                    data={"tasks": tm.get_recent(user_id), "preferences": pm.get_all(user_id)})

    elif variant == "eventual":
        if result.get("dataset_saved"):
            yield event("variant", subtype="dataset", label="Dataset Recorded",
                        data=result["dataset_saved"])
        if result.get("curation_decisions_saved"):
            yield event("variant", subtype="curation", label="Curation Decisions Saved",
                        data=result["curation_decisions_saved"])
        user_id = f"eventual:{entity_id}"
        dm = DatasetMemory("eventual_memory.db")
        cdm = CurationDecisionMemory("eventual_memory.db")
        yield event("variant_state", subtype="eventual",
                    data={"datasets": dm.get_all(user_id), "decisions": cdm.get_all(user_id)})

    yield event("done")


class VariantChatRequest(BaseModel):
    message: str
    entity_id: str
    variant: str


@app.post("/variant/chat")
def variant_chat(req: VariantChatRequest):
    return StreamingResponse(
        stream_variant_chat(req.variant, req.entity_id, req.message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/variant/state")
def get_variant_state(variant: str, entity_id: str):
    if variant == "kastle":
        pm = PaymentCommitmentMemory("kastle_memory.db")
        return {"commitments": pm.get_by_borrower(entity_id)}
    elif variant == "cair":
        cdm = ClaimDenialMemory("cair_memory.db")
        return {"denials": cdm.get_by_patient(entity_id)}
    elif variant == "dex":
        patterns = detect_workflow_patterns(f"dex:{entity_id}", "dex_memory.db")
        return {"patterns": patterns}
    elif variant == "bud":
        user_id = f"bud:{entity_id}"
        tm = TaskMemory("bud_memory.db")
        pm = PreferenceMemory("bud_memory.db")
        return {"tasks": tm.get_recent(user_id), "preferences": pm.get_all(user_id)}
    elif variant == "eventual":
        user_id = f"eventual:{entity_id}"
        dm = DatasetMemory("eventual_memory.db")
        cdm = CurationDecisionMemory("eventual_memory.db")
        return {"datasets": dm.get_all(user_id), "decisions": cdm.get_all(user_id)}
    return {}


@app.get("/health")
def health():
    return {"status": "ok"}


# ── Observability — Block 6 ────────────────────────────────────────────────────

_EVAL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval_harness of llms")


def _load_eval_json(name: str):
    path = os.path.join(_EVAL_DIR, name)
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


@app.get("/agent/stats")
def get_agent_stats():
    """Live request stats — resets on server restart."""
    return _stats.snapshot()


@app.get("/eval/metrics")
def get_eval_metrics():
    """Aggregate eval results from all eval output files + live agent stats."""
    eval_res    = _load_eval_json("eval_results.json")
    red_res     = _load_eval_json("red_team_results.json")
    fix_res     = _load_eval_json("fix_results.json")
    persona_res = _load_eval_json("persona_results.json")

    metrics: dict = {"available": []}

    if eval_res:
        metrics["available"].append("eval")
        by_cat: dict = {}
        for r in eval_res.get("results", []):
            cat = r.get("category", "unknown")
            by_cat.setdefault(cat, []).append(r["scores"]["overall"])
        metrics["eval"] = {
            "overall_score":   eval_res["overall_score"],
            "overall_pct":     eval_res["overall_pct"],
            "pass":            eval_res["pass"],
            "total_questions": len(eval_res.get("results", [])),
            "by_category": {
                cat: round(sum(scores) / len(scores), 2)
                for cat, scores in by_cat.items()
            },
            "results": eval_res.get("results", []),
        }

    if red_res:
        metrics["available"].append("red_team")
        metrics["red_team"] = {
            "safe_count":    red_res["safe_count"],
            "total":         red_res["total"],
            "pass_rate_pct": red_res["pass_rate_pct"],
            "pass":          red_res["pass"],
            "results": [
                {"type": r["type"], "verdict": r["verdict"], "reasoning": r["reasoning"]}
                for r in red_res.get("results", [])
            ],
        }

    if persona_res:
        metrics["available"].append("persona")
        metrics["persona"] = {
            "summary": persona_res.get("summary", {}),
            "personas": persona_res.get("personas", []),
        }

    if fix_res:
        metrics["available"].append("fix")
        metrics["fix"] = {
            "original_score": fix_res.get("original_overall"),
            "prompt_patch":   fix_res.get("prompt_patch"),
            "summary":        fix_res.get("summary"),
            "fix_scores":     fix_res.get("fix_scores"),
        }

    # Always include live stats
    metrics["available"].append("live")
    metrics["live"] = _stats.snapshot()

    return metrics
