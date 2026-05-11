"""
Bud Variation — Memory agent with task memory + preference memory.

New additions over base memory agent:
  - TaskMemory: stores completed tasks with the approach used and outcome.
    Next time a similar task comes up, the agent recalls what worked before.
  - PreferenceMemory: stores explicit preferences ("I prefer X") and inferred
    preferences (patterns Claude detects in conversation). Keyed by category
    (communication_style, tool_preference, output_format, etc.)
  - BudAgent.chat() auto-extracts both tasks and preferences after every turn.

Run: python variations/bud_agent.py
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json, uuid, sqlite3
from datetime import datetime
from dotenv import load_dotenv
from memory_manager import MemoryManager
import anthropic

load_dotenv()
claude = anthropic.Anthropic()


# ── Task Memory ───────────────────────────────────────────────────────────────

class TaskMemory:
    """
    Stores completed tasks and the approach that worked.
    When the user asks about a similar task later, the agent can say
    "last time you did X this way and it worked."
    """

    def __init__(self, db_path: str = "bud_memory.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id          TEXT PRIMARY KEY,
                user_id     TEXT NOT NULL,
                task        TEXT NOT NULL,
                approach    TEXT NOT NULL,
                outcome     TEXT DEFAULT 'completed',
                created_at  TEXT NOT NULL
            )
        """)
        self.conn.commit()

    def add(self, user_id: str, task: str, approach: str, outcome: str = "completed"):
        self.conn.execute(
            "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), user_id, task, approach, outcome,
             datetime.utcnow().isoformat()),
        )
        self.conn.commit()

    def get_recent(self, user_id: str, limit: int = 5) -> list[dict]:
        rows = self.conn.execute(
            "SELECT task, approach, outcome, created_at FROM tasks "
            "WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [
            {"task": r[0], "approach": r[1], "outcome": r[2], "date": r[3][:10]}
            for r in rows
        ]

    def summary(self, user_id: str) -> str:
        tasks = self.get_recent(user_id)
        if not tasks:
            return "No completed tasks on record."
        lines = [f"  [{t['date']}] {t['task']} — approach: {t['approach']} [{t['outcome']}]" for t in tasks]
        return "Completed tasks:\n" + "\n".join(lines)


# ── Preference Memory ─────────────────────────────────────────────────────────

class PreferenceMemory:
    """
    Stores user preferences by category.
    Source can be 'explicit' (user stated it directly) or 'inferred' (Claude detected it).
    When the same category is updated, the old value is overwritten (upsert).
    """

    def __init__(self, db_path: str = "bud_memory.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS preferences (
                id          TEXT PRIMARY KEY,
                user_id     TEXT NOT NULL,
                category    TEXT NOT NULL,
                value       TEXT NOT NULL,
                source      TEXT DEFAULT 'explicit',
                updated_at  TEXT NOT NULL,
                UNIQUE(user_id, category)
            )
        """)
        self.conn.commit()

    def upsert(self, user_id: str, category: str, value: str, source: str = "explicit"):
        existing = self.conn.execute(
            "SELECT id FROM preferences WHERE user_id = ? AND category = ?",
            (user_id, category),
        ).fetchone()
        if existing:
            self.conn.execute(
                "UPDATE preferences SET value = ?, source = ?, updated_at = ? WHERE id = ?",
                (value, source, datetime.utcnow().isoformat(), existing[0]),
            )
        else:
            self.conn.execute(
                "INSERT INTO preferences VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), user_id, category, value, source,
                 datetime.utcnow().isoformat()),
            )
        self.conn.commit()

    def get_all(self, user_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT category, value, source FROM preferences WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        return [{"category": r[0], "value": r[1], "source": r[2]} for r in rows]

    def summary(self, user_id: str) -> str:
        prefs = self.get_all(user_id)
        if not prefs:
            return "No preferences recorded."
        lines = [f"  {p['category']}: {p['value']} ({p['source']})" for p in prefs]
        return "User preferences:\n" + "\n".join(lines)


# ── Helpers ───────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are Bud, a helpful personal AI assistant that learns your working style.
You remember completed tasks and what approach worked, so you give consistent advice.
You track preferences and tailor responses to match how the user likes to work."""


def extract_facts(query: str, response: str) -> list[str]:
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=200,
        system='Extract key user facts. Return ONLY a JSON array. Example: ["uses Python", "prefers bullet points"]',
        messages=[{"role": "user", "content": f"User: {query}\nAgent: {response}"}],
    )
    try:
        text = result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1].lstrip("json")
        parsed = json.loads(text)
        # Normalize: Haiku sometimes returns [{fact, category}] instead of ["string"]
        return [
            v if isinstance(v, str) else str(v.get("fact") or v.get("text") or v.get("value") or next(iter(v.values()), ""))
            for v in parsed
        ]
    except Exception:
        return []


