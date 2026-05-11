"""
Dex Variation — Memory agent with context compression + workflow pattern detection.

New additions over base memory agent:
  - compress_old_memories(): when a user has > 20 episodic memories, takes the
    oldest 10, summarizes them into ONE compressed memory via Claude, deletes
    the originals, and inserts the summary. Keeps the DB lean forever.
  - detect_workflow_patterns(): inspects the last 20 queries and finds recurring
    topic sequences (e.g. user always asks about X then Y). Reports detected
    patterns so the agent can anticipate next steps.

Run: python variations/dex_agent.py
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json, uuid
from dotenv import load_dotenv
from memory_manager import MemoryManager, EpisodicMemory
import anthropic

load_dotenv()
claude = anthropic.Anthropic()


# ── Context Compression ───────────────────────────────────────────────────────

COMPRESSION_THRESHOLD = 20   # compress when user has more than this many memories
COMPRESS_OLDEST_N     = 10   # summarize this many oldest memories into one


def compress_old_memories(user_id: str, db_path: str = "dex_memory.db") -> str | None:
    """
    If the user has > COMPRESSION_THRESHOLD episodes, summarize the oldest
    COMPRESS_OLDEST_N into a single compressed memory and delete the originals.

    Returns the compressed summary string, or None if no compression was needed.
    """
    ep = EpisodicMemory(db_path=db_path)
    all_rows = ep.conn.execute(
        "SELECT id, timestamp, query, response, key_facts FROM episodes "
        "WHERE user_id = ? ORDER BY timestamp ASC",
        (user_id,),
    ).fetchall()

    if len(all_rows) <= COMPRESSION_THRESHOLD:
        return None

    oldest = all_rows[:COMPRESS_OLDEST_N]

    # Build a text block of the oldest memories for Claude to summarize
    block = "\n\n".join(
        f"[{r[1][:10]}] User: {r[2]}\nAssistant: {r[3]}\nKey facts: {r[4]}"
        for r in oldest
    )

    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=400,
        system=(
            "Summarize these past conversation memories into one concise paragraph. "
            "Preserve all key facts about the user. "
            "Write in third-person: 'The user...'"
        ),
        messages=[{"role": "user", "content": block}],
    )
    summary = result.content[0].text.strip()

    # Delete the original oldest memories
    ids_to_delete = [r[0] for r in oldest]
    for row_id in ids_to_delete:
        ep.conn.execute("DELETE FROM episodes WHERE id = ?", (row_id,))
    ep.conn.commit()

    # Insert compressed summary as a single new memory
    ep.conn.execute(
        "INSERT INTO episodes VALUES (?, ?, ?, ?, ?, ?)",
        (
            str(uuid.uuid4()),
            user_id,
            oldest[0][1],   # use timestamp of the oldest memory it replaced
            f"[COMPRESSED: {COMPRESS_OLDEST_N} memories]",
            summary,
            json.dumps(["compressed memory"]),
        ),
    )
    ep.conn.commit()

    return summary


# ── Workflow Pattern Detection ────────────────────────────────────────────────

def detect_workflow_patterns(user_id: str, db_path: str = "dex_memory.db") -> list[dict]:
    """
    Looks at the last 20 queries and finds recurring bigrams (A → B sequences).
    Returns patterns that appear 2+ times with their frequency.

    Example output:
      [{"pattern": "ask about setup → ask about debugging", "count": 3}]
    """
    ep = EpisodicMemory(db_path=db_path)
    rows = ep.conn.execute(
        "SELECT query FROM episodes WHERE user_id = ? ORDER BY timestamp DESC LIMIT 20",
        (user_id,),
    ).fetchall()

    if len(rows) < 2:
        return []

    queries = [r[0] for r in reversed(rows)]   # chronological order

    # Use Claude to extract a short topic label per query
    labels_result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=300,
        system=(
            "For each query below, return a 2-4 word topic label. "
            "Return ONLY a JSON array of strings, one per query.\n"
            f"Queries:\n" + "\n".join(f"{i+1}. {q}" for i, q in enumerate(queries))
        ),
        messages=[{"role": "user", "content": "Label each query."}],
    )
    try:
        text = labels_result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1].lstrip("json")
        labels = json.loads(text)
    except Exception:
        return []

    if len(labels) < 2:
        return []

    # Count bigram frequencies
    bigrams: dict[str, int] = {}
    for i in range(len(labels) - 1):
        key = f"{labels[i]} → {labels[i+1]}"
        bigrams[key] = bigrams.get(key, 0) + 1

    patterns = [
        {"pattern": k, "count": v}
        for k, v in sorted(bigrams.items(), key=lambda x: -x[1])
        if v >= 2
    ]
    return patterns


# ── Dex Agent ─────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a helpful AI assistant with compressed, efficient memory.
You have access to summarized past conversations and know the user's workflow patterns.
Anticipate their next question based on detected patterns. Be concise and proactive."""


