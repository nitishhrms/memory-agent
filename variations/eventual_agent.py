"""
Eventual / AfterQuery Variation — Dataset memory + curation decision memory.

Use case: AI assistant for data teams. Remembers datasets the user works with
and tracks every curation decision made (keep, drop, transform, flag) so
decisions are consistent and auditable across sessions.

New additions:
  - DatasetMemory: stores datasets the user mentions — name, schema snippet,
    source, row count, last used. Recalled when user asks about data.
  - CurationDecisionMemory: stores every curation decision made per dataset
    column or record type (e.g. "drop nulls in age column", "flag revenue < 0").
    Prevents the agent from giving contradictory advice across sessions.

Run: python variations/eventual_agent.py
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


# ── Dataset Memory ────────────────────────────────────────────────────────────

class DatasetMemory:
    """
    Tracks datasets the user works with.
    When a dataset is mentioned again, its record is updated (upsert by name).
    """

    def __init__(self, db_path: str = "eventual_memory.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS datasets (
                id          TEXT PRIMARY KEY,
                user_id     TEXT NOT NULL,
                name        TEXT NOT NULL,
                source      TEXT,
                row_count   TEXT,
                schema_hint TEXT,
                last_seen   TEXT NOT NULL,
                UNIQUE(user_id, name)
            )
        """)
        self.conn.commit()

    def upsert(self, user_id: str, name: str, source: str = "",
               row_count: str = "", schema_hint: str = ""):
        existing = self.conn.execute(
            "SELECT id FROM datasets WHERE user_id = ? AND name = ?",
            (user_id, name),
        ).fetchone()
        now = datetime.utcnow().isoformat()
        if existing:
            self.conn.execute(
                "UPDATE datasets SET source=?, row_count=?, schema_hint=?, last_seen=? WHERE id=?",
                (source, row_count, schema_hint, now, existing[0]),
            )
        else:
            self.conn.execute(
                "INSERT INTO datasets VALUES (?, ?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), user_id, name, source, row_count, schema_hint, now),
            )
        self.conn.commit()

    def get_all(self, user_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT name, source, row_count, schema_hint, last_seen FROM datasets "
            "WHERE user_id = ? ORDER BY last_seen DESC",
            (user_id,),
        ).fetchall()
        return [
            {"name": r[0], "source": r[1], "row_count": r[2],
             "schema_hint": r[3], "last_seen": r[4][:10]}
            for r in rows
        ]

    def summary(self, user_id: str) -> str:
        datasets = self.get_all(user_id)
        if not datasets:
            return "No datasets on record."
        lines = [
            f"  {d['name']} — {d['source'] or 'unknown source'}, "
            f"{d['row_count'] or '?'} rows (last seen {d['last_seen']})"
            for d in datasets
        ]
        return "Known datasets:\n" + "\n".join(lines)


# ── Curation Decision Memory ──────────────────────────────────────────────────

class CurationDecisionMemory:
    """
    Stores every curation decision made, keyed by dataset + column/field.
    Upserts so the latest decision per (dataset, field) always wins.
    This makes the agent's advice consistent and auditable.
    """

    def __init__(self, db_path: str = "eventual_memory.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS curation_decisions (
                id          TEXT PRIMARY KEY,
                user_id     TEXT NOT NULL,
                dataset     TEXT NOT NULL,
                field       TEXT NOT NULL,
                decision    TEXT NOT NULL,
                rationale   TEXT,
                decided_at  TEXT NOT NULL,
                UNIQUE(user_id, dataset, field)
            )
        """)
        self.conn.commit()

    def upsert(self, user_id: str, dataset: str, field: str,
               decision: str, rationale: str = ""):
        existing = self.conn.execute(
            "SELECT id FROM curation_decisions WHERE user_id=? AND dataset=? AND field=?",
            (user_id, dataset, field),
        ).fetchone()
        now = datetime.utcnow().isoformat()
        if existing:
            self.conn.execute(
                "UPDATE curation_decisions SET decision=?, rationale=?, decided_at=? WHERE id=?",
                (decision, rationale, now, existing[0]),
            )
        else:
            self.conn.execute(
                "INSERT INTO curation_decisions VALUES (?, ?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), user_id, dataset, field, decision, rationale, now),
            )
        self.conn.commit()

    def get_by_dataset(self, user_id: str, dataset: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT field, decision, rationale, decided_at FROM curation_decisions "
            "WHERE user_id=? AND dataset=? ORDER BY decided_at DESC",
            (user_id, dataset),
        ).fetchall()
        return [
            {"field": r[0], "decision": r[1], "rationale": r[2], "date": r[3][:10]}
            for r in rows
        ]

    def get_all(self, user_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT dataset, field, decision, rationale, decided_at FROM curation_decisions "
            "WHERE user_id=? ORDER BY decided_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        return [
            {"dataset": r[0], "field": r[1], "decision": r[2],
             "rationale": r[3], "date": r[4][:10]}
            for r in rows
        ]

    def summary(self, user_id: str) -> str:
        decisions = self.get_all(user_id)
        if not decisions:
            return "No curation decisions on record."
        lines = [
            f"  [{d['date']}] {d['dataset']}.{d['field']}: {d['decision']}"
            + (f" — {d['rationale']}" if d['rationale'] else "")
            for d in decisions
        ]
        return "Curation decisions:\n" + "\n".join(lines)


# ── Helpers ───────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a data curation assistant for Eventual/AfterQuery.
You remember every dataset the user works with and every curation decision they've made.
Always give advice consistent with past decisions. Flag contradictions.
Be precise about dataset names, column names, and data types."""


