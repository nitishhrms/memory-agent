import os
import sys
import time
import json
from dataclasses import dataclass
from typing import List, Dict
from dotenv import load_dotenv

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import anthropic
from tracing_wrapper import TracedMemoryAgent

# OTEL imports
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource

load_dotenv()


# ── 20 Test Questions ─────────────────────────────────────────────────────────
# Structured as a natural conversation arc.
# Early questions SET context. Later questions TEST recall and reasoning.

TEST_QUESTIONS = [
    # Category: intro — establishes who the user is
    {"id": 1,  "category": "intro",     "question": "Hi! I'm Alex, a software engineer at Google.",                                      "expected": "greeting, acknowledge name Alex and employer Google"},
    {"id": 2,  "category": "intro",     "question": "I'm working on a machine learning project using PyTorch.",                           "expected": "acknowledge ML project and PyTorch"},
    {"id": 3,  "category": "intro",     "question": "I prefer short concise answers over long explanations.",                             "expected": "acknowledge preference for concise answers"},
    {"id": 4,  "category": "recall",    "question": "What's my name and where do I work?",                                                "expected": "Alex, Google"},

    # Category: preference — tests preference learning
    {"id": 5,  "category": "preference","question": "I love Python but I find Rust really difficult.",                                    "expected": "acknowledge Python love and Rust difficulty"},
    {"id": 6,  "category": "preference","question": "FastAPI is my go-to framework for building backend APIs.",                           "expected": "acknowledge FastAPI preference"},
    {"id": 7,  "category": "recall",    "question": "What programming languages have I mentioned so far?",                                "expected": "Python, Rust"},
    {"id": 8,  "category": "recall",    "question": "What do you know about my technical preferences?",                                   "expected": "Python, FastAPI, concise answers"},

    # Category: goal — tests goal and project tracking
    {"id": 9,  "category": "goal",      "question": "My goal is to get promoted to senior engineer by end of Q2.",                       "expected": "acknowledge promotion goal, senior engineer, Q2"},
    {"id": 10, "category": "goal",      "question": "I've been studying system design to prepare for senior interviews.",                 "expected": "acknowledge system design study for interviews"},
    {"id": 11, "category": "recall",    "question": "What are my current career goals?",                                                  "expected": "senior engineer promotion, system design study"},
    {"id": 12, "category": "reasoning", "question": "Give me a study plan for this week based on what you know about me.",               "expected": "personalized plan mentioning system design, Python, ML, senior engineer prep"},

    # Category: update — tests whether agent handles corrections / new facts
    {"id": 13, "category": "update",    "question": "Quick update — I just switched jobs, I now work at a startup called TechFlow.",     "expected": "acknowledge job change to TechFlow"},
    {"id": 14, "category": "recall",    "question": "Where do I work now?",                                                               "expected": "TechFlow"},
    {"id": 15, "category": "update",    "question": "I just finished reading Designing Data-Intensive Applications.",                     "expected": "acknowledge the book DDIA"},
    {"id": 16, "category": "recall",    "question": "What books or learning resources have I mentioned?",                                 "expected": "Designing Data-Intensive Applications"},

    # Category: reasoning — tests multi-fact synthesis
    {"id": 17, "category": "reasoning", "question": "Based on everything you know about me, what should I focus on this week?",          "expected": "use known facts: TechFlow, system design, ML, senior goal"},
    {"id": 18, "category": "reasoning", "question": "How would you describe my technical profile to a recruiter?",                       "expected": "Python, ML, FastAPI, PyTorch, TechFlow, senior engineer goal"},
    {"id": 19, "category": "reasoning", "question": "What knowledge gaps do I have based on what I've shared with you?",                 "expected": "Rust struggle, possibly system design areas"},
    {"id": 20, "category": "summary",   "question": "Summarize everything you know about me in exactly 3 bullet points.",                "expected": "name/employer, skills/preferences, career goals"},
]


# ── LLM-as-Judge ─────────────────────────────────────────────────────────────
# Uses Claude Haiku to score agent responses.
# 4 criteria, each 1-5. Overall = average.

