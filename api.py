from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from memory_manager import EpisodicMemory, SemanticMemory

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

episodic = EpisodicMemory(db_path="memory.db")
semantic = SemanticMemory()


class UpdateRequest(BaseModel):
    key_facts: list[str]


@app.get("/memories")
def get_memories(user_id: str = None):
    rows = episodic.all_episodes()
    if user_id:
        rows = [r for r in rows if r["user_id"] == user_id]
    return rows


@app.delete("/memories/{episode_id}")
def delete_memory(episode_id: str):
    episodic.delete_by_id(episode_id)
    return {"deleted": episode_id}


@app.put("/memories/{episode_id}")
def update_memory(episode_id: str, body: UpdateRequest):
    import sqlite3, json
    conn = sqlite3.connect("memory.db")
    conn.execute(
        "UPDATE episodes SET key_facts = ? WHERE id = ?",
        (json.dumps(body.key_facts), episode_id),
    )
    conn.commit()
    conn.close()
    return {"updated": episode_id}


@app.get("/users")
def get_users():
    rows = episodic.all_episodes()
    users = list({r["user_id"] for r in rows})
    return users


@app.get("/health")
def health():
    return {"status": "ok"}
