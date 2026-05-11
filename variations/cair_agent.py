"""
Cair Health Variation — Patient memory agent with claim denial tracking.

Identical pattern to kastle_agent.py with domain-specific renames:
  borrower  → patient
  payment   → claim denial
  mortgage  → health insurance / prior authorization

New additions:
  - PatientNamespace: prefixes memory keys with "cair:patient:<id>"
  - ClaimDenialMemory: tracks every claim denial per patient
    (claim_id, denial_reason, payer, status: appealing/overturned/upheld)
  - CairAgent.chat() auto-detects claim denials in conversation and logs them.

Run: python variations/cair_agent.py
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


# ── Patient Namespace ─────────────────────────────────────────────────────────

def make_patient_id(raw: str) -> str:
    return f"cair:patient:{raw}"


# ── Claim Denial Memory ───────────────────────────────────────────────────────

class ClaimDenialMemory:
    """
    Tracks every claim denial a patient has faced.
    Same pattern as PaymentCommitmentMemory — just different domain vocabulary.
    """

    def __init__(self, db_path: str = "cair_memory.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS claim_denials (
                id            TEXT PRIMARY KEY,
                patient_id    TEXT NOT NULL,
                claim_id      TEXT,
                denial_reason TEXT,
                payer         TEXT,
                status        TEXT DEFAULT 'appealing',
                notes         TEXT,
                created_at    TEXT NOT NULL
            )
        """)
        self.conn.commit()

    def add(self, patient_id: str, claim_id: str, denial_reason: str,
            payer: str = "", notes: str = ""):
        self.conn.execute(
            "INSERT INTO claim_denials VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), patient_id, claim_id, denial_reason,
             payer, "appealing", notes, datetime.utcnow().isoformat()),
        )
        self.conn.commit()

    def get_by_patient(self, patient_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, claim_id, denial_reason, payer, status, notes "
            "FROM claim_denials WHERE patient_id = ? ORDER BY created_at DESC",
            (patient_id,),
        ).fetchall()
        return [
            {"id": r[0], "claim_id": r[1], "denial_reason": r[2],
             "payer": r[3], "status": r[4], "notes": r[5]}
            for r in rows
        ]

    def update_status(self, denial_id: str, status: str):
        """Update status: appealing → overturned or upheld."""
        self.conn.execute(
            "UPDATE claim_denials SET status = ? WHERE id = ?",
            (status, denial_id),
        )
        self.conn.commit()

    def summary(self, patient_id: str) -> str:
        denials = self.get_by_patient(patient_id)
        if not denials:
            return "No claim denials on record."
        lines = [
            f"  Claim {d['claim_id']} — {d['denial_reason']} by {d['payer']} [{d['status']}]"
            for d in denials
        ]
        return "Claim denials:\n" + "\n".join(lines)


# ── Helpers ───────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a helpful patient advocate at Cair Health.
You have access to the patient's full memory from past sessions.
Help patients understand and appeal their insurance claim denials.
Always reference their denial history and provide clear next steps."""


def extract_facts(query: str, response: str) -> list[str]:
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=200,
        system='Extract key patient facts. Return ONLY a JSON array. Example: ["has diabetes diagnosis", "Blue Cross insurance", "denied MRI claim"]',
        messages=[{"role": "user", "content": f"Patient: {query}\nAgent: {response}"}],
    )
    try:
        text = result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1].lstrip("json")
        return json.loads(text)
    except Exception:
        return []


def detect_claim_denial(text: str) -> dict | None:
    """Return {claim_id, denial_reason, payer, notes} if a claim denial is mentioned, else None."""
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=150,
        system=(
            "If the text mentions a claim denial, return JSON: "
            '{"claim_id": "<id or unknown>", "denial_reason": "<reason>", "payer": "<insurer>", "notes": "<brief>"}\n'
            "If no claim denial found, return the word: null"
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


# ── Cair Agent ────────────────────────────────────────────────────────────────

class CairAgent:
    def __init__(self, raw_patient_id: str):
        self.raw_id = raw_patient_id
        self.namespaced_id = make_patient_id(raw_patient_id)
        self.mm = MemoryManager(
            user_id=self.namespaced_id,
            db_path="cair_memory.db",
            collection_name="cair",
        )
        self.denials = ClaimDenialMemory(db_path="cair_memory.db")

    def chat(self, message: str) -> dict:
        memories = self.mm.retrieve(message)

        memory_parts = []
        if memories["episodic"]:
            lines = [f"  [{e['timestamp'][:10]}] {e['query']}" for e in memories["episodic"][:3]]
            memory_parts.append("Past sessions:\n" + "\n".join(lines))
        if memories["semantic"]:
            facts = [m["text"] for m in memories["semantic"]]
            memory_parts.append("Known facts:\n" + "\n".join(f"  - {f}" for f in facts))

        denial_summary = self.denials.summary(self.raw_id)
        memory_parts.append(denial_summary)

        system = SYSTEM_PROMPT + f"\n\nPatient ID: {self.raw_id}"
        if memory_parts:
            system += "\n\nPatient Memory:\n" + "\n\n".join(memory_parts)

        response = claude.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=400,
            system=system,
            messages=memories["in_context"] + [{"role": "user", "content": message}],
        )
        reply = response.content[0].text

        facts = extract_facts(message, reply)
        self.mm.add(query=message, response=reply, key_facts=facts)

        denial = detect_claim_denial(f"Patient: {message}\nAgent: {reply}")
        if denial:
            self.denials.add(
                patient_id=self.raw_id,
                claim_id=denial.get("claim_id", "unknown"),
                denial_reason=denial.get("denial_reason", ""),
                payer=denial.get("payer", ""),
                notes=denial.get("notes", ""),
            )

        return {
            "reply": reply,
            "facts_extracted": facts,
            "claim_denial_detected": denial,
        }


# ── Demo ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    agent = CairAgent("P001")
    print(f"Cair Health Agent — Patient P001\n{'=' * 50}")

    turns = [
        "Hi, my name is Sarah and I have Blue Cross insurance",
        "My MRI claim CLM-4892 was denied — they said it wasn't medically necessary",
        "My doctor disagrees, she said it's essential for my diagnosis",
        "What should I do to appeal this denial?",
    ]

    for msg in turns:
        print(f"\nPatient P001: {msg}")
        result = agent.chat(msg)
        print(f"Cair Advocate: {result['reply']}")
        if result["claim_denial_detected"]:
            d = result["claim_denial_detected"]
            print(f"  [Denial saved → Claim {d.get('claim_id')} — {d.get('denial_reason')}]")
        if result["facts_extracted"]:
            print(f"  [Facts: {result['facts_extracted']}]")

    print(f"\n{'=' * 50}")
    print(agent.denials.summary("P001"))