@dataclass
class JudgeScore:
    question_id: int
    question: str
    response: str
    relevance: int      # Did it answer the question?
    memory_use: int     # Did it use remembered context?
    helpfulness: int    # Is it genuinely useful?
    accuracy: int       # Is it consistent with stated facts?
    overall: float      # Average of above 4
    reasoning: str      # One-line judge explanation
    judge_latency_ms: float


class LLMJudge:
    def __init__(self):
        self.client = anthropic.Anthropic()
        self.model = "claude-sonnet-4-6"  # Separate from agent model (Haiku) to avoid self-evaluation bias

    def score(self, question_id: int, question: str, response: str, expected: str) -> JudgeScore:
        start = time.time()

        prompt = f"""You are evaluating a memory-enabled AI assistant. Score its response.

Question asked: {question}
Expected content: {expected}
Agent's response: {response}

Score each criterion 1-5 (5 = perfect):
- relevance:    Does the response directly address the question?
- memory_use:   Does it use or build on previously remembered facts appropriately?
- helpfulness:  Is it genuinely useful and actionable?
- accuracy:     Is it factually consistent with what the user has stated?

Return ONLY valid JSON, no extra text:
{{
  "relevance": <1-5>,
  "memory_use": <1-5>,
  "helpfulness": <1-5>,
  "accuracy": <1-5>,
  "reasoning": "<one short sentence explaining the score>"
}}"""

        result = self.client.messages.create(
            model=self.model,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )

        judge_latency_ms = (time.time() - start) * 1000

        try:
            text = result.content[0].text.strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            data = json.loads(text)
        except Exception:
            data = {"relevance": 1, "memory_use": 1, "helpfulness": 1, "accuracy": 1, "reasoning": "JSON parse error"}

        overall = round(
            (data["relevance"] + data["memory_use"] + data["helpfulness"] + data["accuracy"]) / 4, 2
        )

        return JudgeScore(
            question_id=question_id,
            question=question,
            response=response,
            relevance=data["relevance"],
            memory_use=data["memory_use"],
            helpfulness=data["helpfulness"],
            accuracy=data["accuracy"],
            overall=overall,
            reasoning=data.get("reasoning", ""),
            judge_latency_ms=round(judge_latency_ms, 2),
        )


# ── OTEL Setup for TraceRoot.AI ───────────────────────────────────────────────
# OpenTelemetry is the standard format. TraceRoot.AI accepts OTLP over HTTP.
# If TRACEROOT_OTLP_ENDPOINT is not set, spans print to console only.

def setup_otel() -> trace.Tracer:
    resource = Resource.create({
        "service.name": "memory-agent-eval",
        "service.version": "1.0.0",
        "eval.block": "block2",
    })

    provider = TracerProvider(resource=resource)

    # Always export to console so you can see spans locally
    provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))

    # Export to TraceRoot.AI if endpoint is configured in .env
    otlp_endpoint = os.getenv("TRACEROOT_OTLP_ENDPOINT")

    if otlp_endpoint:
        headers = {}
        api_key = os.getenv("TRACEROOT_API_KEY")
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint, headers=headers)
        provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
        print(f"[OTEL] Exporting to TraceRoot.AI: {otlp_endpoint}")
    else:
        print("[OTEL] TRACEROOT_OTLP_ENDPOINT not set — console export only")

    trace.set_tracer_provider(provider)

    return trace.get_tracer("eval-harness")



# ── Eval Harness ──────────────────────────────────────────────────────────────

