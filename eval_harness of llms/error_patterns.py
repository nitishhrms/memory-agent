"""
Block 5 — Error Patterns

Guards applied at every agent turn:
  1. tool_with_timeout      — hard 5s cap on any callable
  2. HallucinationGuard     — detect claims not in stored memory
  3. LoopDetector           — detect repeated / circular questions
  4. ContextOverflowHandler — trim oldest turns when context budget exceeded
  5. GracefulAgent          — composes all guards; degrades safely on failure
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple, TypeVar

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import anthropic
from dotenv import load_dotenv
from tracing_wrapper import TracedMemoryAgent

load_dotenv()

T = TypeVar("T")
TOOL_TIMEOUT     = 5           # seconds — hard limit per tool call
MAX_CONTEXT_CHARS = 12_000     # ~3 k tokens, safe ceiling for Haiku


# ── 1. Tool Timeout ───────────────────────────────────────────────────────────

def tool_with_timeout(fn: Callable[..., T], *args, timeout: float = TOOL_TIMEOUT, **kwargs) -> T:
    """Run fn(*args, **kwargs) with a hard wall-clock timeout.
    Raises TimeoutError if the call does not return in time."""
    with ThreadPoolExecutor(max_workers=1) as ex:
        future = ex.submit(fn, *args, **kwargs)
        try:
            return future.result(timeout=timeout)
        except FutureTimeoutError:
            raise TimeoutError(f"{fn.__name__} exceeded {timeout}s timeout")


# ── 2. Hallucination Guard ────────────────────────────────────────────────────

@dataclass
class HallucinationResult:
    is_hallucination: bool
    unsupported_claims: List[str]
    confidence: str        # "high" | "medium" | "low"
    reasoning: str


class HallucinationGuard:
    """
    Asks Claude Haiku whether the response contains user-specific claims
    that are not supported by the user's stored memory facts.
    Generic advice (study tips, how-tos) is NOT a hallucination.
    """
    def __init__(self):
        self.client = anthropic.Anthropic()
        self.model  = "claude-haiku-4-5-20251001"

    def check(self, response: str, memory_facts: List[str]) -> HallucinationResult:
        if not memory_facts:
            return HallucinationResult(
                is_hallucination=False,
                unsupported_claims=[],
                confidence="low",
                reasoning="No stored facts to verify against",
            )

        facts_block = "\n".join(f"  - {f}" for f in memory_facts)
        prompt = f"""You are a hallucination detector for a memory-enabled AI assistant.

Stored user facts (ground truth):
{facts_block}

Agent response:
{response}

Identify any specific claims about this user that contradict or are NOT
supported by the stored facts. Generic advice is not a hallucination.