def extract_facts(query: str, response: str) -> list[str]:
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=200,
        system='Extract key user facts. Return ONLY a JSON array. Example: ["user is a developer", "uses VS Code"]',
        messages=[{"role": "user", "content": f"User: {query}\nAgent: {response}"}],
    )
    try:
        text = result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1].lstrip("json")
        return json.loads(text)
    except Exception:
        return []


class DexAgent:
    def __init__(self, user_id: str):
        self.user_id = f"dex:{user_id}"
        self.mm = MemoryManager(
            user_id=self.user_id,
            db_path="dex_memory.db",
            collection_name="dex",
        )

    def chat(self, message: str) -> dict:
        # Auto-compress before each turn if threshold exceeded
        compressed = compress_old_memories(self.user_id, db_path="dex_memory.db")

        memories = self.mm.retrieve(message)
        patterns = detect_workflow_patterns(self.user_id, db_path="dex_memory.db")

        memory_parts = []
        if memories["episodic"]:
            lines = [f"  [{e['timestamp'][:10]}] {e['query']}" for e in memories["episodic"][:3]]
            memory_parts.append("Past interactions:\n" + "\n".join(lines))
        if memories["semantic"]:
            facts = [m["text"] for m in memories["semantic"]]
            memory_parts.append("Known facts:\n" + "\n".join(f"  - {f}" for f in facts))
        if patterns:
            pattern_lines = [f"  {p['pattern']} (×{p['count']})" for p in patterns]
            memory_parts.append("Detected workflows:\n" + "\n".join(pattern_lines))

        system = SYSTEM_PROMPT
        if memory_parts:
            system += "\n\nContext:\n" + "\n\n".join(memory_parts)

        response = claude.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=400,
            system=system,
            messages=memories["in_context"] + [{"role": "user", "content": message}],
        )
        reply = response.content[0].text

        facts = extract_facts(message, reply)
        self.mm.add(query=message, response=reply, key_facts=facts)

        return {
            "reply": reply,
            "facts_extracted": facts,
            "compressed_this_turn": compressed is not None,
            "compression_summary": compressed,
            "workflow_patterns": patterns,
        }


# ── Demo ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    agent = DexAgent("dev_user")
    print(f"Dex Agent — Compression + Workflow Detection\n{'=' * 50}")

    turns = [
        "How do I set up a Python virtual environment?",
        "Now I'm getting an import error with numpy",
        "How do I set up a Node.js project?",
        "I'm getting a module not found error with express",
        "How do I set up a Docker container?",
        "Getting a port conflict error with Docker",
    ]

    for msg in turns:
        print(f"\nUser: {msg}")
        result = agent.chat(msg)
        print(f"Dex: {result['reply']}")
        if result["compressed_this_turn"]:
            print(f"  [Compression triggered — {COMPRESS_OLDEST_N} memories → 1]")
        if result["workflow_patterns"]:
            print(f"  [Patterns detected: {result['workflow_patterns']}]")
