"""
mem0_agent.py — General-purpose memory agent (mirrors what Mem0 does internally).

Shows the full 3-layer memory cycle:
  1. Retrieve — in-context + episodic + semantic
  2. Build prompt with memory context
  3. Call Claude
  4. Auto-extract facts → save to all 3 layers
"""

import os
import json
from dotenv import load_dotenv
from memory_manager import MemoryManager
import anthropic

load_dotenv()

claude = anthropic.Anthropic()

SYSTEM_PROMPT = """You are a helpful personal AI assistant with persistent memory.
You remember what users share with you and reference it naturally across sessions.
Be warm, concise, and genuinely useful."""


def extract_facts(query: str, response: str) -> list[str]:
    """Use Claude to auto-extract key user facts — this is what Mem0 does internally."""
    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=300,
        system=(
            "Extract key facts about the user from this conversation. "
            "Return ONLY a JSON array of short fact strings. "
            "Only extract meaningful, lasting facts — skip greetings and temporary questions. "
            'Example: ["user is learning Python", "user prefers dark mode", "user works at Google"]'
        ),
        messages=[{
            "role": "user",
            "content": f"User said: {query}\nAssistant replied: {response}"
        }],
    )
    try:
        text = result.content[0].text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        return json.loads(text)
    except Exception:
        return []


def chat(mm: MemoryManager, user_message: str) -> tuple[str, list[str]]:
    # 1. Retrieve all 3 layers of memory
    memories = mm.retrieve(user_message)

    # 2. Build memory context for Claude
    memory_parts = []

    if memories["episodic"]:
        past = memories["episodic"][:3]
        lines = [f"  - [{e['timestamp'][:10]}] {e['query']}" for e in past]
        memory_parts.append("Past interactions:\n" + "\n".join(lines))

    if memories["semantic"]:
        facts = [m["text"] for m in memories["semantic"]]
        memory_parts.append("Known facts about user:\n" + "\n".join(f"  - {f}" for f in facts))

    system = SYSTEM_PROMPT
    if memory_parts:
        system += "\n\nUser memory:\n" + "\n\n".join(memory_parts)

    # 3. Build messages (in-context window + current message)
    messages = memories["in_context"] + [{"role": "user", "content": user_message}]

    # 4. Call Claude
    response = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=400,
        system=system,
        messages=messages,
    )
    reply = response.content[0].text

    # 5. Auto-extract facts and save to all 3 memory layers
    facts = extract_facts(user_message, reply)
    mm.add(query=user_message, response=reply, key_facts=facts)

    return reply, facts


if __name__ == "__main__":
    user_id = "demo_user"

    print("=" * 60)
    print("SESSION 1 — First conversation")
    print("=" * 60)

    mm = MemoryManager(user_id=user_id)

    session1 = [
        "Hi! I'm Anush, a CS student at SJSU",
        "I'm learning agentic AI to build a startup portfolio",
        "I prefer Python over JavaScript for backend work",
    ]

    for msg in session1:
        print(f"\nUser: {msg}")
        reply, facts = chat(mm, msg)
        print(f"Agent: {reply}")
        print(f"[Facts extracted: {facts}]")

    print("\n" + "=" * 60)
    print("SESSION 2 — New session (in-context reset, episodic+semantic persist)")
    print("=" * 60)

    mm2 = MemoryManager(user_id=user_id)   # fresh in-context, memory from DB

    session2 = [
        "Hey, what do you know about me?",
        "What am I currently working on?",
        "Give me a study plan based on what you know about my goals",
    ]

    for msg in session2:
        print(f"\nUser: {msg}")
        reply, facts = chat(mm2, msg)
        print(f"Agent: {reply}")
        print(f"[Facts extracted: {facts}]")

    print("\n" + "=" * 60)
    print("MEMORY SUMMARY")
    print("=" * 60)
    print(mm2.summarize())
