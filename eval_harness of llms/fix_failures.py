"""
Block 7 — Auto-Fix Top Failures

Reads eval_results.json (produced by eval_harness.py / Block 2),
identifies the 3 lowest-scoring questions, uses Claude to diagnose WHY
they failed, applies a targeted system-prompt patch, re-runs those
conversation chains, and verifies improvement.

Output: fix_results.json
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

EVAL_RESULTS_PATH = os.path.join(os.path.dirname(__file__), "eval_results.json")
FIX_RESULTS_PATH = os.path.join(os.path.dirname(__file__), "fix_results.json")


# ── Patched Agent ─────────────────────────────────────────────────────────────
# Subclasses TracedMemoryAgent to inject a system-prompt patch without
# touching the base class. The patch is inserted between the base instruction
# and the retrieved memory block so the model sees it as authoritative guidance.


class PatchedMemoryAgent(TracedMemoryAgent):
    def __init__(self, user_id: str, prompt_patch: str = ""):
        super().__init__(user_id)
        self.prompt_patch = prompt_patch

    def chat(self, message: str) -> str:
        memories = self.retrieve_memories(message)

        memory_parts = []
        if memories.get("episodic"):
            lines = [
                f"  - [{e['timestamp'][:10]}] {e['query']}"
                for e in memories["episodic"][:3]
            ]
            memory_parts.append("Past interactions:\n" + "\n".join(lines))
        if memories.get("semantic"):
            facts = [m["text"] for m in memories["semantic"]]
            memory_parts.append(
                "Known facts about user:\n" + "\n".join(f"  - {f}" for f in facts)
            )

        system_prompt = "You are a helpful personal AI assistant with persistent memory."
        
        if self.prompt_patch:
            system_prompt += f"\n\nAdditional guidance:\n{self.prompt_patch}"
        if memory_parts:
            system_prompt += "\n\nUser memory:\n" + "\n\n".join(memory_parts)

        messages = memories.get("in_context", []) + [{"role": "user", "content": message}]
        reply = self.call_llm(system_prompt, messages)
        facts = self.extract_facts_traced(message, reply)
        self.mm.add(query=message, response=reply, key_facts=facts)
        return reply


# ── Failure Diagnoser ─────────────────────────────────────────────────────────

@dataclass
class Diagnosis:
    question_id: int
    root_cause: str
    fix_suggestion: str
    prompt_patch: str


class FailureDiagnoser:
    def __init__(self):
        self.client = anthropic.Anthropic()
        self.model = "claude-sonnet-4-6"  # Separate from agent model (Haiku) to avoid self-evaluation bias

    def diagnose(
        self,
        question_id: int,
        question: str,
        response: str,
        expected: str,
        score: float,
        reasoning: str,
    ) -> Diagnosis:
        prompt = f"""You are improving a memory-enabled AI assistant that scored {score}/5.0.

Question asked: {question}
Expected content: {expected}
Agent's actual response: {response}
Judge's reasoning: {reasoning}

Analyze the failure and provide a targeted system-prompt patch.

