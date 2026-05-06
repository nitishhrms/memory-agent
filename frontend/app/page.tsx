"use client";

import { useEffect, useRef, useState } from "react";

const API = "http://localhost:8000";

// ─── Types ────────────────────────────────────────────────────────────────────

type Tab = "chat" | "inspector";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

interface MemoryEvent {
  id: number;
  type: string;
  layer?: string;
  label?: string;
  description?: string;
  data?: unknown;
  count?: number;
  content?: string;
  facts?: string[];
  layers?: Record<string, string>;
  system_preview?: string;
  message_count?: number;
}

interface Episode {
  id: string;
  user_id: string;
  timestamp: string;
  query: string;
  key_facts: string[];
}

// ─── Root ─────────────────────────────────────────────────────────────────────

export default function App() {
  const [tab, setTab] = useState<Tab>("chat");

  return (
    <div className="min-h-screen bg-gray-950 text-white flex flex-col">
      <div className="border-b border-gray-800 px-6 py-3 flex items-center gap-6 shrink-0">
        <span className="text-base font-bold text-blue-400 tracking-tight">
          Memory Agent
        </span>
        <div className="flex gap-1">
          {(["chat", "inspector"] as Tab[]).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-4 py-1.5 rounded-lg text-sm font-medium transition-all ${
                tab === t
                  ? "bg-blue-600 text-white"
                  : "bg-gray-800 text-gray-400 hover:bg-gray-700"
              }`}
            >
              {t === "chat" ? "Chat Debug" : "Memory Inspector"}
            </button>
          ))}
        </div>
        <span className="ml-auto text-xs text-gray-700 font-mono">
          {API}
        </span>
      </div>

      {tab === "chat" ? <ChatDebug /> : <MemoryInspector />}
    </div>
  );
}

// ─── Chat Debug ───────────────────────────────────────────────────────────────

function ChatDebug() {
  const [userId, setUserId] = useState("john_doe");
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [events, setEvents] = useState<MemoryEvent[]>([]);
  const [streaming, setStreaming] = useState(false);
  const eventIdRef = useRef(0);
  const feedRef = useRef<HTMLDivElement>(null);
  const chatRef = useRef<HTMLDivElement>(null);

  async function sendMessage() {
    if (!input.trim() || streaming) return;

    const userMsg = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { role: "user", content: userMsg }]);
    setEvents([]);
    setStreaming(true);

    try {
      const res = await fetch(`${API}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ user_id: userId, message: userMsg }),
      });

      if (!res.body) return;
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          try {
            const evt = JSON.parse(line.slice(6));
            if (evt.type === "response") {
              setMessages((prev) => [
                ...prev,
                { role: "assistant", content: evt.content },
              ]);
            }
            if (evt.type !== "done") {
              setEvents((prev) => [
                ...prev,
                { id: eventIdRef.current++, ...evt },
              ]);
            }
          } catch {
            // ignore malformed lines
          }
        }
      }
    } catch (err) {
      setEvents((prev) => [
        ...prev,
        {
          id: eventIdRef.current++,
          type: "step",
          label: `Error: ${err instanceof Error ? err.message : "Connection failed"}`,
        },
      ]);
    } finally {
      setStreaming(false);
    }
  }

  useEffect(() => {
    feedRef.current?.scrollTo({ top: feedRef.current.scrollHeight, behavior: "smooth" });
  }, [events]);

  useEffect(() => {
    chatRef.current?.scrollTo({ top: chatRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  return (
    <div className="flex flex-1 overflow-hidden" style={{ height: "calc(100vh - 53px)" }}>
      {/* ── Left: Chat Panel ── */}
      <div className="flex flex-col w-1/2 border-r border-gray-800">
        {/* User ID bar */}
        <div className="px-4 py-3 border-b border-gray-800 flex items-center gap-3 shrink-0">
          <span className="text-xs text-gray-500 uppercase tracking-wider shrink-0">
            User ID
          </span>
          <input
            value={userId}
            onChange={(e) => setUserId(e.target.value)}
            className="flex-1 bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:border-blue-500 font-mono"
            placeholder="e.g. john_doe"
          />
          <button
            onClick={() => {
              setMessages([]);
              setEvents([]);
            }}
            className="text-xs text-gray-600 hover:text-gray-400 transition-colors shrink-0"
          >
            Clear chat
          </button>
        </div>

        {/* Messages */}
        <div ref={chatRef} className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.length === 0 && (
            <div className="text-center text-gray-700 mt-20">
              <div className="text-5xl mb-4">💬</div>
              <p className="text-sm text-gray-500">Ask about mortgages, rates, or refinancing</p>
              <p className="text-xs text-gray-700 mt-1">
                Watch memory layers activate in the right panel
              </p>
            </div>
          )}

          {messages.map((m, i) => (
            <div
              key={i}
              className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
            >
              <div
                className={`max-w-[82%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                  m.role === "user"
                    ? "bg-blue-600 text-white rounded-br-sm"
                    : "bg-gray-800 text-gray-200 rounded-bl-sm"
                }`}
              >
                {m.role === "assistant" && (
                  <div className="text-xs text-gray-500 mb-1 font-medium">
                    Kastle Advisor
                  </div>
                )}
                {m.content}
              </div>
            </div>
          ))}

          {streaming && (
            <div className="flex justify-start">
              <div className="bg-gray-800 rounded-2xl rounded-bl-sm px-4 py-3">
                <div className="flex gap-1.5 items-center">
                  {[0, 150, 300].map((delay) => (
                    <span
                      key={delay}
                      className="w-2 h-2 bg-gray-500 rounded-full animate-bounce"
                      style={{ animationDelay: `${delay}ms` }}
                    />
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Input */}
        <div className="p-4 border-t border-gray-800 shrink-0">
          <div className="flex gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  sendMessage();
                }
              }}
              disabled={streaming}
              className="flex-1 bg-gray-800 border border-gray-700 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-blue-500 disabled:opacity-50"
              placeholder="Type a message… (Enter to send)"
            />
            <button
              onClick={sendMessage}
              disabled={streaming || !input.trim()}
              className="px-5 py-2.5 bg-blue-600 hover:bg-blue-500 disabled:opacity-40 disabled:cursor-not-allowed rounded-xl text-sm font-medium transition-colors"
            >
              Send
            </button>
          </div>
        </div>
      </div>

      {/* ── Right: Memory Feed ── */}
      <div className="flex flex-col w-1/2">
        <div className="px-4 py-3 border-b border-gray-800 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium text-gray-300">Live Memory Feed</span>
            {streaming && (
              <span className="w-2 h-2 bg-green-500 rounded-full animate-pulse" />
            )}
          </div>
          <div className="flex items-center gap-3">
            <MemoryLegend />
            {events.length > 0 && (
              <button
                onClick={() => setEvents([])}
                className="text-xs text-gray-600 hover:text-gray-400 transition-colors"
              >
                Clear
              </button>
            )}
          </div>
        </div>

        <div ref={feedRef} className="flex-1 overflow-y-auto p-4 space-y-2.5">
          {events.length === 0 && !streaming && (
            <div className="text-center text-gray-700 mt-20 text-sm">
              <div className="text-4xl mb-3">🧠</div>
              <p>Memory events appear here as Claude processes your message</p>
              <p className="text-xs mt-2 text-gray-800">
                In-Context · Episodic · Semantic · Extraction · Save
              </p>
            </div>
          )}
          {events.map((e) => (
            <EventCard key={e.id} event={e} />
          ))}
        </div>
      </div>
    </div>
  );
}

// ─── Event Card ───────────────────────────────────────────────────────────────

const EVENT_STYLES: Record<
  string,
  { border: string; bg: string; badge: string; badgeText: string; dot: string }
> = {
  step:       { border: "border-gray-700",   bg: "bg-gray-900/60", badge: "bg-gray-700",   badgeText: "text-gray-300",  dot: "bg-gray-500"   },
  in_context: { border: "border-blue-800",   bg: "bg-blue-950/60", badge: "bg-blue-800",   badgeText: "text-blue-200",  dot: "bg-blue-500"   },
  episodic:   { border: "border-green-800",  bg: "bg-green-950/60",badge: "bg-green-800",  badgeText: "text-green-200", dot: "bg-green-500"  },
  semantic:   { border: "border-purple-800", bg: "bg-purple-950/60",badge:"bg-purple-800", badgeText: "text-purple-200",dot: "bg-purple-500" },
  prompt:     { border: "border-yellow-800", bg: "bg-yellow-950/60",badge:"bg-yellow-800", badgeText: "text-yellow-200",dot: "bg-yellow-500" },
  extracted:  { border: "border-orange-800", bg: "bg-orange-950/60",badge:"bg-orange-800", badgeText: "text-orange-200",dot: "bg-orange-500" },
  saved:      { border: "border-teal-800",   bg: "bg-teal-950/60",  badge: "bg-teal-800",   badgeText: "text-teal-200",  dot: "bg-teal-500"   },
  response:   { border: "border-gray-600",   bg: "bg-gray-800/60",  badge: "bg-gray-600",   badgeText: "text-gray-200",  dot: "bg-white"      },
};

function EventCard({ event: e }: { event: MemoryEvent }) {
  const key = e.layer ?? e.type;
  const c = EVENT_STYLES[key] ?? EVENT_STYLES.step;
  const badgeLabel = e.type === "memory" ? e.layer : e.type;

  return (
    <div className={`rounded-xl border p-3 ${c.border} ${c.bg}`}>
      {/* Header */}
      <div className="flex items-center gap-2 mb-2">
        <span
          className={`text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full uppercase tracking-wider ${c.badge} ${c.badgeText}`}
        >
          {badgeLabel}
        </span>
        {e.label && (
          <span className="text-xs text-gray-400 flex-1 truncate">{e.label}</span>
        )}
        {e.count !== undefined && (
          <span className="ml-auto text-[10px] text-gray-600 font-mono shrink-0">
            {e.count} items
          </span>
        )}
      </div>

      {/* Description */}
      {e.description && (
        <p className="text-[11px] text-gray-500 mb-2 leading-relaxed">{e.description}</p>
      )}

      {/* Memory data by layer */}
      {e.type === "memory" && Array.isArray(e.data) && e.data.length > 0 && (
        <div className="space-y-1.5 mt-1">
          {e.layer === "in_context" &&
            (e.data as string[]).map((msg, i) => (
              <div
                key={i}
                className="text-[11px] text-gray-400 font-mono bg-black/20 rounded px-2 py-1 truncate"
              >
                {msg}
              </div>
            ))}

          {e.layer === "episodic" &&
            (e.data as { date: string; query: string; facts: string[] }[]).map(
              (ep, i) => (
                <div key={i} className="text-[11px] bg-black/20 rounded px-2 py-1.5">
                  <div className="flex items-baseline gap-2">
                    <span className="text-gray-600 font-mono shrink-0">{ep.date}</span>
                    <span className="text-gray-300 truncate">{ep.query}</span>
                  </div>
                  {ep.facts?.length > 0 && (
                    <div className="flex flex-wrap gap-x-3 mt-1">
                      {ep.facts.map((f: string, j: number) => (
                        <span key={j} className="text-green-400 text-[10px]">
                          • {f}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )
            )}

          {e.layer === "semantic" &&
            (e.data as { similarity: number; fact: string }[]).map((s, i) => (
              <div
                key={i}
                className="text-[11px] bg-black/20 rounded px-2 py-1 flex items-center gap-2"
              >
                <span className="text-purple-400 font-mono text-[10px] shrink-0 w-10">
                  {s.similarity}
                </span>
                <span className="text-gray-300 truncate">{s.fact}</span>
              </div>
            ))}
        </div>
      )}

      {/* Prompt preview */}
      {e.type === "prompt" && (
        <div className="text-[11px] font-mono bg-black/20 rounded px-2 py-1.5 leading-relaxed text-gray-400 whitespace-pre-wrap break-words">
          {e.system_preview}
          {e.message_count !== undefined && (
            <div className="text-gray-600 mt-1 not-italic">
              {e.message_count} messages in context
            </div>
          )}
        </div>
      )}

      {/* Response */}
      {e.type === "response" && (
        <div className="text-[12px] text-gray-200 leading-relaxed">{e.content}</div>
      )}

      {/* Extracted facts */}
      {e.type === "extracted" && (
        <div className="flex flex-wrap gap-1.5 mt-1">
          {(e.facts ?? []).length === 0 ? (
            <span className="text-[11px] text-gray-600">No facts extracted</span>
          ) : (
            (e.facts ?? []).map((f, i) => (
              <span
                key={i}
                className="text-[11px] bg-orange-900/40 text-orange-300 border border-orange-800/60 rounded-full px-2 py-0.5"
              >
                {f}
              </span>
            ))
          )}
        </div>
      )}

      {/* Saved layers */}
      {e.type === "saved" && e.layers && (
        <div className="space-y-1 mt-1">
          {Object.entries(e.layers).map(([layer, msg]) => (
            <div key={layer} className="text-[11px] flex gap-2 items-baseline">
              <span className="text-teal-400 font-mono shrink-0 w-24">{layer}</span>
              <span className="text-gray-400">{msg}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ─── Legend ───────────────────────────────────────────────────────────────────

function MemoryLegend() {
  const items = [
    { key: "in_context", label: "In-Context" },
    { key: "episodic",   label: "Episodic"   },
    { key: "semantic",   label: "Semantic"   },
    { key: "extracted",  label: "Extract"    },
    { key: "saved",      label: "Save"       },
  ] as const;

  return (
    <div className="flex items-center gap-2">
      {items.map(({ key, label }) => (
        <div key={key} className="flex items-center gap-1">
          <span
            className={`w-1.5 h-1.5 rounded-full ${EVENT_STYLES[key]?.dot}`}
          />
          <span className="text-[10px] text-gray-600">{label}</span>
        </div>
      ))}
    </div>
  );
}

// ─── Memory Inspector ─────────────────────────────────────────────────────────

function MemoryInspector() {
  const [users, setUsers] = useState<string[]>([]);
  const [selectedUser, setSelectedUser] = useState<string>("");
  const [memories, setMemories] = useState<Episode[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editFacts, setEditFacts] = useState<string>("");

  useEffect(() => {
    fetch(`${API}/users`)
      .then((r) => r.json())
      .then(setUsers)
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedUser) return;
    loadMemories(selectedUser);
  }, [selectedUser]);

  function loadMemories(userId: string) {
    fetch(`${API}/memories?user_id=${userId}`)
      .then((r) => r.json())
      .then(setMemories)
      .catch(() => {});
  }

  async function deleteMemory(id: string) {
    await fetch(`${API}/memories/${id}`, { method: "DELETE" });
    setMemories((prev) => prev.filter((m) => m.id !== id));
  }

  function startEdit(m: Episode) {
    setEditingId(m.id);
    setEditFacts(m.key_facts.join("\n"));
  }

  async function saveEdit(id: string) {
    const key_facts = editFacts
      .split("\n")
      .map((f) => f.trim())
      .filter(Boolean);
    await fetch(`${API}/memories/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key_facts }),
    });
    setMemories((prev) =>
      prev.map((m) => (m.id === id ? { ...m, key_facts } : m))
    );
    setEditingId(null);
  }

  return (
    <div className="flex-1 overflow-y-auto p-8">
      <div className="max-w-4xl mx-auto">
        <div className="mb-8">
          <h1 className="text-3xl font-bold">Memory Inspector</h1>
          <p className="text-gray-400 mt-1">
            View, edit and delete agent memories across sessions
          </p>
        </div>

        {/* User selector */}
        <div className="mb-6 flex gap-3 flex-wrap">
          {users.map((u) => (
            <button
              key={u}
              onClick={() => setSelectedUser(u)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${
                selectedUser === u
                  ? "bg-blue-600 text-white"
                  : "bg-gray-800 text-gray-300 hover:bg-gray-700"
              }`}
            >
              {u}
            </button>
          ))}
          {users.length === 0 && (
            <p className="text-gray-500 text-sm">
              No users found — send a chat message first
            </p>
          )}
          {users.length > 0 && (
            <button
              onClick={() => {
                setUsers([]);
                setMemories([]);
                setSelectedUser("");
                fetch(`${API}/users`)
                  .then((r) => r.json())
                  .then(setUsers)
                  .catch(() => {});
              }}
              className="px-4 py-2 rounded-lg text-sm text-gray-600 hover:text-gray-400 transition-colors"
            >
              Refresh
            </button>
          )}
        </div>

        {selectedUser && (
          <div className="mb-4 text-sm text-gray-400">
            {memories.length} memories for{" "}
            <span className="text-blue-400 font-medium">{selectedUser}</span>
          </div>
        )}

        <div className="space-y-4">
          {memories.map((m) => (
            <div
              key={m.id}
              className="bg-gray-900 border border-gray-800 rounded-xl p-5"
            >
              <div className="flex items-start justify-between gap-4 mb-3">
                <div className="flex-1 min-w-0">
                  <div className="text-xs text-gray-500 mb-1">
                    {new Date(m.timestamp).toLocaleString()}
                  </div>
                  <div className="text-white font-medium truncate">{m.query}</div>
                </div>
                <div className="flex gap-2 shrink-0">
                  <button
                    onClick={() => startEdit(m)}
                    className="px-3 py-1.5 text-xs bg-gray-700 hover:bg-gray-600 rounded-lg transition-colors"
                  >
                    Edit
                  </button>
                  <button
                    onClick={() => deleteMemory(m.id)}
                    className="px-3 py-1.5 text-xs bg-red-900 hover:bg-red-800 text-red-300 rounded-lg transition-colors"
                  >
                    Delete
                  </button>
                </div>
              </div>

              {editingId === m.id ? (
                <div className="mt-3">
                  <p className="text-xs text-gray-500 mb-1">One fact per line</p>
                  <textarea
                    className="w-full bg-gray-800 border border-gray-600 rounded-lg p-3 text-sm text-gray-200 font-mono focus:outline-none focus:border-blue-500"
                    rows={4}
                    value={editFacts}
                    onChange={(e) => setEditFacts(e.target.value)}
                  />
                  <div className="flex gap-2 mt-2">
                    <button
                      onClick={() => saveEdit(m.id)}
                      className="px-4 py-1.5 text-xs bg-blue-600 hover:bg-blue-500 rounded-lg transition-colors"
                    >
                      Save
                    </button>
                    <button
                      onClick={() => setEditingId(null)}
                      className="px-4 py-1.5 text-xs bg-gray-700 hover:bg-gray-600 rounded-lg transition-colors"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2 mt-3">
                  {m.key_facts.map((f, i) => (
                    <span
                      key={i}
                      className="px-2.5 py-1 bg-blue-950 text-blue-300 text-xs rounded-full border border-blue-800"
                    >
                      {f}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}

          {selectedUser && memories.length === 0 && (
            <div className="text-center text-gray-500 py-16">
              No memories found for this user
            </div>
          )}

          {!selectedUser && (
            <div className="text-center text-gray-600 py-16">
              Select a user above to inspect their memories
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
