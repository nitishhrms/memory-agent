"use client";

import { useEffect, useRef, useState, useCallback } from "react";

const API = "http://localhost:8000";

// ─── Types ────────────────────────────────────────────────────────────────────

type Tab = "chat" | "inspector";
type VariantKey = "general" | "kastle" | "cair" | "dex" | "bud" | "eventual";

interface ChatMessage { role: "user" | "assistant"; content: string }

interface MemoryEvent {
  id: number; type: string; layer?: string; label?: string;
  description?: string; data?: unknown; count?: number;
  content?: string; facts?: string[]; layers?: Record<string, string>;
  system_preview?: string; message_count?: number; subtype?: string;
}

interface Episode {
  id: string; user_id: string; timestamp: string;
  query: string; key_facts: string[];
}

interface SearchResults {
  keyword: { id: string; timestamp: string; query: string; key_facts: string[] }[];
  semantic: { similarity: number; fact: string }[];
}

// ─── Variant config ───────────────────────────────────────────────────────────

const VARIANTS: Record<VariantKey, {
  label: string; entityLabel: string; defaultEntity: string;
  description: string; dot: string; activePill: string;
}> = {
  general:  { label: "General",     entityLabel: "User ID",     defaultEntity: "",           description: "Personal AI with persistent memory",        dot: "bg-blue-400",    activePill: "bg-blue-500/20 text-blue-300 border-blue-500/30"    },
  kastle:   { label: "Kastle",      entityLabel: "Borrower ID", defaultEntity: "B001",       description: "Mortgage advisor + payment tracking",       dot: "bg-emerald-400", activePill: "bg-emerald-500/20 text-emerald-300 border-emerald-500/30" },
  cair:     { label: "Cair Health", entityLabel: "Patient ID",  defaultEntity: "P001",       description: "Patient advocate + claim tracking",         dot: "bg-rose-400",    activePill: "bg-rose-500/20 text-rose-300 border-rose-500/30"    },
  dex:      { label: "Dex",         entityLabel: "User ID",     defaultEntity: "dev_user",   description: "Dev assistant + pattern detection",         dot: "bg-violet-400",  activePill: "bg-violet-500/20 text-violet-300 border-violet-500/30"  },
  bud:      { label: "Bud",         entityLabel: "User ID",     defaultEntity: "anush",      description: "Productivity + task + preference memory",   dot: "bg-amber-400",   activePill: "bg-amber-500/20 text-amber-300 border-amber-500/30"   },
  eventual: { label: "Eventual",    entityLabel: "Team ID",     defaultEntity: "data_team",  description: "Data team + datasets + curation decisions", dot: "bg-cyan-400",    activePill: "bg-cyan-500/20 text-cyan-300 border-cyan-500/30"    },
};

// ─── Event left-bar colors ────────────────────────────────────────────────────

const EVENT_BARS: Record<string, string> = {
  step:       "bg-white/20",
  in_context: "bg-blue-500",
  episodic:   "bg-emerald-500",
  semantic:   "bg-violet-500",
  prompt:     "bg-amber-500",
  extracted:  "bg-orange-500",
  saved:      "bg-teal-500",
  response:   "bg-white/50",
  variant:    "bg-indigo-500",
};

// ─── Fetch helper ─────────────────────────────────────────────────────────────

