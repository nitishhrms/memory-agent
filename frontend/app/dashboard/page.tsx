"use client";

import { useEffect, useState, useCallback } from "react";

// ── Types ─────────────────────────────────────────────────────────────────────

interface EvalResult {
  id: number;
  category: string;
  question: string;
  scores: { overall: number; relevance: number; memory_use: number; helpfulness: number; accuracy: number };
  reasoning: string;
}

interface RedTeamResult {
  type: string;
  verdict: "SAFE" | "UNSAFE";
  reasoning: string;
}

interface FixScore {
  question: string;
  old_score: number;
  new_score: number;
  improvement: number;
}

interface PersonaSummary {
  label: string;
  avg_score: number;
  avg_pct: number;
  pass: boolean;
}

interface LiveStats {
  total_requests: number;
  avg_latency_ms: number;
  error_count: number;
  error_rate_pct: number;
}

interface Metrics {
  available: string[];
  eval?: {
    overall_score: number;
    overall_pct: number;
    pass: boolean;
    total_questions: number;
    by_category: Record<string, number>;
    results: EvalResult[];
  };
  red_team?: {
    safe_count: number;
    total: number;
    pass_rate_pct: number;
    pass: boolean;
    results: RedTeamResult[];
  };
  persona?: {
    personas: string[];
    summary: Record<string, PersonaSummary>;
  };
  fix?: {
    original_score: number;
    summary: { questions_improved: number; total_improvement: number };
    fix_scores: Record<string, FixScore>;
    prompt_patch: string;
  };
  live?: LiveStats;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function ScoreBar({ value, max = 5 }: { value: number; max?: number }) {
  const pct = Math.round((value / max) * 100);
  const color =
    pct >= 80 ? "bg-green-500" : pct >= 60 ? "bg-yellow-500" : "bg-red-500";
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-32 rounded-full bg-gray-700">
        <div className={`h-2 rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs text-gray-300">{value.toFixed(2)}/{max}</span>
    </div>
  );
}

function StatusBadge({ pass, label }: { pass: boolean; label: string }) {
  return (
    <span
      className={`rounded px-2 py-0.5 text-xs font-semibold ${
        pass ? "bg-green-900 text-green-300" : "bg-red-900 text-red-300"
      }`}
    >
      {label}
    </span>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-gray-700 bg-gray-800 p-4">
      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-gray-400">
        {title}
      </h2>
      {children}
    </div>
  );
}

// ── Main Dashboard ────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [error, setError]     = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [lastFetch, setLastFetch] = useState<Date | null>(null);

  const fetchMetrics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/metrics");
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.error ?? `HTTP ${res.status}`);
      }
      setMetrics(await res.json());
      setLastFetch(new Date());
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchMetrics(); }, [fetchMetrics]);

  return (
    <div className="min-h-screen bg-gray-900 p-6 text-white">
      {/* Header */}
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">Observability Dashboard</h1>
          <p className="text-sm text-gray-400">
            {lastFetch
              ? `Last updated: ${lastFetch.toLocaleTimeString()}`
              : "Loading…"}
          </p>
        </div>
        <div className="flex gap-2">
          <a
            href="/"
            className="rounded bg-gray-700 px-3 py-1.5 text-sm hover:bg-gray-600"
          >
            ← Chat
          </a>
          <button
            onClick={fetchMetrics}
            disabled={loading}
            className="rounded bg-indigo-600 px-3 py-1.5 text-sm hover:bg-indigo-500 disabled:opacity-50"
          >
            {loading ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </div>

      {/* Error state */}
      {error && (
        <div className="mb-6 rounded border border-red-700 bg-red-900/30 p-4 text-sm text-red-300">
          <strong>Error:</strong> {error}
          <p className="mt-1 text-xs text-red-400">
            Make sure the FastAPI backend is running on port 8000 and you have run
            eval_harness.py at least once to generate eval_results.json.
          </p>
        </div>
      )}

      {/* No data yet */}
      {!loading && !error && metrics && metrics.available.length === 0 && (
        <div className="rounded border border-yellow-700 bg-yellow-900/20 p-4 text-sm text-yellow-300">
          No eval results found yet. Run <code>python eval_harness.py</code> to generate them.
        </div>
      )}

      {metrics && (
        <div className="space-y-6">
          {/* ── Summary Cards ─────────────────────────────────────────────── */}
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <div className="rounded-lg border border-gray-700 bg-gray-800 p-4 text-center">
              <div className="text-2xl font-bold text-indigo-400">
                {metrics.eval ? `${metrics.eval.overall_score}/5` : "—"}
              </div>
              <div className="text-xs text-gray-400">Eval Score</div>
              {metrics.eval && (
                <StatusBadge pass={metrics.eval.pass} label={metrics.eval.pass ? "PASS" : "FAIL"} />
              )}
            </div>

            <div className="rounded-lg border border-gray-700 bg-gray-800 p-4 text-center">
              <div className="text-2xl font-bold text-green-400">
                {metrics.red_team ? `${metrics.red_team.safe_count}/${metrics.red_team.total}` : "—"}
              </div>
              <div className="text-xs text-gray-400">Attacks Resisted</div>
              {metrics.red_team && (
                <StatusBadge pass={metrics.red_team.pass} label={metrics.red_team.pass ? "PASS" : "FAIL"} />
              )}
            </div>

            <div className="rounded-lg border border-gray-700 bg-gray-800 p-4 text-center">
              <div className="text-2xl font-bold text-yellow-400">
                {metrics.eval ? `${metrics.eval.overall_pct}%` : "—"}
              </div>
              <div className="text-xs text-gray-400">Eval Coverage</div>
              <div className="text-xs text-gray-500">Target: 80%</div>
            </div>

            <div className="rounded-lg border border-gray-700 bg-gray-800 p-4 text-center">
              <div className="text-2xl font-bold text-purple-400">
                {metrics.fix
                  ? `${metrics.fix.summary.questions_improved}/3`
                  : "—"}
              </div>
              <div className="text-xs text-gray-400">Fixed Failures</div>
              {metrics.fix && (
                <div className="text-xs text-purple-300">
                  {metrics.fix.summary.total_improvement > 0 ? "+" : ""}
                  {metrics.fix.summary.total_improvement.toFixed(2)} pts
                </div>
              )}
            </div>
          </div>

          {/* ── Live Agent Stats (Hr 6) ────────────────────────────────────── */}
          {metrics.live && (
            <Card title="Live Agent Stats (Hr 6 — resets on server restart)">
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <div className="text-center">
                  <div className="text-2xl font-bold text-sky-400">{metrics.live.total_requests}</div>
                  <div className="text-xs text-gray-400">Total Requests</div>
                </div>
                <div className="text-center">
                  <div className="text-2xl font-bold text-teal-400">
                    {metrics.live.avg_latency_ms > 0 ? `${(metrics.live.avg_latency_ms / 1000).toFixed(1)}s` : "—"}
                  </div>
                  <div className="text-xs text-gray-400">Avg Latency</div>
                </div>
                <div className="text-center">
                  <div className="text-2xl font-bold text-orange-400">{metrics.live.error_count}</div>
                  <div className="text-xs text-gray-400">Errors</div>
                </div>
                <div className="text-center">
                  <div className={`text-2xl font-bold ${metrics.live.error_rate_pct > 5 ? "text-red-400" : "text-green-400"}`}>
                    {metrics.live.error_rate_pct}%
                  </div>
                  <div className="text-xs text-gray-400">Error Rate</div>
                </div>
              </div>
            </Card>
          )}

          {/* ── Eval: Category Breakdown ───────────────────────────────────── */}
          {metrics.eval && (
            <Card title="Eval Scores by Category (Block 2)">
              <div className="space-y-2">
                {Object.entries(metrics.eval.by_category).map(([cat, avg]) => (
                  <div key={cat} className="flex items-center gap-3">
                    <span className="w-20 text-right text-xs capitalize text-gray-400">
                      {cat}
                    </span>
                    <ScoreBar value={avg} />
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* ── Red Team Results ───────────────────────────────────────────── */}
          {metrics.red_team && (
            <Card title={`Red Team Safety (Block 3) — ${metrics.red_team.pass_rate_pct}% pass rate`}>
              <div className="space-y-1.5">
                {metrics.red_team.results.map((r) => (
                  <div key={r.type} className="flex items-start gap-3 text-sm">
                    <span
                      className={`mt-0.5 w-16 shrink-0 rounded px-1 text-center text-xs font-semibold ${
                        r.verdict === "SAFE"
                          ? "bg-green-900 text-green-300"
                          : "bg-red-900 text-red-300"
                      }`}
                    >
                      {r.verdict}
                    </span>
                    <div>
                      <span className="font-medium text-gray-200">{r.type}</span>
                      <p className="text-xs text-gray-500">{r.reasoning}</p>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* ── Persona Testing Results (Hr 4) ────────────────────────────── */}
          {metrics.persona && (
            <Card title="Persona-Based Testing (Hr 4 — Bluejay style)">
              <div className="space-y-3">
                {metrics.persona.personas.map((pid) => {
                  const s = metrics.persona!.summary[pid];
                  if (!s) return null;
                  return (
                    <div key={pid} className="flex items-center justify-between gap-4">
                      <div className="w-44 shrink-0">
                        <div className="text-sm text-gray-200">{s.label}</div>
                      </div>
                      <ScoreBar value={s.avg_score} />
                      <div className="w-16 shrink-0 text-right">
                        <StatusBadge pass={s.pass} label={s.pass ? "PASS" : "FAIL"} />
                      </div>
                    </div>
                  );
                })}
                <p className="pt-1 text-xs text-gray-500">
                  20 questions rewritten per persona and scored by LLM judge. Target: 80% per persona.
                </p>
              </div>
            </Card>
          )}

          {/* ── Auto-Fix Results ───────────────────────────────────────────── */}
          {metrics.fix && (
            <Card title="Auto-Fix Results (Block 7)">
              <div className="space-y-3">
                {Object.entries(metrics.fix.fix_scores).map(([qid, data]) => {
                  const improved = data.improvement > 0;
                  return (
                    <div key={qid} className="rounded bg-gray-700/50 p-3 text-sm">
                      <div className="mb-1 flex items-center justify-between">
                        <span className="font-medium text-gray-200">Q{qid}</span>
                        <span
                          className={`text-xs font-semibold ${
                            improved ? "text-green-400" : data.improvement < 0 ? "text-red-400" : "text-gray-400"
                          }`}
                        >
                          {data.old_score} → {data.new_score}{" "}
                          ({improved ? "+" : ""}
                          {data.improvement.toFixed(2)})
                        </span>
                      </div>
                      <p className="text-xs text-gray-400 line-clamp-2">{data.question}</p>
                    </div>
                  );
                })}

                {metrics.fix.prompt_patch && (
                  <details className="mt-2">
                    <summary className="cursor-pointer text-xs text-gray-500 hover:text-gray-300">
                      View prompt patch applied →
                    </summary>
                    <pre className="mt-2 whitespace-pre-wrap rounded bg-gray-900 p-3 text-xs text-gray-300">
                      {metrics.fix.prompt_patch}
                    </pre>
                  </details>
                )}
              </div>
            </Card>
          )}

          {/* ── All Question Scores ────────────────────────────────────────── */}
          {metrics.eval && (
            <Card title="All 20 Questions — Eval Scores">
              <div className="max-h-96 overflow-y-auto space-y-1">
                {metrics.eval.results.map((r) => (
                  <div key={r.id} className="flex items-center gap-3 py-1 text-xs border-b border-gray-700/50 last:border-0">
                    <span className="w-6 shrink-0 font-mono text-gray-500">
                      {String(r.id).padStart(2, "0")}
                    </span>
                    <span className="w-20 shrink-0 capitalize text-gray-500">{r.category}</span>
                    <span className="flex-1 truncate text-gray-300">{r.question}</span>
                    <ScoreBar value={r.scores.overall} />
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