def extract_facts(query: str, response: str) -> list[str]:
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=200,
        system='Extract key facts about the user or their data work. Return ONLY a JSON array.',
        messages=[{"role": "user", "content": f"User: {query}\nAgent: {response}"}],
    )
    try:
        text = result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1].lstrip("json")
        return json.loads(text)
    except Exception:
        return []


def extract_dataset(text: str) -> dict | None:
    """Detect if a dataset is mentioned and extract its metadata."""
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=150,
        system=(
            "If a dataset is mentioned, return JSON: "
            '{"name": "<name>", "source": "<source or empty>", "row_count": "<count or empty>", "schema_hint": "<columns or empty>"}\n'
            "If no dataset mentioned, return: null"
        ),
        messages=[{"role": "user", "content": text}],
    )
    try:
        raw = result.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip()
        if raw.lower() == "null" or not raw.startswith("{"):
            return None
        return json.loads(raw)
    except Exception:
        return None


def extract_curation_decisions(text: str) -> list[dict]:
    """Detect any curation decisions (drop, keep, transform, flag) in the conversation."""
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=300,
        system=(
            "Detect any data curation decisions in the text. "
            "Return a JSON array of {dataset, field, decision, rationale} objects. "
            'Decisions: "drop nulls", "keep as-is", "transform", "flag for review", "normalize", etc. '
            'Example: [{"dataset": "sales_data", "field": "revenue", "decision": "flag negatives", "rationale": "likely data entry error"}]\n'
            "If no decisions, return: []"
        ),
        messages=[{"role": "user", "content": text}],
    )
    try:
        text_out = result.content[0].text.strip()
        if text_out.startswith("```"):
            text_out = text_out.split("```")[1].lstrip("json")
        return json.loads(text_out)
    except Exception:
        return []


# ── Eventual Agent ────────────────────────────────────────────────────────────

class EventualAgent:
    def __init__(self, user_id: str):
        self.user_id = f"eventual:{user_id}"
        self.mm = MemoryManager(
            user_id=self.user_id,
            db_path="eventual_memory.db",
            collection_name="eventual",
        )
        self.datasets = DatasetMemory(db_path="eventual_memory.db")
        self.decisions = CurationDecisionMemory(db_path="eventual_memory.db")

    def chat(self, message: str) -> dict:
        memories = self.mm.retrieve(message)

        memory_parts = []
        if memories["episodic"]:
            lines = [f"  [{e['timestamp'][:10]}] {e['query']}" for e in memories["episodic"][:3]]
            memory_parts.append("Past interactions:\n" + "\n".join(lines))
        if memories["semantic"]:
            facts = [m["text"] for m in memories["semantic"]]
            memory_parts.append("Known facts:\n" + "\n".join(f"  - {f}" for f in facts))

        memory_parts.append(self.datasets.summary(self.user_id))
        memory_parts.append(self.decisions.summary(self.user_id))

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

        # Detect and save dataset metadata
        combined = f"User: {message}\nAgent: {reply}"
        dataset = extract_dataset(combined)
        if dataset:
            self.datasets.upsert(
                user_id=self.user_id,
                name=dataset.get("name", ""),
                source=dataset.get("source", ""),
                row_count=dataset.get("row_count", ""),
                schema_hint=dataset.get("schema_hint", ""),
            )

        # Detect and save curation decisions
        curation = extract_curation_decisions(combined)
        for d in curation:
            self.decisions.upsert(
                user_id=self.user_id,
                dataset=d.get("dataset", "unknown"),
                field=d.get("field", "unknown"),
                decision=d.get("decision", ""),
                rationale=d.get("rationale", ""),
            )

        return {
            "reply": reply,
            "facts_extracted": facts,
            "dataset_saved": dataset,
            "curation_decisions_saved": curation,
        }


# ── Demo ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    agent = EventualAgent("data_team")
    print(f"Eventual/AfterQuery Agent — Dataset + Curation Memory\n{'=' * 55}")

    turns = [
        "I'm working with a dataset called sales_data, about 2M rows from Snowflake",
        "The revenue column has some negative values — should I drop or flag them?",
        "Let's flag negatives in revenue for review — probably data entry errors",
        "The age column has 15% nulls. What should I do?",
        "Drop the null rows in age — it's a required field for our analysis",
        "What curation decisions have we made on sales_data so far?",
    ]

    for msg in turns:
        print(f"\nUser: {msg}")
        result = agent.chat(msg)
        print(f"Eventual: {result['reply']}")
        if result["dataset_saved"]:
            print(f"  [Dataset saved → {result['dataset_saved']['name']}]")
        if result["curation_decisions_saved"]:
            for d in result["curation_decisions_saved"]:
                print(f"  [Decision saved → {d.get('dataset')}.{d.get('field')}: {d.get('decision')}]")

    print(f"\n{'=' * 55}")
    print(agent.datasets.summary(agent.user_id))
    print()
    print(agent.decisions.summary(agent.user_id))
