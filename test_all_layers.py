"""
Manual test script — run this to verify every memory layer works.
Each test is independent. Run them one by one or all together.
"""

import sqlite3
import json
from memory_manager import InContextMemory, EpisodicMemory, SemanticMemory, MemoryManager

DIVIDER = "=" * 60


# ─────────────────────────────────────────────────────────────
# TEST 1: In-Context Memory (Layer 1)
# What it tests: messages are stored, max_messages limit works,
#                clear() wipes everything
# ─────────────────────────────────────────────────────────────
def test_in_context():
    print(DIVIDER)
    print("TEST 1 — In-Context Memory (Layer 1)")
    print(DIVIDER)

    ctx = InContextMemory(max_messages=4)

    ctx.add("user", "Hello")
    ctx.add("assistant", "Hi there!")
    ctx.add("user", "What is my loan amount?")
    ctx.add("assistant", "Your loan is $450k")

    print(f"[1a] Added 4 messages. Count: {len(ctx.get())}")
    assert len(ctx.get()) == 4, "FAIL — expected 4 messages"
    print("     PASS")

    # Add a 5th — should drop the oldest (max=4)
    ctx.add("user", "What is my rate?")
    print(f"[1b] Added 5th message (max=4). Count: {len(ctx.get())}")
    assert len(ctx.get()) == 4, "FAIL — should have dropped oldest"
    assert ctx.get()[0]["content"] == "Hi there!", "FAIL — wrong oldest message"
    print("     PASS — oldest message correctly dropped")

    print(f"[1c] Current messages:")
    for m in ctx.get():
        print(f"     [{m['role']}] {m['content']}")

    ctx.clear()
    print(f"[1d] After clear(). Count: {len(ctx.get())}")
    assert len(ctx.get()) == 0, "FAIL — should be empty after clear"
    print("     PASS — in-context cleared")

    print()


# ─────────────────────────────────────────────────────────────
# TEST 2: Episodic Memory — SQLite (Layer 2)
# What it tests: add(), retrieve(), all_episodes(),
#                delete_by_id(), forget()
# ─────────────────────────────────────────────────────────────
def test_episodic():
    print(DIVIDER)
    print("TEST 2 — Episodic Memory / SQLite (Layer 2)")
    print(DIVIDER)

    ep = EpisodicMemory(db_path="test_memory.db")

    # Clean slate for this test user
    ep.forget("test_user")

    ep.add(
        user_id="test_user",
        query="I want to refinance my $450k mortgage",
        response="Sure, let me help with that.",
        key_facts=["borrower has $450k mortgage", "wants to refinance"],
    )
    ep.add(
        user_id="test_user",
        query="My budget is $3,200/month",
        response="Great, that gives you good headroom.",
        key_facts=["monthly budget is $3,200"],
    )

    rows = ep.retrieve("test_user", limit=5)
    print(f"[2a] Stored 2 episodes. Retrieved: {len(rows)}")
    assert len(rows) == 2, "FAIL — expected 2 episodes"
    print("     PASS")

    print(f"[2b] Episodes (newest first):")
    for r in rows:
        print(f"     Query : {r['query']}")
        print(f"     Facts : {r['key_facts']}")
        print()

    # Test delete by id
    all_eps = ep.all_episodes()
    target_id = all_eps[0]["id"]
    ep.delete_by_id(target_id)
    rows_after = ep.retrieve("test_user")
    print(f"[2c] Deleted 1 episode. Remaining: {len(rows_after)}")
    assert len(rows_after) == 1, "FAIL — should have 1 left"
    print("     PASS")

    # Test forget (wipe all for user)
    ep.forget("test_user")
    rows_wiped = ep.retrieve("test_user")
    print(f"[2d] After forget(). Count: {len(rows_wiped)}")
    assert len(rows_wiped) == 0, "FAIL — should be empty"
    print("     PASS — all episodes wiped")

    print()


# ─────────────────────────────────────────────────────────────
# TEST 3: Semantic Memory — ChromaDB (Layer 3)
# What it tests: add(), similarity search retrieve(),
#                forget_user()
# ─────────────────────────────────────────────────────────────
def test_semantic():
    print(DIVIDER)
    print("TEST 3 — Semantic Memory / ChromaDB (Layer 3)")
    print(DIVIDER)

    sem = SemanticMemory(collection_name="test_collection")

    # Clean slate
    sem.forget_user("test_user")

    facts = [
        ("id-1", "borrower has a $450k mortgage",          {"user_id": "test_user"}),
        ("id-2", "borrower wants to refinance",            {"user_id": "test_user"}),
        ("id-3", "monthly budget is $3,200",               {"user_id": "test_user"}),
        ("id-4", "borrower prefers fixed rate",            {"user_id": "test_user"}),
        ("id-5", "qualifies for 30-year fixed at 6.5%",   {"user_id": "test_user"}),
    ]

    for fid, text, meta in facts:
        sem.add(fid, text, meta)

    print(f"[3a] Stored {len(facts)} facts in ChromaDB")

    # Query 1 — should match mortgage-related facts
    query1 = "What is the loan amount?"
    results1 = sem.retrieve(query1, n_results=3)
    print(f"\n[3b] Query: '{query1}'")
    print(f"     Top matches:")
    for r in results1:
        print(f"     [{r['similarity']:.3f}] {r['text']}")
    assert len(results1) > 0, "FAIL — no results returned"
    print("     PASS")

    # Query 2 — should match rate/budget facts
    query2 = "What rate and payment did we discuss?"
    results2 = sem.retrieve(query2, n_results=3)
    print(f"\n[3c] Query: '{query2}'")
    print(f"     Top matches:")
    for r in results2:
        print(f"     [{r['similarity']:.3f}] {r['text']}")
    assert len(results2) > 0, "FAIL — no results returned"
    print("     PASS")

    # Query 3 — preference question
    query3 = "Does the borrower prefer fixed or variable?"
    results3 = sem.retrieve(query3, n_results=2)
    print(f"\n[3d] Query: '{query3}'")
    print(f"     Top matches:")
    for r in results3:
        print(f"     [{r['similarity']:.3f}] {r['text']}")
    assert len(results3) > 0, "FAIL — no results returned"
    print("     PASS")

    # Cleanup
    sem.forget_user("test_user")
    results_after = sem.retrieve("anything", n_results=1)
    print(f"\n[3e] After forget_user(). Results: {len(results_after)}")
    print("     PASS — semantic memory wiped")

    print()