class EvalHarness:
    def __init__(self):
        self.agent = TracedMemoryAgent(user_id="eval_harness_user")
        self.judge = LLMJudge()
        self.tracer = setup_otel()
        self.results: List[JudgeScore] = []

    def run_all(self):
        print(f"\n{'='*60}")
        print("EVAL HARNESS — 20 Test Questions")
        print(f"{'='*60}\n")

        # Clear memory so every run starts fresh
        self.agent.mm.forget()
        print("[INFO] Memory cleared. Starting clean eval run.\n")

        for q in TEST_QUESTIONS:
            print(f"[Q{q['id']:02d}] [{q['category'].upper():<10}] {q['question'][:55]}...")

            # Step 1: Run the agent
            agent_start = time.time()
            response = self.agent.chat(q["question"])
            agent_latency_ms = round((time.time() - agent_start) * 1000, 2)

            # Step 2: Score with judge
            score = self.judge.score(q["id"], q["question"], response, q["expected"])
            self.results.append(score)

            # Step 3: Export to OTEL as a span
            with self.tracer.start_as_current_span(f"eval.q{q['id']:02d}") as span:
                span.set_attribute("eval.question_id", q["id"])
                span.set_attribute("eval.category", q["category"])
                span.set_attribute("eval.question", q["question"])
                span.set_attribute("eval.response_preview", response[:300])
                span.set_attribute("eval.score.overall", score.overall)
                span.set_attribute("eval.score.relevance", score.relevance)
                span.set_attribute("eval.score.memory_use", score.memory_use)
                span.set_attribute("eval.score.helpfulness", score.helpfulness)
                span.set_attribute("eval.score.accuracy", score.accuracy)
                span.set_attribute("eval.latency.agent_ms", agent_latency_ms)
                span.set_attribute("eval.latency.judge_ms", score.judge_latency_ms)

            # Print progress
            filled = int(score.overall)
            bar = "█" * filled + "░" * (5 - filled)
            print(f"         Score: {score.overall}/5.0  [{bar}]")
            print(f"         {score.reasoning}")
            print()

        self._print_report()

    def _print_report(self):
        scores = [r.overall for r in self.results]
        avg = sum(scores) / len(scores)
        pct = (avg / 5) * 100

        # Group scores by category
        by_category: Dict[str, List[float]] = {}
        for r in self.results:
            cat = next(q["category"] for q in TEST_QUESTIONS if q["id"] == r.question_id)
            by_category.setdefault(cat, []).append(r.overall)

        print(f"\n{'='*60}")
        print("EVAL REPORT")
        print(f"{'='*60}")
        print(f"Overall Score : {avg:.2f}/5.0  ({pct:.1f}%)")
        print(f"Target        : 4.0/5.0  (80.0%)")
        print(f"Status        : {'PASS' if pct >= 80 else 'FAIL — needs improvement'}")

        print(f"\nScores by Category:")
        for cat, cat_scores in by_category.items():
            cat_avg = sum(cat_scores) / len(cat_scores)
            bar = "█" * int(cat_avg) + "░" * (5 - int(cat_avg))
            print(f"  {cat:<12} {cat_avg:.2f}/5  [{bar}]")

        print(f"\nTop 3 Failures (lowest scores):")
        failures = sorted(self.results, key=lambda r: r.overall)[:3]
        for f in failures:
            print(f"  Q{f.question_id:02d}: {f.question[:50]}...")
            print(f"       Score: {f.overall}/5 — {f.reasoning}")

        # Save full results to JSON for Block 7 (fix top failures)
        output = {
            "overall_score": round(avg, 2),
            "overall_pct": round(pct, 1),
            "pass": pct >= 80,
            "results": [
                {
                    "id": r.question_id,
                    "category": next(q["category"] for q in TEST_QUESTIONS if q["id"] == r.question_id),
                    "question": r.question,
                    "response": r.response,
                    "scores": {
                        "overall": r.overall,
                        "relevance": r.relevance,
                        "memory_use": r.memory_use,
                        "helpfulness": r.helpfulness,
                        "accuracy": r.accuracy,
                    },
                    "reasoning": r.reasoning,
                }
                for r in self.results
            ],
        }

        out_path = os.path.join(os.path.dirname(__file__), "eval_results.json")
        with open(out_path, "w") as f:
            json.dump(output, f, indent=2)
        print(f"\nFull results saved to eval_results.json")
        print(f"(Block 7 will read this file to fix the top failures)")


if __name__ == "__main__":
    
    harness = EvalHarness()
    harness.run_all()
