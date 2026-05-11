import os
import time
from tracing_wrapper import TracedMemoryAgent

def run_test():
    print("--- Initializing Traced Memory Agent ---")
    user_id = "eval_harness_test_user"
    agent = TracedMemoryAgent(user_id=user_id)
    
    # Clear existing memory for a clean trace
    agent.mm.forget()
    print("--- Memory cleared for test user. ---")

    test_queries = [
        "Hello! I'm Anush, a developer interested in agentic workflows.",
        "I'm currently building an eval harness for LLMs using LangSmith.",
        "What do you know about my current projects?",
    ]

    for i, query in enumerate(test_queries):
        print(f"\n--- Interaction {i+1} ---")
        print(f"User: {query}")
        
        start_time = time.time()
        response = agent.chat(query)
        end_time = time.time()
        
        try:
            print(f"Agent: {response}")
        except UnicodeEncodeError:
            print(f"Agent: [Unicode Error in Console, check LangSmith for full text]")
            
        print(f"Total Turn Latency: {round(end_time - start_time, 2)}s")
        print("-----------------------")

    print("\n[SUCCESS] Test complete! Please check your LangSmith dashboard.")
    print(f"Project Name: {os.getenv('LANGCHAIN_PROJECT', 'ai-research-agent')}")

if __name__ == "__main__":
    run_test()