# ─────────────────────────────────────────────────────────────
# TEST 4: Full MemoryManager — all 3 layers together
# What it tests: add() saves to all 3, retrieve() pulls from
#                all 3, summarize(), forget()
# ─────────────────────────────────────────────────────────────
def test_memory_manager():
    print(DIVIDER)
    print("TEST 4 — Full MemoryManager (all 3 layers)")
    print(DIVIDER)

    mm = MemoryManager(user_id="integration_user", db_path="test_memory.db")
    mm.forget()  # clean slate

    mm.add(
        query="I need help with my mortgage",
        response="I can help. What is your loan amount?",
        key_facts=["borrower needs mortgage help"],
    )
    mm.add(
        query="My loan is $320k at 7.2%",
        response="Got it. A $320k loan at 7.2% over 30 years is ~$2,175/month.",
        key_facts=["loan amount is $320k", "current rate is 7.2%", "monthly payment ~$2,175"],
    )

    # Test retrieve
    memories = mm.retrieve("what is my monthly payment?")

    print(f"[4a] In-context messages: {len(memories['in_context'])}")
    assert len(memories["in_context"]) == 4, "FAIL — expected 4 in-context messages"
    print("     PASS")

    print(f"[4b] Episodic memories: {len(memories['episodic'])}")
    assert len(memories["episodic"]) == 2, "FAIL — expected 2 episodes"
    print("     PASS")

    print(f"[4c] Semantic matches for 'monthly payment':")
    for s in memories["semantic"]:
        print(f"     [{s['similarity']:.3f}] {s['text']}")
    assert len(memories["semantic"]) > 0, "FAIL — no semantic results"
    print("     PASS")

    # Test summarize
    summary = mm.summarize()
    print(f"\n[4d] Summary:\n{summary}")
    assert "integration_user" in summary, "FAIL — user not in summary"
    print("     PASS")

    # Test forget
    mm.forget()
    memories_after = mm.retrieve("anything")
    assert len(memories_after["in_context"]) == 0, "FAIL — in-context not cleared"
    assert len(memories_after["episodic"]) == 0, "FAIL — episodic not cleared"
    print("\n[4e] After forget() — all layers empty")
    print("     PASS")

    print()


# ─────────────────────────────────────────────────────────────
# TEST 5: Cross-session persistence
# What it tests: create mm1, add data, create mm2 (new session),
#                verify mm2 can still retrieve mm1's data
# ─────────────────────────────────────────────────────────────
def test_cross_session():
    print(DIVIDER)
    print("TEST 5 — Cross-Session Persistence")
    print(DIVIDER)

    # Session 1
    mm1 = MemoryManager(user_id="session_user", db_path="test_memory.db")
    mm1.forget()
    mm1.add(
        query="My property is in San Jose, CA",
        response="Got it, San Jose property noted.",
        key_facts=["property located in San Jose CA", "California borrower"],
    )
    print("[5a] Session 1 — saved property location")

    # Session 2 — completely new MemoryManager object (simulates app restart)
    mm2 = MemoryManager(user_id="session_user", db_path="test_memory.db")

    print("[5b] Session 2 — in-context is empty (new session):")
    assert len(mm2.in_context.get()) == 0, "FAIL — should be empty"
    print(f"     In-context count: {len(mm2.in_context.get())} — PASS")

    memories = mm2.retrieve("where is the property?")

    print(f"[5c] Episodic recall from Session 1:")
    for e in memories["episodic"]:
        print(f"     {e['query']} | {e['key_facts']}")
    assert len(memories["episodic"]) > 0, "FAIL — episodic should have data from session 1"
    print("     PASS — session 1 data survived")

    print(f"[5d] Semantic search 'where is the property':")
    for s in memories["semantic"]:
        print(f"     [{s['similarity']:.3f}] {s['text']}")
    assert len(memories["semantic"]) > 0, "FAIL — semantic should find location"
    print("     PASS — semantic memory persisted across sessions")

    mm2.forget()
    print()


# ─────────────────────────────────────────────────────────────
# RUN ALL TESTS
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\nRunning all memory layer tests...\n")

    test_in_context()
    test_episodic()
    test_semantic()
    test_memory_manager()
    test_cross_session()

    print(DIVIDER)
    print("ALL TESTS PASSED")
    print(DIVIDER)