Return ONLY valid JSON:
{{
  "root_cause": "<one sentence: what specifically went wrong>",
  "fix_suggestion": "<one sentence: what should change>",
  "prompt_patch": "<2-3 sentences to add to the system prompt to prevent this failure>"
}}"""

        result = self.client.messages.create(
            model=self.model,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            text = result.content[0].text.strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            data = json.loads(text)
        except Exception:
            data = {
                "root_cause": "Could not diagnose automatically",
                "fix_suggestion": "Review memory retrieval logic",
                "prompt_patch": "",
            }

        return Diagnosis(
            question_id=question_id,
            root_cause=data.get("root_cause", ""),
            fix_suggestion=data.get("fix_suggestion", ""),
            prompt_patch=data.get("prompt_patch", ""),
        )


# ── Fix Harness ───────────────────────────────────────────────────────────────

class FixHarness:
    def __init__(self):
        self.diagnoser = FailureDiagnoser()
        self.judge = LLMJudge()
        self.question_map = {q["id"]: q for q in TEST_QUESTIONS}

    def run(self):
        print(f"\n{'='*60}")
        print("BLOCK 7 — Auto-Fix Top Failures")
        print(f"{'='*60}\n")

        # 1. Load eval results
        if not os.path.exists(EVAL_RESULTS_PATH):
            print(f"[ERROR] {EVAL_RESULTS_PATH} not found.")
            print("Run eval_harness.py first (Block 2) to generate results.")
            return

        with open(EVAL_RESULTS_PATH) as f:
            eval_data = json.load(f)

        print(
            f"[INFO] Loaded eval results — "
            f"score: {eval_data['overall_score']}/5.0 ({eval_data['overall_pct']}%)"
        )

        # 2. Find top 3 failures (lowest overall scores)
        results_sorted = sorted(eval_data["results"], key=lambda r: r["scores"]["overall"])
        top_failures = results_sorted[:3]

        print(f"\n[INFO] Top 3 failures to fix:")
        for i, f in enumerate(top_failures, 1):
            print(f"  {i}. Q{f['id']:02d}: {f['question'][:52]}... (score: {f['scores']['overall']}/5.0)")

        # 3. Diagnose each failure with Claude
        print(f"\n[STEP 1] Diagnosing failures with Claude...")
        diagnoses: List[Diagnosis] = []
        for failure in top_failures:
            q = self.question_map[failure["id"]]
            diag = self.diagnoser.diagnose(
                question_id=failure["id"],
                question=failure["question"],
                response=failure["response"],
                expected=q["expected"],
                score=failure["scores"]["overall"],
                reasoning=failure["reasoning"],
            )
            diagnoses.append(diag)
            print(f"  Q{failure['id']:02d} root cause : {diag.root_cause}")
            print(f"       fix applied: {diag.fix_suggestion}")

        # 4. Build combined prompt patch from all diagnoses
        patches = [d.prompt_patch for d in diagnoses if d.prompt_patch]
        seen: set = set()
        unique_lines: list = []
        for patch in patches:
            for line in patch.splitlines():
                line = line.strip()
                if line and line not in seen:
                    seen.add(line)
                    unique_lines.append(line)
        combined_patch = "\n".join(unique_lines)
        print(f"\n[STEP 2] Combined prompt patch ({len(patches)} patches):")
        preview = combined_patch[:200] + ("..." if len(combined_patch) > 200 else "")
        print(f"  {preview}")

        # 5. Re-run conversation chains up to each failing question
        # Each chain replays all questions from Q1 up to the failing Q so the
        # agent accumulates the same memory context as the original eval run.
        print(f"\n[STEP 3] Re-running conversation chains with patched agent...")

        fix_scores: Dict[int, Dict] = {}

        for failure in top_failures:
            fail_qid = failure["id"]
            print(f"\n  Replaying Q1→Q{fail_qid:02d} with patch...")

            agent = PatchedMemoryAgent(
                user_id=f"fix_run_q{fail_qid}",
                prompt_patch=combined_patch,
            )
            agent.mm.forget()

            last_response = ""
            for q in TEST_QUESTIONS:
                if q["id"] > fail_qid:
                    break
                resp = agent.chat(q["question"])
                if q["id"] == fail_qid:
                    last_response = resp

            q_data = self.question_map[fail_qid]
            new_score = self.judge.score(
                question_id=fail_qid,
                question=failure["question"],
                response=last_response,
                expected=q_data["expected"],
            )

            old = failure["scores"]["overall"]
            improvement = round(new_score.overall - old, 2)

            fix_scores[fail_qid] = {
                "question": failure["question"],
                "old_score": old,
                "new_score": new_score.overall,
                "improvement": improvement,
                "old_response": failure["response"],
                "new_response": last_response,
                "reasoning": new_score.reasoning,
            }

            arrow = "↑" if improvement > 0 else ("↓" if improvement < 0 else "→")
            print(f"    Q{fail_qid:02d}: {old} → {new_score.overall} ({arrow}{improvement:+.2f})")

        self._print_report(eval_data, diagnoses, combined_patch, fix_scores)

    def _print_report(
        self,
        eval_data: dict,
        diagnoses: List[Diagnosis],
        combined_patch: str,
        fix_scores: Dict[int, Dict],
    ):
        diag_map = {d.question_id: d for d in diagnoses}
        improved = sum(1 for v in fix_scores.values() if v["improvement"] > 0)
        total_delta = sum(v["improvement"] for v in fix_scores.values())

        print(f"\n{'='*60}")
        print("FIX REPORT")
        print(f"{'='*60}")
        print(f"Questions improved : {improved}/{len(fix_scores)}")
        print(f"Net delta          : {total_delta:+.2f} total score points")
        print()

        for qid, data in fix_scores.items():
            d = diag_map.get(qid)
            arrow = "↑" if data["improvement"] > 0 else ("↓" if data["improvement"] < 0 else "→")
            print(f"Q{qid:02d}: {data['old_score']} → {data['new_score']} ({arrow}{data['improvement']:+.2f})")
            if d:
                print(f"     Root cause  : {d.root_cause}")
                print(f"     Fix applied : {d.fix_suggestion}")
            print()

        print(f"Prompt patch applied:")
        for line in combined_patch.splitlines():
            print(f"  {line}")

        output = {
            "original_overall": eval_data["overall_score"],
            "prompt_patch": combined_patch,
            "diagnoses": [
                {
                    "question_id": d.question_id,
                    "root_cause": d.root_cause,
                    "fix_suggestion": d.fix_suggestion,
                    "prompt_patch": d.prompt_patch,
                }
                for d in diagnoses
            ],
            "fix_scores": {
                str(k): v for k, v in fix_scores.items()
            },
            "summary": {
                "questions_improved": improved,
                "total_improvement": round(total_delta, 2),
            },
        }

        with open(FIX_RESULTS_PATH, "w") as f:
            json.dump(output, f, indent=2)
        print(f"\nFull fix results saved to fix_results.json")


if __name__ == "__main__":
    harness = FixHarness()
    harness.run()