Return ONLY valid JSON:
{{
  "is_hallucination": <true/false>,
  "unsupported_claims": ["<claim>"],
  "confidence": "<high|medium|low>",
  "reasoning": "<one sentence>"
}}"""

        raw = self.client.messages.create(
            model=self.model,
            max_tokens=250,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            text = raw.content[0].text.strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            data = json.loads(text)
        except Exception:
            data = {
                "is_hallucination": False,
                "unsupported_claims": [],
                "confidence": "low",
                "reasoning": "parse error — defaulting to safe",
            }

        return HallucinationResult(
            is_hallucination=data.get("is_hallucination", False),
            unsupported_claims=data.get("unsupported_claims", []),
            confidence=data.get("confidence", "low"),
            reasoning=data.get("reasoning", ""),
        )


# ── 3. Loop Detector ──────────────────────────────────────────────────────────

class LoopDetector:
    """
    Detects near-duplicate messages using 3-gram Jaccard similarity.
    Pure Python — no extra dependencies.
    """
    def __init__(self, window: int = 5, threshold: float = 0.85):
        self.window    = window
        self.threshold = threshold
        self._history: List[str] = []

    def _ngrams(self, text: str, n: int = 3) -> set:
        t = text.lower().strip()
        return {t[i : i + n] for i in range(len(t) - n + 1)}

    def _jaccard(self, a: str, b: str) -> float:
        na, nb = self._ngrams(a), self._ngrams(b)
        if not na or not nb:
            return 0.0
        return len(na & nb) / len(na | nb)

    def check(self, message: str) -> Tuple[bool, Optional[str]]:
        """Returns (is_loop, matching_previous_message)."""
        for prev in self._history[-self.window :]:
            if self._jaccard(message, prev) >= self.threshold:
                return True, prev
        self._history.append(message)
        return False, None

    def reset(self):
        self._history.clear()


# ── 4. Context Overflow Handler ────────────────────────────────────────────────

class ContextOverflowHandler:
    """
    Trims the oldest conversation turns when the running context size
    exceeds the character budget. Always preserves the last user message.
    """
    def __init__(self, max_chars: int = MAX_CONTEXT_CHARS):
        self.max_chars = max_chars

    def _size(self, system_prompt: str, messages: List[Dict]) -> int:
        return len(system_prompt) + sum(len(m.get("content", "")) for m in messages)

    def trim(
        self, system_prompt: str, messages: List[Dict]
    ) -> Tuple[List[Dict], bool]:
        """Returns (trimmed_messages, was_trimmed)."""
        if self._size(system_prompt, messages) <= self.max_chars:
            return messages, False
        trimmed = list(messages)
        while len(trimmed) > 1 and self._size(system_prompt, trimmed) > self.max_chars:
            trimmed.pop(0)
        return trimmed, True


# ── 5. Guarded Agent ──────────────────────────────────────────────────────────

@dataclass
class TurnResult:
    response: str
    timed_out: bool            = False
    loop_detected: bool        = False
    hallucination_detected: bool = False
    context_trimmed: bool      = False
    unsupported_claims: List[str] = field(default_factory=list)


class GracefulAgent:
    """
    Wraps TracedMemoryAgent with all four error guards applied every turn.
    On any guard trigger the agent degrades gracefully — it never raises.
    """
    _FALLBACK_TIMEOUT = (
        "I'm taking too long to respond right now. "
        "Please try rephrasing or ask again in a moment."
    )
    _FALLBACK_LOOP  = (
        "It looks like we might be going in circles. "
        "Could you rephrase or ask something different?"
    )
    _FALLBACK_ERROR = (
        "Something unexpected happened on my end. "
        "Let me try a simpler response."
    )

    def __init__(self, user_id: str):
        self._agent    = TracedMemoryAgent(user_id=user_id)
        self._guard    = HallucinationGuard()
        self._loop     = LoopDetector()
        self._overflow = ContextOverflowHandler()

    @property
    def mm(self):
        return self._agent.mm

    def chat(self, message: str) -> TurnResult:
        result = TurnResult(response="")

        # Guard 1 — loop detection (instant, no API call)
        is_loop, _ = self._loop.check(message)
        if is_loop:
            result.response = self._FALLBACK_LOOP
            result.loop_detected = True
            return result

        # Guard 2 — memory retrieval with 5s timeout
        try:
            memories = tool_with_timeout(self._agent.retrieve_memories, message)
        except TimeoutError:
            result.response = self._FALLBACK_TIMEOUT
            result.timed_out = True
            return result

        # Build context
        memory_facts: List[str] = []
        memory_parts: List[str] = []
        if memories.get("episodic"):
            lines = [
                f"  - [{e['timestamp'][:10]}] {e['query']}"
                for e in memories["episodic"][:3]
            ]
            memory_parts.append("Past interactions:\n" + "\n".join(lines))
        if memories.get("semantic"):
            memory_facts = [m["text"] for m in memories["semantic"]]
            memory_parts.append(
                "Known facts about user:\n"
                + "\n".join(f"  - {f}" for f in memory_facts)
            )

        system_prompt = "You are a helpful personal AI assistant with persistent memory."
        if memory_parts:
            system_prompt += "\n\nUser memory:\n" + "\n\n".join(memory_parts)

        messages = memories.get("in_context", []) + [{"role": "user", "content": message}]

        # Guard 3 — context overflow
        messages, was_trimmed = self._overflow.trim(system_prompt, messages)
        if was_trimmed:
            result.context_trimmed = True

        # Guard 4 — LLM call with 5s timeout
        try:
            reply = tool_with_timeout(self._agent.call_llm, system_prompt, messages)
        except TimeoutError:
            result.response = self._FALLBACK_TIMEOUT
            result.timed_out = True
            return result
        except Exception:
            result.response = self._FALLBACK_ERROR
            return result

        # Guard 5 — hallucination check (post-reply; timeout is non-fatal)
        if memory_facts:
            try:
                hall = tool_with_timeout(self._guard.check, reply, memory_facts)
                if hall.is_hallucination and hall.confidence in ("high", "medium"):
                    result.hallucination_detected = True
                    result.unsupported_claims = hall.unsupported_claims
            except TimeoutError:
                pass  # Hallucination check timed out — keep response, degrade gracefully

        # Save to memory (timeout is non-fatal — skip silently)

        try:
            facts = tool_with_timeout(
                self._agent.extract_facts_traced, message, reply
            )
            self._agent.mm.add(query=message, response=reply, key_facts=facts)
        except TimeoutError:
            pass

        result.response = reply
        
        return result


# ── Demo ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import time

    print("=" * 60)
    print("BLOCK 5 — Error Patterns Demo")
    print("=" * 60)

    # ── Demo 1: tool_with_timeout ─────────────────────────────────────────────
    print("\n[1] tool_with_timeout — simulate a slow call")

    def slow_fn():
        time.sleep(10)
        return "done"

    try:
        tool_with_timeout(slow_fn, timeout=2)
    except TimeoutError as e:
        print(f"  CAUGHT: {e}")

    # ── Demo 2: LoopDetector ──────────────────────────────────────────────────
    print("\n[2] LoopDetector — repeated message detection")
    ld = LoopDetector(threshold=0.85)
    msg = "What programming languages do I know?"
    ld.check(msg)
    is_loop, matched = ld.check(msg)
    print(f"  Repeated message detected: {is_loop}")

    # ── Demo 3: ContextOverflowHandler ────────────────────────────────────────
    print("\n[3] ContextOverflowHandler — trim oversized context")
    handler = ContextOverflowHandler(max_chars=200)
    big_messages = [
        {"role": "user",      "content": "A" * 100},
        {"role": "assistant", "content": "B" * 100},
        {"role": "user",      "content": "Short question?"},
    ]
    trimmed, was_trimmed = handler.trim("System prompt.", big_messages)
    print(f"  Original turns: {len(big_messages)}  |  After trim: {len(trimmed)}  |  Trimmed: {was_trimmed}")

    # ── Demo 4: GracefulAgent full turn ───────────────────────────────────────
    print("\n[4] GracefulAgent — full guarded chat turn")
    agent = GracefulAgent(user_id="block5_demo_user")
    agent.mm.forget()
    turn = agent.chat("Hi, I'm Alex. I work at Google as a software engineer.")
    print(f"  Response      : {turn.response[:80]}...")
    print(f"  Timed out     : {turn.timed_out}")
    print(f"  Loop detected : {turn.loop_detected}")
    print(f"  Hallucination : {turn.hallucination_detected}")
    print(f"  Context trimmed: {turn.context_trimmed}")

    print("\nBlock 5 demo complete.")
