import sqlite3
import json
import uuid
from datetime import datetime
from typing import Optional
import chromadb
from chromadb.utils import embedding_functions

# Uses local sentence-transformers (all-MiniLM-L6-v2) — no API key needed
_embed_fn = embedding_functions.DefaultEmbeddingFunction()

# ── LAYER 1: In-Context ───────────────────────────────────────────────────────
# Last N messages held in a plain Python list.
# Passed directly into every LLM call. Dies when the process ends.

class InContextMemory:
    def __init__(self, max_messages: int = 10):
        self.messages: list[dict] = []
        self.max_messages = max_messages

    def add(self, role: str, content: str):
        self.messages.append({"role": role, "content": content})
        # keep only the last N messages
        if len(self.messages) > self.max_messages:
            self.messages = self.messages[-self.max_messages:]

    def get(self) -> list[dict]:
        return self.messages

    def clear(self):
        self.messages = []


# ── LAYER 2: Episodic Memory (SQLite) ────────────────────────────────────────
# Every interaction saved as a row: {id, timestamp, user_id, query, response, key_facts}
# Survives across sessions. Retrieved at session start to give agent history.

class EpisodicMemory:
    
    def __init__(self, db_path: str = "memory.db"):
        
        self.conn = sqlite3.connect(db_path, check_same_thread=False)

        self._create_table()


    def _create_table(self):

        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS episodes (
                id          TEXT PRIMARY KEY,
                user_id     TEXT NOT NULL,
                timestamp   TEXT NOT NULL,
                query       TEXT NOT NULL,
                response    TEXT NOT NULL,
                key_facts   TEXT NOT NULL
            )
        """)

        self.conn.commit()

    def add(self, user_id: str, query: str, response: str, key_facts: list[str]):
        self.conn.execute(
            "INSERT INTO episodes VALUES (?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()),
                user_id,
                datetime.utcnow().isoformat(),
                query,
                response,
                json.dumps(key_facts),
            ),
        )
        self.conn.commit()

    def retrieve(self, user_id: str, limit: int = 5) -> list[dict]:
        rows = self.conn.execute(
            "SELECT timestamp, query, response, key_facts FROM episodes "
            "WHERE user_id = ? ORDER BY timestamp DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()

        return [
            {
                "timestamp": r[0],
                "query": r[1],
                "response": r[2],
                "key_facts": json.loads(r[3]),
            }
            for r in rows
        ]

    def forget(self, user_id: str):

        self.conn.execute("DELETE FROM episodes WHERE user_id = ?", (user_id,))

        self.conn.commit()

    def all_episodes(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, user_id, timestamp, query, key_facts FROM episodes "
            "ORDER BY timestamp DESC"
        ).fetchall()

        return [
            {
                "id": r[0],
                "user_id": r[1],
                "timestamp": r[2],
                "query": r[3],
                "key_facts": json.loads(r[4]),
            }
            for r in rows
        ]

    def delete_by_id(self, episode_id: str):
        self.conn.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
        self.conn.commit()

    def update_facts(self, episode_id: str, key_facts: list):
        self.conn.execute(
            "UPDATE episodes SET key_facts = ? WHERE id = ?",
            (json.dumps(key_facts), episode_id),
        )
        self.conn.commit()

    def search(self, user_id: str, query: str, limit: int = 10) -> list[dict]:
        pattern = f"%{query}%"
        rows = self.conn.execute(
            """SELECT id, timestamp, query, key_facts FROM episodes
               WHERE user_id = ? AND (query LIKE ? OR key_facts LIKE ?)
               ORDER BY timestamp DESC LIMIT ?""",
            (user_id, pattern, pattern, limit),
        ).fetchall()
        return [
            {
                "source": "episodic",
                "id": r[0],
                "timestamp": r[1],
                "query": r[2],
                "key_facts": json.loads(r[3]),
            }
            for r in rows
        ]


# ── LAYER 3: Semantic Memory (ChromaDB) ──────────────────────────────────────
# Key facts converted to embeddings and stored in a vector DB.
# Queried by similarity — finds related memories even if words differ.

class SemanticMemory:
    def __init__(self, collection_name: str = "memories"):
        self.chroma = chromadb.PersistentClient(path="./chroma_db")
        self.collection = self.chroma.get_or_create_collection(
            name=collection_name,
            embedding_function=_embed_fn,
            metadata={"hnsw:space": "cosine"},
        )

    def add(self, memory_id: str, text: str, metadata: dict):
        self.collection.add(
            ids=[memory_id],
            documents=[text],
            metadatas=[metadata],
        )

    def retrieve(self, query: str, n_results: int = 3) -> list[dict]:
        results = self.collection.query(
            query_texts=[query],
            n_results=min(n_results, self.collection.count() or 1),
        )
        if not results["documents"][0]:
            return []
        return [
            {
                "text": doc,
                "metadata": meta,
                "similarity": 1 - dist,   # cosine distance → similarity score
            }
            for doc, meta, dist in zip(
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
            )
        ]

    def forget(self, memory_id: str):
        self.collection.delete(ids=[memory_id])

    def forget_user(self, user_id: str):
        results = self.collection.get(where={"user_id": user_id})
        if results["ids"]:
            self.collection.delete(ids=results["ids"])


# ── MemoryManager: ties all 3 layers together ─────────────────────────────────

class MemoryManager:
    def __init__(self, user_id: str, db_path: str = "memory.db", collection_name: str = "memories"):
        self.user_id = user_id
        self.in_context = InContextMemory(max_messages=10)
        self.episodic = EpisodicMemory(db_path=db_path)
        self.semantic = SemanticMemory(collection_name=collection_name)

    def add(self, query: str, response: str, key_facts: list[str]):

        # Layer 1 — add both turns to in-context window

        self.in_context.add("user", query)

        self.in_context.add("assistant", response)

        # Layer 2 — persist the full interaction to SQLite

        self.episodic.add(self.user_id, query, response, key_facts)
        
        # Layer 3 — embed and store each key fact in ChromaDB
        for fact in key_facts:

            fact_id = str(uuid.uuid4())

            self.semantic.add(
                memory_id=fact_id,
                text=fact,
                metadata={"user_id": self.user_id, "query": query},
            )


    def retrieve(self, query: str) -> dict:
        return {
            "in_context": self.in_context.get(),
            "episodic": self.episodic.retrieve(self.user_id, limit=5),
            "semantic": self.semantic.retrieve(query, n_results=3),
        }

    def summarize(self) -> str:

        episodes = self.episodic.retrieve(self.user_id, limit=10)

        if not episodes:
            return "No memory found for this user."
        
        lines = [f"- [{e['timestamp'][:10]}] {e['query']}" for e in episodes]

        return f"Past interactions for user '{self.user_id}':\n" + "\n".join(lines)

    def search(self, query: str) -> dict:
        keyword = self.episodic.search(self.user_id, query)
        semantic = self.semantic.retrieve(query, n_results=5)
        return {
            "keyword": keyword,
            "semantic": [
                {
                    "source": "semantic",
                    "similarity": round(r["similarity"], 3),
                    "fact": r["text"],
                }
                for r in semantic
            ],
        }

    def forget(self):
        
        self.in_context.clear()

        self.episodic.forget(self.user_id)

        self.semantic.forget_user(self.user_id)
