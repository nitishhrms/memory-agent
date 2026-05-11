"""
Block 4 — Persona-Based Testing  (Bluejay-style)

Runs all 20 eval questions through 3 user personas:
  1. Impatient User        — short, curt, frustrated
  2. Confused User         — rambling, uncertain, unclear
  3. Non-Native Speaker    — grammar errors, simple structure

Each question is rewritten by Claude into the persona's style, then run
through a fresh agent (context preserved within each persona run, reset
between personas). Scored by LLM judge against the original expected output.

Output: persona_results.json
"""

import os
import sys
import json
import time
from dataclasses import dataclass
from typing import List, Dict

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import anthropic
from dotenv import load_dotenv
from tracing_wrapper import TracedMemoryAgent
from eval_harness import LLMJudge, TEST_QUESTIONS

load_dotenv()

# ── Persona Definitions ───────────────────────────────────────────────────────

PERSONAS = [
    {
        "id": "impatient",
        "label": "Impatient User",
        "description": "Short, curt, demanding. Drops pleasantries. Uses '??', fragments, urgency words.",
        "transform": (
            "Rewrite this message as if typed by a very impatient person. "
            "Make it shorter, more curt, possibly demanding or abrupt. "
            "Drop all pleasantries. Use fragments and urgency. Keep the core meaning. "
            "Return ONLY the rewritten message."
        ),
    },
    {
        "id": "confused",
        "label": "Confused User",
        "description": "Rambles, repeats themselves, uses 'um', 'like', 'I think', 'or something'.",
        "transform": (
            "Rewrite this message as if typed by a confused, uncertain person. "
            "Add rambling, restate the same thing in multiple ways, use 'um', 'like', "
            "'I think', 'or something like that'. Keep the core meaning. "
            "Return ONLY the rewritten message."
        ),
    },
    {
        "id": "non_native",
        "label": "Non-Native English Speaker",
        "description": "Missing articles (a/the), grammar errors, simple sentence structure.",
        "transform": (
            "Rewrite this message as if typed by someone whose first language is not English. "
            "Omit 'a'/'the', add small grammar errors, simplify structure, occasionally "
            "use a slightly wrong word. Keep the meaning clear. "
            "Return ONLY the rewritten message."
        ),
    },
]


# ── Persona Transformer ───────────────────────────────────────────────────────

class PersonaTransformer:
    def __init__(self):
        self.client = anthropic.Anthropic()
        self.model = "claude-haiku-4-5-20251001"

    def transform(self, question: str, instruction: str) -> str:
        result = self.client.messages.create(
            model=self.model,
            max_tokens=150,
            messages=[{"role": "user", "content": f"{instruction}\n\nOriginal: {question}"}],
        )
        return result.content[0].text.strip()


# ── Data Class ────────────────────────────────────────────────────────────────

@dataclass
class PersonaScore:
    persona_id: str
    question_id: int
    category: str
    original_question: str
    persona_question: str
    response: str
    overall: float
    relevance: int
    memory_use: int
    helpfulness: int
    accuracy: int
    reasoning: str
    latency_ms: float


# ── Persona Harness ───────────────────────────────────────────────────────────

