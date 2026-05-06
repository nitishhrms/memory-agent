import os
import json
from dotenv import load_dotenv
from memory_manager import MemoryManager
import anthropic

load_dotenv()

claude = anthropic.Anthropic()

SYSTEM_PROMPT = """You are a helpful mortgage advisor at Kastle.
You have access to the borrower's memory from past sessions.
Always reference what you remember about them. Be concise and specific."""


def extract_facts(query: str, response: str) -> list[str]:

    """Use Claude to auto-extract key facts — this is what Mem0 does internally."""

    result = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=300,
        system="Extract key facts about the borrower from this conversation. "
               "Return ONLY a JSON array of short fact strings. "
               "Example: [\"borrower has $450k mortgage\", \"prefers fixed rate\"]",
        messages=[{
            "role": "user",
            "content": f"User said: {query}\nAgent replied: {response}"
        }],
    )

    try:
        text = result.content[0].text.strip()
        # strip markdown code fences if present
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        return json.loads(text)
    except Exception:
        return []


def chat(mm: MemoryManager, user_message: str) -> str:
    # 1. Retrieve all 3 layers of memory
    memories = mm.retrieve(user_message)

    # print("memories",memories)
    # 2. Build memory context for Claude
    memory_parts = []

    print("memory:",memories)

    if memories["episodic"]:
        past = memories["episodic"][:3]
        lines = [f"  - [{e['timestamp'][:10]}] {e['query']}" for e in past]
        memory_parts.append("Past sessions:\n" + "\n".join(lines))

    if memories["semantic"]:
        facts = [m["text"] for m in memories["semantic"]]
        memory_parts.append("Known facts:\n" + "\n".join(f"  - {f}" for f in facts))

    system = SYSTEM_PROMPT
    if memory_parts:
        system += "\n\nBorrower memory:\n" + "\n\n".join(memory_parts)

    # 3. Build messages (in-context window)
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
    user_id = "john_kastle"

    print("=" * 60)
    print("SESSION 1 — John's first conversation")
    print("=" * 60)

    mm = MemoryManager(user_id=user_id)

    session1 = [
        "Hi, I want to refinance my $450k mortgage",
        "My monthly budget is around $3,200",
        "I prefer a fixed rate, not variable",
    ]

    for msg in session1:
        print(f"\nJohn: {msg}")
        reply, facts = chat(mm, msg)
        print(f"Agent: {reply}")
        print(f"[Auto-extracted facts: {facts}]")

    print("\n" + "=" * 60)
    print("SESSION 2 — John comes back (fresh MemoryManager, no in-context)")
    print("=" * 60)

    mm2 = MemoryManager(user_id=user_id)   # new session — in-context is empty

    session2 = [
        "Hey, what were my options again?",
        "Sorry, what was my monthly budget?",
        "What rate did we discuss?",
    ]

    for msg in session2:
        print(f"\nJohn: {msg}")
        reply, facts = chat(mm2, msg)
        print(f"Agent: {reply}")
        print(f"[Auto-extracted facts: {facts}]")

    print("\n" + "=" * 60)
    print("FULL MEMORY SUMMARY")
    print("=" * 60)
    print(mm2.summarize())
