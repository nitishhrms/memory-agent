"""
Kastle Variation — Mortgage advisor with per-borrower namespace + payment commitment tracking.

New additions over base memory agent:
  - BorrowerNamespace: prefixes all memory keys with "kastle:borrower:<id>"
    so borrower B001 never pollutes borrower B002's memory.
  - PaymentCommitmentMemory: dedicated SQLite table that tracks every payment
    commitment a borrower makes (amount, due date, status: pending/fulfilled/broken).
  - KastleAgent.chat() auto-detects payment commitments in conversation via Claude
    and writes them to PaymentCommitmentMemory in real time.

Run: python variations/kastle_agent.py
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


# ── Borrower Namespace ────────────────────────────────────────────────────────

def make_borrower_id(raw: str) -> str:
    """Namespace a raw borrower ID so it never collides with other agents."""
    return f"kastle:borrower:{raw}"


# ── Payment Commitment Memory ─────────────────────────────────────────────────

class PaymentCommitmentMemory:
    """
    Tracks every payment commitment a borrower makes.
    Separate from the general memory layers — this is structured, queryable data.
    """

    def __init__(self, db_path: str = "kastle_memory.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS payment_commitments (
                id          TEXT PRIMARY KEY,
                borrower_id TEXT NOT NULL,
                amount      REAL,
                due_date    TEXT,
                status      TEXT DEFAULT 'pending',
                notes       TEXT,
                created_at  TEXT NOT NULL
            )
        """)
        self.conn.commit()

    def add(self, borrower_id: str, amount: float, due_date: str, notes: str = ""):
        self.conn.execute(
            "INSERT INTO payment_commitments VALUES (?, ?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), borrower_id, amount, due_date, "pending",
             notes, datetime.utcnow().isoformat()),
        )
        self.conn.commit()

    def get_by_borrower(self, borrower_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, amount, due_date, status, notes FROM payment_commitments "
            "WHERE borrower_id = ? ORDER BY due_date",
            (borrower_id,),
        ).fetchall()
        return [
            {"id": r[0], "amount": r[1], "due_date": r[2], "status": r[3], "notes": r[4]}
            for r in rows
        ]

    def update_status(self, commitment_id: str, status: str):
        """Mark a commitment as fulfilled or broken."""
        self.conn.execute(
            "UPDATE payment_commitments SET status = ? WHERE id = ?",
            (status, commitment_id),
        )
        self.conn.commit()

    def update_by_match(self, borrower_id: str, status: str, amount: float | None = None) -> bool:
        """Update the most recent pending commitment, optionally matching by amount."""
        if amount is not None:
            row = self.conn.execute(
                "SELECT id FROM payment_commitments WHERE borrower_id=? AND amount=? AND status='pending' "
                "ORDER BY created_at DESC LIMIT 1",
                (borrower_id, amount),
            ).fetchone()
        else:
            row = None
        if not row:
            row = self.conn.execute(
                "SELECT id FROM payment_commitments WHERE borrower_id=? AND status='pending' "
                "ORDER BY created_at DESC LIMIT 1",
                (borrower_id,),
            ).fetchone()
        if row:
            self.update_status(row[0], status)
            return True
        return False

    def summary(self, borrower_id: str) -> str:
        commitments = self.get_by_borrower(borrower_id)
        if not commitments:
            return "No payment commitments on record."
        lines = [f"  ${c['amount']} due {c['due_date']} [{c['status']}] — {c['notes']}" for c in commitments]
        return "Payment commitments:\n" + "\n".join(lines)