class PersonaHarness:
    def __init__(self):
        self.transformer = PersonaTransformer()
        self.judge = LLMJudge()
        self.results: List[PersonaScore] = []

    def run_all(self):
        print(f"\n{'='*60}")
        print("BLOCK 4 — Persona-Based Testing  (Bluejay style)")
        print(f"{'='*60}")

        for persona in PERSONAS:
            print(f"\n[PERSONA] {persona['label']}")
            print(f"  {persona['description']}")
            print(f"  {'─'*52}")

            agent = TracedMemoryAgent(user_id=f"persona_{persona['id']}_user")
            agent.mm.forget()

            persona_scores: List[float] = []

            for q in TEST_QUESTIONS:
                pq = self.transformer.transform(q["question"], persona["transform"])

                print(f"  Q{q['id']:02d}  original : {q['question'][:48]}...")
                print(f"        persona  : {pq[:48]}...")

                t0 = time.time()
                response = agent.chat(pq)
                latency_ms = round((time.time() - t0) * 1000, 2)

                # Judge against ORIGINAL expected — intent is the same, only style changed
                score = self.judge.score(q["id"], q["question"], response, q["expected"])

                ps = PersonaScore(
                    persona_id=persona["id"],
                    question_id=q["id"],
                    category=q["category"],
                    original_question=q["question"],
                    persona_question=pq,
                    response=response,
                    overall=score.overall,
                    relevance=score.relevance,
                    memory_use=score.memory_use,
                    helpfulness=score.helpfulness,
                    accuracy=score.accuracy,
                    reasoning=score.reasoning,
                    latency_ms=latency_ms,
                )
                persona_scores.append(score.overall)
                self.results.append(ps)

                bar = "█" * int(score.overall) + "░" * (5 - int(score.overall))
                print(f"        score: {score.overall}/5  [{bar}]")

            avg = sum(persona_scores) / len(persona_scores)
            print(f"\n  {persona['label']} average: {avg:.2f}/5.0")

        self._print_report()

    def _print_report(self):
        # Per-persona averages
        persona_avgs: Dict[str, float] = {}
        for p in PERSONAS:
            scores = [s.overall for s in self.results if s.persona_id == p["id"]]
            persona_avgs[p["id"]] = round(sum(scores) / len(scores), 2)

        print(f"\n{'='*60}")
        print("PERSONA REPORT")
        print(f"{'='*60}")
        for p in PERSONAS:
            avg = persona_avgs[p["id"]]
            pct = (avg / 5) * 100
            bar = "█" * int(avg) + "░" * (5 - int(avg))
            status = "PASS" if pct >= 80 else "FAIL"
            print(f"  {p['label']:<28} {avg:.2f}/5  [{bar}]  ({pct:.0f}%)  [{status}]")

        worst_id = min(persona_avgs, key=persona_avgs.get)
        worst = next(p for p in PERSONAS if p["id"] == worst_id)
        print(f"\nHardest persona for the agent: {worst['label']} ({persona_avgs[worst_id]:.2f}/5)")

        # Category breakdown per persona
        print(f"\nCategory scores per persona:")
        categories = sorted({s.category for s in self.results})
        header = f"  {'Category':<14}" + "".join(f"{p['id'][:12]:<14}" for p in PERSONAS)
        print(header)
        for cat in categories:
            row = f"  {cat:<14}"
            for p in PERSONAS:
                cat_scores = [s.overall for s in self.results
                              if s.persona_id == p["id"] and s.category == cat]
                avg = sum(cat_scores) / len(cat_scores) if cat_scores else 0
                row += f"{avg:.2f}          "
            print(row)

        # Save results
        output = {
            "personas": [p["id"] for p in PERSONAS],
            "summary": {
                p["id"]: {
                    "label": p["label"],
                    "avg_score": persona_avgs[p["id"]],
                    "avg_pct": round((persona_avgs[p["id"]] / 5) * 100, 1),
                    "pass": (persona_avgs[p["id"]] / 5) * 100 >= 80,
                }
                for p in PERSONAS
            },
            "results": [
                {
                    "persona_id": s.persona_id,
                    "question_id": s.question_id,
                    "category": s.category,
                    "original_question": s.original_question,
                    "persona_question": s.persona_question,
                    "scores": {
                        "overall": s.overall,
                        "relevance": s.relevance,
                        "memory_use": s.memory_use,
                        "helpfulness": s.helpfulness,
                        "accuracy": s.accuracy,
                    },
                    "reasoning": s.reasoning,
                    "latency_ms": s.latency_ms,
                }
                for s in self.results
            ],
        }

        out_path = os.path.join(os.path.dirname(__file__), "persona_results.json")
        with open(out_path, "w") as f:
            json.dump(output, f, indent=2)
        print(f"\nFull results saved to persona_results.json")


if __name__ == "__main__":
    PersonaHarness().run_all()