function apiFetch(path: string, init: RequestInit = {}) {
  return fetch(`${API}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
}

// ─── Root ─────────────────────────────────────────────────────────────────────

export default function App() {
  const [username, setUsername] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("chat");
  const [variant, setVariant] = useState<VariantKey>("general");

  useEffect(() => {
    const saved = localStorage.getItem("username");
    if (saved) setUsername(saved);
  }, []);

  function handleSetUsername(name: string) {
    localStorage.setItem("username", name);
    setUsername(name);
  }

  function handleChangeUser() {
    localStorage.removeItem("username");
    setUsername(null);
  }

  if (!username) return <UsernamePage onSet={handleSetUsername} />;

  return (
    <div className="min-h-screen bg-black text-white flex flex-col"
      style={{ fontFamily: "-apple-system,BlinkMacSystemFont,'SF Pro Display',system-ui,sans-serif" }}>

      {/* ── Toolbar ── */}
      <div className="h-12 border-b border-white/[0.07] px-5 flex items-center gap-4 shrink-0 bg-black/80 backdrop-blur-xl">
        <div className="flex items-center gap-2">
          <div className="w-6 h-6 rounded-lg bg-blue-500 flex items-center justify-center shadow-lg shadow-blue-500/30">
            <span className="text-[11px] font-bold">M</span>
          </div>
          <span className="text-sm font-semibold tracking-tight">Memory Agent</span>
        </div>

        <div className="flex bg-white/[0.07] rounded-lg p-[3px] gap-[2px]">
          {(["chat", "inspector"] as Tab[]).map((t) => (
            <button key={t} onClick={() => setTab(t)}
              className={`px-4 py-[5px] rounded-md text-xs font-medium transition-all ${
                tab === t ? "bg-white/[0.12] text-white" : "text-white/40 hover:text-white/60"
              }`}>
              {t === "chat" ? "Chat" : "Inspector"}
            </button>
          ))}
        </div>

        <div className="ml-auto flex items-center gap-2">
          <span className="text-[11px] text-white/25 font-mono">{username}</span>
          <button onClick={handleChangeUser}
            className="text-[11px] text-white/20 hover:text-white/50 transition-colors px-2 py-1 rounded-md hover:bg-white/[0.05]">
            Change
          </button>
        </div>
      </div>

      {/* ── Variant strip ── */}
      {tab === "chat" && (
        <div className="h-10 border-b border-white/[0.05] px-5 flex items-center gap-1 shrink-0">
          {(Object.keys(VARIANTS) as VariantKey[]).map((v) => (
            <button key={v} onClick={() => setVariant(v)}
              className={`px-3 py-1 rounded-full text-xs font-medium transition-all border ${
                variant === v
                  ? VARIANTS[v].activePill
                  : "text-white/30 border-transparent hover:text-white/55 hover:bg-white/[0.05]"
              }`}>
              {VARIANTS[v].label}
            </button>
          ))}
          <span className="ml-3 text-[11px] text-white/20 hidden sm:block">
            {VARIANTS[variant].description}
          </span>
        </div>
      )}

      {tab === "chat" ? (
        variant === "general"
          ? <ChatDebug username={username} />
          : <VariantChat username={username} variant={variant} />
      ) : (
        <MemoryInspector username={username} />
      )}
    </div>
  );
}

// ─── Username Page ────────────────────────────────────────────────────────────

function UsernamePage({ onSet }: { onSet: (name: string) => void }) {
  const [value, setValue] = useState("");

  function submit() {
    const name = value.trim();
    if (name) onSet(name);
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4"
      style={{
        fontFamily: "-apple-system,BlinkMacSystemFont,'SF Pro Display',system-ui,sans-serif",
        background: "radial-gradient(ellipse at 50% -20%, #0d1a2d 0%, #000 65%)",
      }}>
      <div className="w-full max-w-[320px]">
        <div className="bg-white/[0.04] backdrop-blur-2xl border border-white/[0.08] rounded-3xl p-8 shadow-2xl">
          <div className="flex flex-col items-center mb-7">
            <div className="w-16 h-16 rounded-2xl bg-blue-500/15 border border-blue-500/25 flex items-center justify-center mb-5 shadow-xl shadow-blue-500/10">
              <span className="text-3xl">🧠</span>
            </div>
            <h1 className="text-[19px] font-semibold text-white tracking-tight">Memory Agent</h1>
            <p className="text-white/35 text-[13px] mt-1.5 text-center leading-snug">
              AI that remembers everything<br/>across conversations
            </p>
          </div>
          <div className="space-y-2.5">
            <input
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && submit()}
              placeholder="Your name or ID"
              autoFocus
              className="w-full bg-white/[0.06] border border-white/[0.08] rounded-xl px-4 py-3 text-[14px] text-white placeholder-white/20 focus:outline-none focus:border-blue-500/50 focus:bg-white/[0.09] transition-all"
            />
            <button
              onClick={submit}
              disabled={!value.trim()}
              className="w-full py-3 bg-blue-500 hover:bg-blue-400 active:bg-blue-600 disabled:opacity-25 disabled:cursor-not-allowed rounded-xl text-[14px] font-semibold transition-all shadow-lg shadow-blue-500/20"
            >
              Get Started
            </button>
          </div>
        </div>
        <p className="text-center text-[10px] text-white/12 mt-5 tracking-[0.15em] uppercase">
          In-Context · Episodic · Semantic
        </p>
      </div>
    </div>
  );
}

// ─── General Chat ─────────────────────────────────────────────────────────────

function ChatDebug({ username }: { username: string }) {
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
    setInput(""); setMessages((p) => [...p, { role: "user", content: userMsg }]);
    setEvents([]); setStreaming(true);
    try {
      const res = await apiFetch("/chat", {
        method: "POST",
        body: JSON.stringify({ user_id: username, message: userMsg }),
      });
      if (!res.body) return;
      await streamEvents(res, (evt) => {
        if (evt.type === "response") setMessages((p) => [...p, { role: "assistant", content: evt.content as string }]);
        if (evt.type !== "done") setEvents((p) => [...p, { id: eventIdRef.current++, ...evt } as MemoryEvent]);
      });
    } catch (err) {
      setEvents((p) => [...p, { id: eventIdRef.current++, type: "step", label: `Error: ${err instanceof Error ? err.message : "failed"}` }]);
    } finally { setStreaming(false); }
  }

  useEffect(() => { feedRef.current?.scrollTo({ top: feedRef.current.scrollHeight, behavior: "smooth" }); }, [events]);
  useEffect(() => { chatRef.current?.scrollTo({ top: chatRef.current.scrollHeight, behavior: "smooth" }); }, [messages]);

  return (
    <div className="flex flex-1 overflow-hidden" style={{ height: "calc(100vh - 88px)" }}>
      <div className="flex flex-col w-1/2 border-r border-white/[0.06]">
        <div className="px-5 py-2.5 border-b border-white/[0.05] flex items-center shrink-0">
          <span className="text-[11px] text-white/20 font-mono">{username}</span>
          <button onClick={() => { setMessages([]); setEvents([]); }}
            className="ml-auto text-[11px] text-white/20 hover:text-white/50 transition-colors">Clear</button>
        </div>
        <ChatMessages messages={messages} streaming={streaming} chatRef={chatRef}
          placeholder="Ask me anything — I remember past conversations" />
        <ChatInput input={input} setInput={setInput} streaming={streaming} onSend={sendMessage} />
      </div>
      <EventFeed events={events} streaming={streaming} feedRef={feedRef} />
    </div>
  );
}

// ─── Variant Chat ─────────────────────────────────────────────────────────────

function VariantChat({ username, variant }: { username: string; variant: VariantKey }) {
  const cfg = VARIANTS[variant];
  const [entityId, setEntityId] = useState(cfg.defaultEntity);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [events, setEvents] = useState<MemoryEvent[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [variantState, setVariantState] = useState<Record<string, unknown>>({});
  const eventIdRef = useRef(0);
  const feedRef = useRef<HTMLDivElement>(null);
  const chatRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (entityId) fetchVariantState();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entityId, variant]);

  function fetchVariantState() {
    apiFetch(`/variant/state?variant=${variant}&entity_id=${encodeURIComponent(entityId)}`)
      .then((r) => r.json()).then(setVariantState).catch(() => {});
  }

  async function sendMessage() {
    if (!input.trim() || streaming || !entityId.trim()) return;
    const userMsg = input.trim();
    setInput(""); setMessages((p) => [...p, { role: "user", content: userMsg }]);
    setEvents([]); setStreaming(true);
    try {
      const res = await apiFetch("/variant/chat", {
        method: "POST",
        body: JSON.stringify({ message: userMsg, entity_id: entityId, variant }),
      });
      if (!res.body) return;
      await streamEvents(res, (evt) => {
        if (evt.type === "response") setMessages((p) => [...p, { role: "assistant", content: evt.content as string }]);
        if (evt.type === "variant_state") setVariantState((prev) => ({ ...prev, ...(evt as Record<string, unknown>) }));
        if (evt.type !== "done") setEvents((p) => [...p, { id: eventIdRef.current++, ...evt } as MemoryEvent]);
      });
      fetchVariantState();
    } catch (err) {
      setEvents((p) => [...p, { id: eventIdRef.current++, type: "step", label: `Error: ${err instanceof Error ? err.message : "failed"}` }]);
    } finally { setStreaming(false); }
  }

  useEffect(() => { feedRef.current?.scrollTo({ top: feedRef.current.scrollHeight, behavior: "smooth" }); }, [events]);
  useEffect(() => { chatRef.current?.scrollTo({ top: chatRef.current.scrollHeight, behavior: "smooth" }); }, [messages]);

  return (
    <div className="flex flex-1 overflow-hidden" style={{ height: "calc(100vh - 88px)" }}>
      {/* Left: Chat */}
      <div className="flex flex-col w-1/2 border-r border-white/[0.06]">
        <div className="px-5 py-2.5 border-b border-white/[0.05] flex items-center gap-3 shrink-0">
          <span className={`w-2 h-2 rounded-full shrink-0 ${cfg.dot}`} />
          <span className="text-xs font-medium text-white/60">{cfg.label}</span>
          <span className="text-white/15">/</span>
          <span className="text-[11px] text-white/35">{cfg.entityLabel}</span>
          <input value={entityId} onChange={(e) => setEntityId(e.target.value)}
            className="w-24 bg-white/[0.05] border border-white/[0.08] rounded-lg px-2.5 py-1 text-[11px] font-mono text-white/80 focus:outline-none focus:border-blue-500/40 transition-colors"
            placeholder={cfg.defaultEntity || "id"} />
          <button onClick={() => { setMessages([]); setEvents([]); }}
            className="ml-auto text-[11px] text-white/20 hover:text-white/50 transition-colors">Clear</button>
        </div>
        <ChatMessages messages={messages} streaming={streaming} chatRef={chatRef}
          placeholder={`Chat as ${cfg.entityLabel} "${entityId || cfg.defaultEntity}"`}
          agentLabel={cfg.label} />
        <ChatInput input={input} setInput={setInput} streaming={streaming} onSend={sendMessage} />
      </div>

      {/* Right: Feed + State */}
      <div className="flex flex-col w-1/2">
        <div className="flex flex-col border-b border-white/[0.06]" style={{ height: "58%" }}>
          <div className="px-5 py-2.5 border-b border-white/[0.05] flex items-center gap-2 shrink-0">
            <span className="text-xs font-medium text-white/50">Live Memory Feed</span>
            {streaming && <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot} animate-pulse`} />}
            <div className="ml-auto"><MemoryLegend /></div>
          </div>
          <div ref={feedRef} className="flex-1 overflow-y-auto px-5 py-2">
            {events.length === 0 && !streaming && (
              <p className="text-[11px] text-white/15 text-center mt-10">Memory events appear here</p>
            )}
            {events.map((e) => <EventCard key={e.id} event={e} />)}
          </div>
        </div>

        <div className="flex flex-col" style={{ height: "42%" }}>
          <div className="px-5 py-2.5 border-b border-white/[0.05] flex items-center justify-between shrink-0">
            <div className="flex items-center gap-2">
              <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot}`} />
              <span className="text-xs font-medium text-white/50">{cfg.label} State</span>
            </div>
            <button onClick={fetchVariantState}
              className="text-[11px] text-white/20 hover:text-white/50 transition-colors">Refresh</button>
          </div>
          <div className="flex-1 overflow-y-auto px-5 py-4">
            <VariantStatePanel variant={variant} state={variantState} />
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── Variant State Panel ──────────────────────────────────────────────────────

function VariantStatePanel({ variant, state }: { variant: VariantKey; state: Record<string, unknown> }) {
  if (variant === "kastle") {
    const commitments = (state.commitments as { id: string; amount: number; due_date: string; status: string; notes: string }[] | undefined) ?? [];
    return (
      <div>
        <p className="text-[10px] text-white/25 uppercase tracking-widest mb-3 font-medium">Payment Commitments</p>
        {commitments.length === 0
          ? <p className="text-xs text-white/20">No commitments yet — chat to create one</p>
          : commitments.map((c) => (
            <div key={c.id} className="flex items-center py-2.5 border-b border-white/[0.05] last:border-0">
              <div className="flex-1 min-w-0">
                <div className="flex items-baseline gap-2">
                  <span className="text-sm font-semibold text-white">${c.amount}</span>
                  <span className="text-[11px] text-white/30">due {c.due_date}</span>
                </div>
                {c.notes && <p className="text-[11px] text-white/25 truncate mt-0.5">{c.notes}</p>}
              </div>
              <span className={`ml-3 text-[10px] font-medium px-2.5 py-1 rounded-full shrink-0 ${
                c.status === "fulfilled" ? "bg-emerald-500/15 text-emerald-400" :
                c.status === "broken"    ? "bg-red-500/15 text-red-400" :
                                           "bg-amber-500/15 text-amber-400"
              }`}>{c.status}</span>
            </div>
          ))}
      </div>
    );
  }

  if (variant === "cair") {
    const denials = (state.denials as { id: string; claim_id: string; denial_reason: string; payer: string; status: string }[] | undefined) ?? [];
    return (
      <div>
        <p className="text-[10px] text-white/25 uppercase tracking-widest mb-3 font-medium">Claim Denials</p>
        {denials.length === 0
          ? <p className="text-xs text-white/20">No claim denials yet — chat to log one</p>
          : denials.map((d) => (
            <div key={d.id} className="py-2.5 border-b border-white/[0.05] last:border-0">
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold text-white font-mono">{d.claim_id}</span>
                <span className={`text-[10px] font-medium px-2.5 py-0.5 rounded-full ${
                  d.status === "overturned" ? "bg-emerald-500/15 text-emerald-400" :
                  d.status === "upheld"     ? "bg-red-500/15 text-red-400" :
                                              "bg-amber-500/15 text-amber-400"
                }`}>{d.status}</span>
              </div>
              <p className="text-[12px] text-white/40 mt-1">{d.denial_reason}</p>
              {d.payer && <p className="text-[11px] text-white/20 mt-0.5">{d.payer}</p>}
            </div>
          ))}
      </div>
    );
  }

  if (variant === "dex") {
    const patterns = (state.patterns as { pattern: string; count: number }[] | undefined) ?? [];
    return (
      <div>
        <p className="text-[10px] text-white/25 uppercase tracking-widest mb-3 font-medium">Workflow Patterns</p>
        {patterns.length === 0
          ? <p className="text-xs text-white/20">No repeating patterns yet — chat more to detect them</p>
          : patterns.map((p, i) => (
            <div key={i} className="flex items-center py-2.5 border-b border-white/[0.05] last:border-0">
              <span className="text-[12px] text-white/60 flex-1">{p.pattern}</span>
              <span className="text-violet-400 font-mono text-xs shrink-0 ml-3">×{p.count}</span>
            </div>
          ))}
      </div>
    );
  }

  if (variant === "bud") {
    const tasks = (state.tasks as { task: string; approach: string; outcome: string }[] | undefined) ?? [];
    const preferences = (state.preferences as { category: string; value: string; source: string }[] | undefined) ?? [];
    return (
      <div className="grid grid-cols-2 gap-6">
        <div>
          <p className="text-[10px] text-white/25 uppercase tracking-widest mb-3 font-medium">Tasks</p>
          {tasks.length === 0
            ? <p className="text-xs text-white/20">No tasks yet</p>
            : tasks.map((t, i) => (
              <div key={i} className="py-2.5 border-b border-white/[0.05] last:border-0">
                <p className="text-[12px] text-amber-300/80 font-medium truncate">{t.task}</p>
                <p className="text-[11px] text-white/30 truncate mt-0.5">→ {t.approach}</p>
              </div>
            ))}
        </div>
        <div>
          <p className="text-[10px] text-white/25 uppercase tracking-widest mb-3 font-medium">Preferences</p>
          {preferences.length === 0
            ? <p className="text-xs text-white/20">No preferences yet</p>
            : preferences.map((p, i) => (
              <div key={i} className="flex items-baseline gap-2 py-1.5 border-b border-white/[0.04] last:border-0">
                <span className="text-[11px] text-white/30 w-24 shrink-0 truncate">{p.category}</span>
                <span className="text-[12px] text-amber-200/70 truncate flex-1">{p.value}</span>
              </div>
            ))}
        </div>
      </div>
    );
  }

  if (variant === "eventual") {
    const datasets = (state.datasets as { name: string; source: string; row_count: string; last_seen: string }[] | undefined) ?? [];
    const decisions = (state.decisions as { dataset: string; field: string; decision: string; rationale: string }[] | undefined) ?? [];
    return (
      <div className="grid grid-cols-2 gap-6">
        <div>
          <p className="text-[10px] text-white/25 uppercase tracking-widest mb-3 font-medium">Datasets</p>
          {datasets.length === 0
            ? <p className="text-xs text-white/20">No datasets yet</p>
            : datasets.map((d, i) => (
              <div key={i} className="py-2.5 border-b border-white/[0.05] last:border-0">
                <p className="text-[12px] text-cyan-300/80 font-mono font-semibold">{d.name}</p>
                <p className="text-[11px] text-white/30 mt-0.5">
                  {d.row_count && `${d.row_count} rows`}{d.source && ` · ${d.source}`}
                </p>
              </div>
            ))}
        </div>
        <div>
          <p className="text-[10px] text-white/25 uppercase tracking-widest mb-3 font-medium">Curation Decisions</p>
          {decisions.length === 0
            ? <p className="text-xs text-white/20">No decisions yet</p>
            : decisions.map((d, i) => (
              <div key={i} className="py-2 border-b border-white/[0.04] last:border-0">
                <span className="text-[11px] text-cyan-400/70 font-mono">{d.dataset}.{d.field}</span>
                <p className="text-[11px] text-white/40 mt-0.5">{d.decision}</p>
              </div>
            ))}
        </div>
      </div>
    );
  }

  return null;
}

// ─── Chat Messages ────────────────────────────────────────────────────────────

function ChatMessages({ messages, streaming, chatRef, placeholder, agentLabel = "Assistant" }: {
  messages: ChatMessage[]; streaming: boolean;
  chatRef: React.RefObject<HTMLDivElement | null>;
  placeholder: string; agentLabel?: string;
}) {
  return (
    <div ref={chatRef} className="flex-1 overflow-y-auto px-4 py-6 space-y-3">
      {messages.length === 0 && (
        <div className="flex flex-col items-center justify-center h-full pb-16 text-center">
          <div className="w-12 h-12 rounded-2xl bg-white/[0.04] border border-white/[0.07] flex items-center justify-center mb-4">
            <span className="text-2xl">💬</span>
          </div>
          <p className="text-sm text-white/20 max-w-[200px] leading-relaxed">{placeholder}</p>
        </div>
      )}
      {messages.map((m, i) => (
        <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
          {m.role === "assistant" && (
            <div className="w-6 h-6 rounded-full bg-white/[0.08] border border-white/[0.07] flex items-center justify-center mr-2 mt-0.5 shrink-0">
              <span className="text-[10px] text-white/50 font-medium">{agentLabel[0]}</span>
            </div>
          )}
          <div className={`max-w-[78%] text-[14px] leading-relaxed px-4 py-2.5 ${
            m.role === "user"
              ? "bg-blue-500 text-white rounded-[18px] rounded-br-[4px] shadow-lg shadow-blue-500/20"
              : "bg-zinc-800/80 text-white/85 rounded-[18px] rounded-bl-[4px]"
          }`}>
            {m.content}
          </div>
        </div>
      ))}
      {streaming && (
        <div className="flex justify-start items-end gap-2">
          <div className="w-6 h-6 rounded-full bg-white/[0.08] border border-white/[0.07] flex items-center justify-center shrink-0">
            <span className="text-[10px] text-white/50">A</span>
          </div>
          <div className="bg-zinc-800/80 rounded-[18px] rounded-bl-[4px] px-4 py-3.5 flex gap-1.5">
            {[0, 150, 300].map((d) => (
              <span key={d} className="w-1.5 h-1.5 bg-white/35 rounded-full animate-bounce"
                style={{ animationDelay: `${d}ms` }} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ─── Chat Input ───────────────────────────────────────────────────────────────

function ChatInput({ input, setInput, streaming, onSend }: {
  input: string; setInput: (v: string) => void;
  streaming: boolean; onSend: () => void;
}) {
  return (
    <div className="px-4 py-3 border-t border-white/[0.05] shrink-0">
      <div className="flex items-center gap-2.5 bg-zinc-900 border border-white/[0.08] rounded-2xl pl-4 pr-2 py-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onSend(); } }}
          disabled={streaming}
          className="flex-1 bg-transparent text-[14px] text-white placeholder-white/20 focus:outline-none disabled:opacity-40"
          placeholder="Message…"
        />
        <button onClick={onSend} disabled={streaming || !input.trim()}
          className="w-8 h-8 bg-blue-500 hover:bg-blue-400 active:bg-blue-600 disabled:opacity-25 disabled:cursor-not-allowed rounded-full flex items-center justify-center shrink-0 transition-all shadow-lg shadow-blue-500/20">
          <svg viewBox="0 0 24 24" className="w-3.5 h-3.5 fill-white">
            <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
          </svg>
        </button>
      </div>
    </div>
  );
}

// ─── Event Feed ───────────────────────────────────────────────────────────────

function EventFeed({ events, streaming, feedRef }: {
  events: MemoryEvent[]; streaming: boolean;
  feedRef: React.RefObject<HTMLDivElement | null>;
}) {
  return (
    <div className="flex flex-col w-1/2">
      <div className="px-5 py-2.5 border-b border-white/[0.05] flex items-center gap-2 shrink-0">
        <span className="text-xs font-medium text-white/50">Live Memory Feed</span>
        {streaming && <span className="w-1.5 h-1.5 rounded-full bg-blue-400 animate-pulse" />}
        <div className="ml-auto"><MemoryLegend /></div>
      </div>
      <div ref={feedRef} className="flex-1 overflow-y-auto px-5 py-2">
        {events.length === 0 && !streaming && (
          <div className="text-center mt-20">
            <p className="text-[11px] text-white/15">Memory events appear here as Claude processes your message</p>
          </div>
        )}
        {events.map((e) => <EventCard key={e.id} event={e} />)}
      </div>
    </div>
  );
}

// ─── Memory Legend ────────────────────────────────────────────────────────────

function MemoryLegend() {
  const items = [
    { key: "in_context", label: "Context"  },
    { key: "episodic",   label: "Episodic" },
    { key: "semantic",   label: "Semantic" },
    { key: "extracted",  label: "Extract"  },
    { key: "saved",      label: "Save"     },
  ] as const;
  return (
    <div className="flex items-center gap-3">
      {items.map(({ key, label }) => (
        <div key={key} className="flex items-center gap-1.5">
          <span className={`w-1 h-1 rounded-full ${EVENT_BARS[key] ?? "bg-white/20"}`} />
          <span className="text-[10px] text-white/20">{label}</span>
        </div>
      ))}
    </div>
  );
}

// ─── SSE Stream Helper ────────────────────────────────────────────────────────

async function streamEvents(res: Response, onEvent: (evt: Record<string, unknown>) => void) {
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
      try { onEvent(JSON.parse(line.slice(6))); } catch { /* ignore malformed */ }
    }
  }
}

// ─── Helpers ─────────────────────────────────────────────────────────────────

function factStr(f: unknown): string {
  if (typeof f === "string") return f;
  if (f && typeof f === "object") {
    const o = f as Record<string, unknown>;
    return String(o.fact ?? o.text ?? o.value ?? o.name ?? JSON.stringify(f));
  }
  return String(f);
}

// ─── Event Card ───────────────────────────────────────────────────────────────

function EventCard({ event: e }: { event: MemoryEvent }) {
  if (e.type === "variant_state") return null;

  const styleKey = e.layer ?? e.type;
  const barColor = EVENT_BARS[styleKey] ?? "bg-white/15";
  const badgeLabel = e.type === "memory" ? e.layer : e.type === "variant" ? `variant:${e.subtype}` : e.type;

  return (
    <div className="flex gap-3 py-3 border-b border-white/[0.04] last:border-0">
      <div className={`w-0.5 rounded-full shrink-0 self-stretch min-h-[16px] ${barColor}`} />
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-1">
          <span className="text-[10px] font-mono font-semibold text-white/30 uppercase tracking-wider shrink-0">
            {badgeLabel}
          </span>
          {e.label && <span className="text-[11px] text-white/55 truncate flex-1">{e.label}</span>}
          {e.count !== undefined && (
            <span className="text-[10px] text-white/20 font-mono ml-auto shrink-0 pl-2">{e.count} items</span>
          )}
        </div>

        {e.description && (
          <p className="text-[11px] text-white/30 mb-1.5 leading-relaxed">{e.description}</p>
        )}

        {e.type === "memory" && Array.isArray(e.data) && e.data.length > 0 && (
          <div className="space-y-1 mt-1">
            {e.layer === "in_context" && (e.data as string[]).map((msg, i) => (
              <div key={i} className="text-[11px] text-white/35 font-mono bg-white/[0.03] rounded-lg px-2.5 py-1 truncate">
                {msg}
              </div>
            ))}
            {e.layer === "episodic" && (e.data as { date: string; query: string; facts: string[] }[]).map((ep, i) => (
              <div key={i} className="bg-white/[0.03] rounded-lg px-2.5 py-2">
                <div className="flex items-baseline gap-2">
                  <span className="text-[10px] text-white/25 font-mono shrink-0">{ep.date}</span>
                  <span className="text-[11px] text-white/55 truncate">{ep.query}</span>
                </div>
                {ep.facts?.length > 0 && (
                  <div className="flex flex-wrap gap-x-3 mt-1.5">
                    {ep.facts.map((f, j) => (
                      <span key={j} className="text-[10px] text-emerald-400/70">• {factStr(f)}</span>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {e.layer === "semantic" && (e.data as { similarity: number; fact: string }[]).map((s, i) => (
              <div key={i} className="bg-white/[0.03] rounded-lg px-2.5 py-1.5 flex items-center gap-2.5">
                <span className="text-[10px] text-violet-400/70 font-mono shrink-0 w-9">{s.similarity}</span>
                <span className="text-[11px] text-white/50 truncate">{s.fact}</span>
              </div>
            ))}
          </div>
        )}

        {e.type === "prompt" && (
          <div className="text-[11px] font-mono bg-white/[0.03] rounded-lg px-2.5 py-2 text-white/30 leading-relaxed whitespace-pre-wrap break-words mt-1">
            {e.system_preview}
            {e.message_count !== undefined && (
              <div className="text-white/20 mt-1">{e.message_count} messages in context</div>
            )}
          </div>
        )}

        {e.type === "response" && (
          <div className="text-[12px] text-white/65 leading-relaxed mt-1">{e.content as string}</div>
        )}

        {e.type === "extracted" && (
          <div className="flex flex-wrap gap-1.5 mt-1.5">
            {(e.facts ?? []).length === 0
              ? <span className="text-[11px] text-white/20">No facts extracted</span>
              : (e.facts ?? []).map((f, i) => (
                <span key={i} className="text-[11px] bg-orange-500/10 text-orange-300/70 border border-orange-500/20 rounded-full px-2.5 py-0.5">
                  {factStr(f)}
                </span>
              ))}
          </div>
        )}

        {e.type === "saved" && e.layers && (
          <div className="space-y-1 mt-1">
            {Object.entries(e.layers).map(([layer, msg]) => (
              <div key={layer} className="text-[11px] flex gap-2 items-baseline">
                <span className="text-teal-400/60 font-mono shrink-0 w-24">{layer}</span>
                <span className="text-white/35">{msg}</span>
              </div>
            ))}
          </div>
        )}

        {e.type === "variant" && e.data != null && (
          <div className="text-[11px] bg-white/[0.03] rounded-lg px-2.5 py-2 text-indigo-300/60 font-mono whitespace-pre-wrap break-words mt-1">
            {JSON.stringify(e.data, null, 2)}
          </div>
        )}
      </div>
    </div>
  );
}

// ─── Memory Inspector ─────────────────────────────────────────────────────────

function MemoryInspector({ username }: { username: string }) {
  const [memories, setMemories] = useState<Episode[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editFacts, setEditFacts] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResults | null>(null);
  const [searching, setSearching] = useState(false);
  const searchDebounce = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => { loadMemories(); }, []);

  function loadMemories() {
    apiFetch(`/memories?user_id=${encodeURIComponent(username)}`)
      .then((r) => r.json())
      .then((data) => setMemories(Array.isArray(data) ? data : []))
      .catch(() => {});
  }

  const runSearch = useCallback((q: string) => {
    if (!q.trim()) { setSearchResults(null); return; }
    setSearching(true);
    apiFetch(`/search?user_id=${encodeURIComponent(username)}&q=${encodeURIComponent(q)}`)
      .then((r) => r.json()).then(setSearchResults).catch(() => {}).finally(() => setSearching(false));
  }, [username]);

  function handleSearchChange(e: React.ChangeEvent<HTMLInputElement>) {
    const q = e.target.value;
    setSearchQuery(q);
    if (searchDebounce.current) clearTimeout(searchDebounce.current);
    searchDebounce.current = setTimeout(() => runSearch(q), 300);
  }

  async function deleteMemory(id: string) {
    await apiFetch(`/memories/${id}`, { method: "DELETE" });
    setMemories((prev) => prev.filter((m) => m.id !== id));
  }

  async function saveEdit(id: string) {
    const key_facts = editFacts.split("\n").map((f) => f.trim()).filter(Boolean);
    await apiFetch(`/memories/${id}`, { method: "PUT", body: JSON.stringify({ key_facts }) });
    setMemories((prev) => prev.map((m) => (m.id === id ? { ...m, key_facts } : m)));
    setEditingId(null);
  }

  const showSearch = searchQuery.trim().length > 0;

  return (
    <div className="flex-1 overflow-y-auto"
      style={{ fontFamily: "-apple-system,BlinkMacSystemFont,'SF Pro Display',system-ui,sans-serif" }}>
      <div className="max-w-3xl mx-auto px-8 py-10">
        <div className="mb-8 flex items-end justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">Memory Inspector</h1>
            <p className="text-sm text-white/30 mt-1">
              {memories.length} memories for <span className="text-blue-400/70">{username}</span>
            </p>
          </div>
          <button onClick={loadMemories}
            className="text-[12px] text-white/30 hover:text-white/60 transition-colors px-3 py-1.5 rounded-lg hover:bg-white/[0.05]">
            Refresh
          </button>
        </div>

        {/* Search */}
        <div className="relative mb-8">
          <svg className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-white/20" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
          <input value={searchQuery} onChange={handleSearchChange}
            placeholder="Search memories by keyword or meaning…"
            className="w-full bg-white/[0.04] border border-white/[0.07] rounded-2xl pl-11 pr-4 py-3.5 text-[14px] text-white placeholder-white/20 focus:outline-none focus:border-blue-500/40 focus:bg-white/[0.06] transition-all" />
          {searching && (
            <span className="absolute right-4 top-1/2 -translate-y-1/2 text-[11px] text-white/25">searching…</span>
          )}
        </div>

        {showSearch && searchResults && (
          <div className="space-y-6 mb-10">
            <section>
              <div className="flex items-center gap-2 mb-3">
                <span className="w-1 h-1 rounded-full bg-emerald-500" />
                <span className="text-[11px] font-medium text-white/40 uppercase tracking-wider">Keyword</span>
                <span className="text-[11px] text-white/20">({searchResults.keyword.length})</span>
              </div>
              {searchResults.keyword.length === 0
                ? <p className="text-sm text-white/20 pl-3">No keyword matches</p>
                : searchResults.keyword.map((r) => (
                  <div key={r.id} className="bg-white/[0.03] border border-white/[0.05] rounded-2xl p-4 mb-2">
                    <div className="flex items-baseline gap-2 mb-2.5">
                      <span className="text-[11px] text-white/25 font-mono">{r.timestamp.slice(0, 10)}</span>
                      <span className="text-[13px] text-white/70 font-medium truncate">{r.query}</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {r.key_facts.map((f, i) => (
                        <span key={i} className="text-[11px] bg-emerald-500/10 text-emerald-300/70 border border-emerald-500/20 rounded-full px-2.5 py-0.5">{f}</span>
                      ))}
                    </div>
                  </div>
                ))}
            </section>
            <section>
              <div className="flex items-center gap-2 mb-3">
                <span className="w-1 h-1 rounded-full bg-violet-500" />
                <span className="text-[11px] font-medium text-white/40 uppercase tracking-wider">Semantic</span>
                <span className="text-[11px] text-white/20">({searchResults.semantic.length} · vector similarity)</span>
              </div>
              {searchResults.semantic.length === 0
                ? <p className="text-sm text-white/20 pl-3">No semantic matches</p>
                : searchResults.semantic.map((r, i) => (
                  <div key={i} className="bg-white/[0.03] border border-white/[0.05] rounded-2xl p-4 mb-2 flex items-center gap-4">
                    <span className="text-violet-400/60 font-mono text-sm shrink-0 w-12 text-right">{r.similarity}</span>
                    <span className="text-[13px] text-white/60">{r.fact}</span>
                  </div>
                ))}
            </section>
          </div>
        )}

        {!showSearch && (
          <div className="space-y-3">
            {memories.map((m) => (
              <div key={m.id} className="bg-white/[0.03] border border-white/[0.06] rounded-2xl p-5 hover:bg-white/[0.05] transition-colors">
                <div className="flex items-start justify-between gap-4 mb-3">
                  <div className="flex-1 min-w-0">
                    <div className="text-[11px] text-white/25 font-mono mb-1">
                      {new Date(m.timestamp).toLocaleString()}
                    </div>
                    <div className="text-[14px] text-white/75 font-medium truncate">{m.query}</div>
                  </div>
                  <div className="flex gap-2 shrink-0">
                    <button onClick={() => { setEditingId(m.id); setEditFacts(m.key_facts.join("\n")); }}
                      className="px-3 py-1.5 text-[11px] bg-white/[0.05] hover:bg-white/[0.09] text-white/50 rounded-lg transition-colors">
                      Edit
                    </button>
                    <button onClick={() => deleteMemory(m.id)}
                      className="px-3 py-1.5 text-[11px] bg-red-500/10 hover:bg-red-500/20 text-red-400/70 rounded-lg transition-colors">
                      Delete
                    </button>
                  </div>
                </div>

                {editingId === m.id ? (
                  <div className="mt-3">
                    <p className="text-[11px] text-white/25 mb-1.5">One fact per line</p>
                    <textarea
                      className="w-full bg-white/[0.05] border border-white/[0.08] rounded-xl p-3 text-[13px] text-white/70 font-mono focus:outline-none focus:border-blue-500/40 resize-none"
                      rows={4} value={editFacts} onChange={(e) => setEditFacts(e.target.value)} />
                    <div className="flex gap-2 mt-2">
                      <button onClick={() => saveEdit(m.id)}
                        className="px-4 py-1.5 text-[12px] bg-blue-500 hover:bg-blue-400 rounded-lg transition-colors font-medium">
                        Save
                      </button>
                      <button onClick={() => setEditingId(null)}
                        className="px-4 py-1.5 text-[12px] bg-white/[0.05] hover:bg-white/[0.09] text-white/50 rounded-lg transition-colors">
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-1.5 mt-3">
                    {m.key_facts.map((f, i) => (
                      <span key={i} className="px-2.5 py-1 bg-blue-500/[0.1] text-blue-300/70 text-[11px] rounded-full border border-blue-500/20">
                        {f}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {memories.length === 0 && (
              <div className="text-center py-20 text-white/20 text-sm">
                No memories yet — start chatting to build memory
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