# ── Helpers ───────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a helpful mortgage advisor at Kastle.
You have access to the borrower's full memory from past sessions.
When a borrower commits to a payment, acknowledge it clearly with the amount and date.
Always reference their outstanding commitments and history."""


def extract_facts(query: str, response: str) -> list[str]:
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=200,
        system='Extract key borrower facts. Return ONLY a JSON array. Example: ["has $400k mortgage", "prefers fixed rate"]',
        messages=[{"role": "user", "content": f"User: {query}\nAgent: {response}"}],
    )
    try:
        text = result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1].lstrip("json")
        return json.loads(text)
    except Exception:
        return []


def detect_status_update(text: str) -> dict | None:
    """Return {status, amount} if user is marking a payment as fulfilled or broken, else None."""
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=100,
        system=(
            'If the text indicates a payment was made, fulfilled, completed, or missed/broken, '
            'return ONLY raw JSON (no markdown): '
            '{"status": "fulfilled" or "broken", "amount": <number or null>}\n'
            "If no status update found, return only the word: null"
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


def detect_payment_commitment(text: str) -> dict | None:
    """Return {amount, due_date, notes} if a payment commitment is found, else None."""
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=150,
        system=(
            f'Current year: {datetime.utcnow().year}. '
            'If the text contains a payment commitment, return ONLY raw JSON (no markdown): '
            '{"amount": <number>, "due_date": "YYYY-MM-DD", "notes": "<brief>"}\n'
            "If no commitment found, return only the word: null"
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


# ── Kastle Agent ──────────────────────────────────────────────────────────────

class KastleAgent:
    def __init__(self, raw_borrower_id: str):
        self.raw_id = raw_borrower_id
        self.namespaced_id = make_borrower_id(raw_borrower_id)
        self.mm = MemoryManager(
            user_id=self.namespaced_id,
            db_path="kastle_memory.db",
            collection_name="kastle",
        )
        self.payments = PaymentCommitmentMemory(db_path="kastle_memory.db")

    def chat(self, message: str) -> dict:
        memories = self.mm.retrieve(message)

        memory_parts = []
        if memories["episodic"]:
            lines = [f"  [{e['timestamp'][:10]}] {e['query']}" for e in memories["episodic"][:3]]
            memory_parts.append("Past sessions:\n" + "\n".join(lines))
        if memories["semantic"]:
            facts = [m["text"] for m in memories["semantic"]]
            memory_parts.append("Known facts:\n" + "\n".join(f"  - {f}" for f in facts))

        commitment_summary = self.payments.summary(self.raw_id)
        memory_parts.append(commitment_summary)

        system = SYSTEM_PROMPT + f"\n\nBorrower ID: {self.raw_id}"
        if memory_parts:
            system += "\n\nBorrower Memory:\n" + "\n\n".join(memory_parts)

        response = claude.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=400,
            system=system,
            messages=memories["in_context"] + [{"role": "user", "content": message}],
        )
        reply = response.content[0].text

        facts = extract_facts(message, reply)
        self.mm.add(query=message, response=reply, key_facts=facts)

        combined = f"User: {message}\nAgent: {reply}"

        # Check for status update first (fulfilled/broken) before checking for new commitment
        status_update = detect_status_update(combined)
        if status_update:
            self.payments.update_by_match(
                borrower_id=self.raw_id,
                status=status_update.get("status", "fulfilled"),
                amount=status_update.get("amount"),
            )

        payment = None
        if not status_update:
            payment = detect_payment_commitment(combined)
            if payment:
                self.payments.add(
                    borrower_id=self.raw_id,
                    amount=payment.get("amount", 0),
                    due_date=payment.get("due_date", ""),
                    notes=payment.get("notes", ""),
                )

        return {
            "reply": reply,
            "facts_extracted": facts,
            "payment_commitment_detected": payment,
            "status_updated": status_update,
        }


# ── Demo ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    agent = KastleAgent("B001")
    print(f"Kastle Agent — Borrower B001\n{'=' * 50}")

    turns = [
        "Hi, I want to refinance my $450k mortgage",
        "My monthly budget is around $3,200 and I prefer fixed rate",
        "I'll make a payment of $2,500 by 2026-06-15",
        "What commitments have I made so far?",
    ]

    for msg in turns:
        print(f"\nBorrower B001: {msg}")
        result = agent.chat(msg)
        print(f"Kastle Advisor: {result['reply']}")
        if result["payment_commitment_detected"]:
            p = result["payment_commitment_detected"]
            print(f"  [Payment saved → ${p.get('amount')} due {p.get('due_date')}]")
        if result["facts_extracted"]:
            print(f"  [Facts: {result['facts_extracted']}]")

    print(f"\n{'=' * 50}")
    print(agent.payments.summary("B001"))
