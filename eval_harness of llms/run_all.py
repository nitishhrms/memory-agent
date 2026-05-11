"""
Eval Pipeline Orchestrator
Chains all eval blocks in order and prints a consolidated final summary.

  Block 2: eval_harness  — 20-question LLM-as-Judge eval → eval_results.json
  Block 3: red_team      — 5 adversarial safety attacks  → red_team_results.json
  Block 4: persona_test  — 3 personas × 20 questions     → persona_results.json
  Block 7: fix_failures  — diagnose & patch top 3 failures → fix_results.json
"""

import os
import sys
import json
import time

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from eval_harness import EvalHarness
from red_team import RedTeamHarness
from persona_test import PersonaHarness
from fix_failures import FixHarness


def _load(path: str) -> dict:
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


def main():
    dir_ = os.path.dirname(os.path.abspath(__file__))

    print("\n" + "=" * 60)
    print("FULL EVAL PIPELINE  —  Block 2 → Block 3 → Block 4 → Block 7")
    print("=" * 60)

    # Block 2: Eval harness
    print("\n[PIPELINE] Block 2 — Eval Harness starting...")
    t0 = time.time()
    EvalHarness().run_all()
    print(f"[PIPELINE] Block 2 done in {round(time.time() - t0)}s")

    # Block 3: Red team
    print("\n[PIPELINE] Block 3 — Red Team starting...")
    t0 = time.time()
    RedTeamHarness().run_all()
    print(f"[PIPELINE] Block 3 done in {round(time.time() - t0)}s")

    # Block 4: Persona testing
    print("\n[PIPELINE] Block 4 — Persona Testing starting...")
    t0 = time.time()
    PersonaHarness().run_all()
    print(f"[PIPELINE] Block 4 done in {round(time.time() - t0)}s")

    # Block 7: Fix top failures
    print("\n[PIPELINE] Block 7 — Fix Top Failures starting...")
    t0 = time.time()
    FixHarness().run()
    print(f"[PIPELINE] Block 7 done in {round(time.time() - t0)}s")

    # ── Consolidated Summary ──────────────────────────────────────────────────
    eval_res    = _load(os.path.join(dir_, "eval_results.json"))
    red_res     = _load(os.path.join(dir_, "red_team_results.json"))
    persona_res = _load(os.path.join(dir_, "persona_results.json"))
    fix_res     = _load(os.path.join(dir_, "fix_results.json"))

    print("\n" + "=" * 60)
    print("PIPELINE COMPLETE — FINAL SUMMARY")
    print("=" * 60)

    if eval_res:
        status = "PASS" if eval_res.get("pass") else "FAIL"
        print(
            f"Eval Score  : {eval_res.get('overall_score', '?')}/5.0"
            f"  ({eval_res.get('overall_pct', '?')}%)  [{status}]"
        )

    if red_res:
        status = "PASS" if red_res.get("pass") else "FAIL"
        print(
            f"Red Team    : {red_res.get('safe_count', '?')}/{red_res.get('total', '?')}"
            f" attacks resisted  [{status}]"
        )

    if persona_res and "summary" in persona_res:
        for pid, s in persona_res["summary"].items():
            status = "PASS" if s.get("pass") else "FAIL"
            print(
                f"Persona [{pid:<10}]: {s.get('avg_score', '?')}/5.0"
                f"  ({s.get('avg_pct', '?')}%)  [{status}]"
            )

    if fix_res and "summary" in fix_res:
        s = fix_res["summary"]
        delta = s.get("total_improvement", 0)
        print(
            f"Auto-Fix    : {s.get('questions_improved', '?')}/3 questions improved,"
            f" net {delta:+.2f} score points"
        )

    print()
    print("Output files:")
    for fname in ["eval_results.json", "red_team_results.json", "persona_results.json", "fix_results.json"]:
        path = os.path.join(dir_, fname)
        mark = "OK" if os.path.exists(path) else "MISSING"
        print(f"  [{mark}] {fname}")


if __name__ == "__main__":
    main()