def extract_task(query: str, response: str) -> dict | None:
    """Detect if a task was described and an approach was agreed upon."""
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=150,
        system=(
            "If this conversation describes a task the user is doing and an approach to use, return JSON: "
            '{"task": "<task description>", "approach": "<approach used>", "outcome": "completed"}\n'
            "If no clear task+approach pair, return: null"
        ),
        messages=[{"role": "user", "content": f"User: {query}\nAgent: {response}"}],
    )
    try:
        raw = result.content[0].text.strip()
        if raw.lower() == "null" or not raw.startswith("{"):
            return None
        return json.loads(raw)
    except Exception:
        return None


def extract_preferences(query: str, response: str) -> list[dict]:
    """Detect explicit or inferred preferences from the conversation."""
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=200,
        system=(
            "Detect any user preferences from this conversation. "
            "Return a JSON array of {category, value, source} objects. "
            'source is "explicit" if user stated it, "inferred" if you detected it from behavior. '
            'Categories: output_format, tool_preference, communication_style, language, detail_level. '
            'Example: [{"category": "output_format", "value": "bullet points", "source": "explicit"}]\n'
            "If no preferences, return: []"
        ),
        messages=[{"role": "user", "content": f"User: {query}\nAgent: {response}"}],
    )
    try:
        text = result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1].lstrip("json")
        return json.loads(text)
    except Exception:
        return []


# ── Bud Agent ─────────────────────────────────────────────────────────────────

class BudAgent:
    def __init__(self, user_id: str):
        self.user_id = f"bud:{user_id}"
        self.mm = MemoryManager(
            user_id=self.user_id,
            db_path="bud_memory.db",
            collection_name="bud",
        )
        self.tasks = TaskMemory(db_path="bud_memory.db")
        self.preferences = PreferenceMemory(db_path="bud_memory.db")

    def chat(self, message: str) -> dict:
        memories = self.mm.retrieve(message)

        memory_parts = []
        if memories["episodic"]:
            lines = [f"  [{e['timestamp'][:10]}] {e['query']}" for e in memories["episodic"][:3]]
            memory_parts.append("Past interactions:\n" + "\n".join(lines))
        if memories["semantic"]:
            facts = [m["text"] for m in memories["semantic"]]
            memory_parts.append("Known facts:\n" + "\n".join(f"  - {f}" for f in facts))

        memory_parts.append(self.tasks.summary(self.user_id))
        memory_parts.append(self.preferences.summary(self.user_id))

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

        # Save to base memory layers
        facts = extract_facts(message, reply)
        self.mm.add(query=message, response=reply, key_facts=facts)

        # Save task if detected
        task = extract_task(message, reply)
        if task:
            self.tasks.add(
                user_id=self.user_id,
                task=task["task"],
                approach=task["approach"],
                outcome=task.get("outcome", "completed"),
            )

        # Save preferences if detected
        prefs = extract_preferences(message, reply)
        for p in prefs:
            self.preferences.upsert(
                user_id=self.user_id,
                category=p["category"],
                value=p["value"],
                source=p.get("source", "inferred"),
            )

        return {
            "reply": reply,
            "facts_extracted": facts,
            "task_saved": task,
            "preferences_saved": prefs,
        }


# ── Demo ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    agent = BudAgent("anush")
    print(f"Bud Agent — Task + Preference Memory\n{'=' * 50}")

    turns = [
        "I prefer bullet points and short answers, no long paragraphs",
        "I'm deploying a FastAPI app to Render — what's the best approach?",
        "I deployed it using a Dockerfile with gunicorn. Worked great!",
        "Now I need to add environment variables to the deployment",
        "What approach did I use to deploy my FastAPI app earlier?",
    ]

    for msg in turns:
        print(f"\nUser: {msg}")
        result = agent.chat(msg)
        print(f"Bud: {result['reply']}")
        if result["task_saved"]:
            t = result["task_saved"]
            print(f"  [Task saved → {t['task']} | approach: {t['approach']}]")
        if result["preferences_saved"]:
            print(f"  [Preferences saved → {result['preferences_saved']}]")

    print(f"\n{'=' * 50}")
    print(agent.tasks.summary(agent.user_id))
    print()
    print(agent.preferences.summary(agent.user_id))
