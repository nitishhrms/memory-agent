from memory_manager import MemoryManager

# Simulate borrower "john_doe" across 2 sessions

print("=" * 60)
print("SESSION 1 — John asks about refinancing")
print("=" * 60)

mm = MemoryManager(user_id="john_doe")

mm.add(
    query="I want to refinance my $450k mortgage",
    response="Sure! With a $450k loan at current rates around 6.5%, your monthly payment would be ~$2,844. Would you like to explore options?",
    key_facts=[
        "borrower has a $450k mortgage",
        "borrower wants to refinance",
        "current rate discussed: 6.5%",
        "estimated monthly payment: $2,844",
    ],
)

mm.add(
    query="My monthly budget is $3,200",
    response="Great — $3,200/month gives you comfortable headroom above the $2,844 payment. You qualify for a 30-year fixed at 6.5%.",
    key_facts=[
        "borrower monthly budget is $3,200",
        "borrower qualifies for 30-year fixed at 6.5%",
    ],
)

print(mm.summarize())
print()

print("=" * 60)
print("SESSION 2 — John comes back 3 days later")
print("=" * 60)

mm2 = MemoryManager(user_id="john_doe")  # fresh session, no in-context

query = "What were my options again?"
memories = mm2.retrieve(query)

print("In-context messages:", len(memories["in_context"]), "(empty — new session)")
print()
print("Episodic memory (from SQLite):")
for e in memories["episodic"]:
    print(f"  [{e['timestamp'][:10]}] {e['query']}")
    print(f"  Key facts: {e['key_facts']}")
print()
print("Semantic memory (ChromaDB similarity search):")
for s in memories["semantic"]:
    print(f"  [{s['similarity']:.2f}] {s['text']}")
