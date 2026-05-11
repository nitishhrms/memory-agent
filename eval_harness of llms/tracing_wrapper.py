import os
import sys
import time
import json
from typing import List, Dict, Any, Tuple
from langsmith import traceable, get_current_run_tree
from dotenv import load_dotenv

# Add parent directory to sys.path to import existing modules
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from memory_manager import MemoryManager
from mem0_agent import extract_facts
import anthropic

load_dotenv()

# Initialize Anthropic client
client = anthropic.Anthropic()

class TracedMemoryAgent:
    def __init__(self, user_id: str):
        self.user_id = user_id
        self.mm = MemoryManager(user_id=user_id)
        self.model = "claude-haiku-4-5-20251001"

    @traceable(run_type="retriever", name="Memory Retrieval")
    def retrieve_memories(self, query: str) -> Dict[str, Any]:
        start_time = time.time()
        memories = self.mm.retrieve(query)
        latency_ms = (time.time() - start_time) * 1000

        rt = get_current_run_tree()
        if rt:
            rt.extra["metadata"] = {
                "tool_used": "chroma+sqlite",
                "latency_ms": round(latency_ms, 2),
                "layers_accessed": ["in_context", "episodic", "semantic"],
                "episodic_count": len(memories.get("episodic", [])),
                "semantic_count": len(memories.get("semantic", [])),
                "in_context_count": len(memories.get("in_context", [])),
            }

        return memories

    @traceable(run_type="llm", name="Claude LLM Call")
    def call_llm(self, system_prompt: str, messages: List[Dict[str, str]]) -> str:
        
        start_time = time.time()

        response = client.messages.create(
            model=self.model,
            max_tokens=500,
            system=system_prompt,
            messages=messages,
        )

        latency_ms = (time.time() - start_time) * 1000
        reply = response.content[0].text

        rt = get_current_run_tree()
        if rt:
            rt.extra["metadata"] = {
                "tool_used": self.model,
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "total_tokens": response.usage.input_tokens + response.usage.output_tokens,
                "latency_ms": round(latency_ms, 2),
                "stop_reason": response.stop_reason,
            }

        return reply

    @traceable(run_type="tool", name="Fact Extraction")
    def extract_facts_traced(self, query: str, response: str) -> List[str]:
        start_time = time.time()
        facts = extract_facts(query, response)
        latency_ms = (time.time() - start_time) * 1000

        rt = get_current_run_tree()
        if rt:
            rt.extra["metadata"] = {
                "tool_used": "fact_extractor",
                "latency_ms": round(latency_ms, 2),
                "facts_extracted": len(facts),
                "facts": facts,
            }

        return facts

    @traceable(run_type="chain", name="Memory Agent Cycle")
    def chat(self, message: str) -> str:
        total_start = time.time()

        # Node 1: Retrieve memories from all 3 layers
        memories = self.retrieve_memories(message)

        # Node 2: Build prompt
        memory_parts = []
        if memories["episodic"]:
            lines = [f"  - [{e['timestamp'][:10]}] {e['query']}" for e in memories["episodic"][:3]]
            memory_parts.append("Past interactions:\n" + "\n".join(lines))
        if memories["semantic"]:
            facts = [m["text"] for m in memories["semantic"]]
            memory_parts.append("Known facts about user:\n" + "\n".join(f"  - {f}" for f in facts))

        system_prompt = "You are a helpful personal AI assistant with persistent memory."
        if memory_parts:
            system_prompt += "\n\nUser memory:\n" + "\n\n".join(memory_parts)

        messages = memories["in_context"] + [{"role": "user", "content": message}]

        # Node 3: LLM call
        reply = self.call_llm(system_prompt, messages)

        # Node 4: Fact extraction
        facts = self.extract_facts_traced(message, reply)

        # Node 5: Save to memory
        save_start = time.time()
        self.mm.add(query=message, response=reply, key_facts=facts)
        save_latency_ms = (time.time() - save_start) * 1000

        # Attach parent-level summary metadata
        rt = get_current_run_tree()
        if rt:
            rt.extra["metadata"] = {
                "tool_used": "memory_agent_cycle",
                "total_latency_ms": round((time.time() - total_start) * 1000, 2),
                "save_latency_ms": round(save_latency_ms, 2),
                "facts_saved": len(facts),
                "memory_layers": ["in_context", "episodic", "semantic"],
            }

        return reply

if __name__ == "__main__":
    agent = TracedMemoryAgent(user_id="langsmith_test_user")
    print("Sending message to traced agent...")
    response = agent.chat("Hi, I'm Anush and I love building agentic AI tools.")
    print(f"Response: {response}")
    print("Check LangSmith for the full trace!")
