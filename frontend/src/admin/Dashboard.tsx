import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch } from '../api/client';

interface DashboardData {
  range: { from: string; to: string };
  kpis: {
    jobs_closed: number;
    jobs_total: number;
    claim_ready_pct: number;
    errors_caught_on_site: number;
    pending_approvals: number;
    avg_approval_turnaround_min: number;
    avg_response_latency_ms: number;
    p95_response_latency_ms: number;
    voice_sessions: number;
    interruptions_handled: number;
    corrections_handled: number;
    paid_revenue_inr: number;
    claim_value_inr: number;
    parts_consumed: number;
    estimated_hours_saved: number;
    time_saved_assumption_note: string;
    cost_per_job_inr: number;
    cost_assumption_note: string;
  };
  charts: {
    jobs_per_day: Array<{ date: string; count: number }>;
    jobs_per_engineer: Array<{ name: string; count: number }>;
    billing_split: Array<{ name: string; value: number }>;
    top_parts: Array<{ name: string; qty: number }>;
    issues_caught: Array<{ type: string; count: number }>;
  };
}

const COLORS = ['#2563eb', '#10b981', '#f59e0b', '#6366f1', '#ec4899'];

function isoOffset(days: number): string {
  const d = new Date(Date.now() - days * 86400_000);
  return d.toISOString().slice(0, 10);
}

export function Dashboard() {
  const today = isoOffset(0);
  const [fromDate, setFromDate] = useState(isoOffset(29));
  const [toDate, setToDate] = useState(today);

  const { data, isLoading, error } = useQuery({
    queryKey: ['dashboard', fromDate, toDate],
    queryFn: () => apiFetch<DashboardData>(`/api/reports/dashboard?from=${fromDate}&to=${toDate}`),
  });

  const setPreset = (days: number) => {
    setFromDate(isoOffset(days));
    setToDate(today);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Service Operations Dashboard</h1>
          <p className="text-xs text-slate-500">
            Real-time voice job closure, claim readiness, errors caught on site, and latency.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => setPreset(0)} className="px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs font-semibold">
            Today
          </button>
          <button type="button" onClick={() => setPreset(6)} className="px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs font-semibold">
            7 Days
          </button>
          <button type="button" onClick={() => setPreset(29)} className="px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs font-semibold">
            30 Days
          </button>
          <input
            type="date"
            value={fromDate}
            onChange={(e) => setFromDate(e.target.value)}
            aria-label="From date"
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
          />
          <input
            type="date"
            value={toDate}
            onChange={(e) => setToDate(e.target.value)}
            aria-label="To date"
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
          />
        </div>
      </div>

      {isLoading && <div className="text-sm text-slate-500">Loading KPIs...</div>}
      {error && <div className="text-sm text-red-600">Failed to load dashboard.</div>}

      {data && (
        <>
          {/* Primary KPI Cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <KpiCard label="Jobs Closed" value={String(data.kpis.jobs_closed)} sub={`${data.kpis.jobs_total} total active/closed`} tone="blue" />
            <KpiCard label="Claim-Ready (1st Submit)" value={`${data.kpis.claim_ready_pct}%`} sub="All required photos & serials" tone="emerald" />
            <KpiCard label="Errors Caught on Site" value={String(data.kpis.errors_caught_on_site)} sub="Expired warranty / duplicates / mismatches" tone="amber" />
            <KpiCard label="Pending Approvals" value={String(data.kpis.pending_approvals)} sub={`Avg turnaround ${data.kpis.avg_approval_turnaround_min} min`} tone="red" />
            <KpiCard
              label="Response Latency"
              value={`${(data.kpis.avg_response_latency_ms / 1000).toFixed(2)}s`}
              sub={`P95: ${(data.kpis.p95_response_latency_ms / 1000).toFixed(2)}s`}
            />
            <KpiCard
              label="Voice Sessions"
              value={String(data.kpis.voice_sessions)}
              sub={`${data.kpis.interruptions_handled} interruptions · ${data.kpis.corrections_handled} corrections`}
            />
            <KpiCard
              label="Revenue & Claims"
              value={`Rs ${(data.kpis.paid_revenue_inr + data.kpis.claim_value_inr).toLocaleString()}`}
              sub={`Paid Rs ${data.kpis.paid_revenue_inr.toFixed(0)} · Claims Rs ${data.kpis.claim_value_inr.toFixed(0)} · ${data.kpis.parts_consumed} parts`}
            />
            <KpiCard
              label="Est. Time Saved & Cost"
              value={`${data.kpis.estimated_hours_saved} hrs`}
              sub={`Rs ${data.kpis.cost_per_job_inr}/job · ${data.kpis.time_saved_assumption_note}`}
            />
          </div>

          {/* Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <ChartCard title="Jobs Closed Per Day">
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={data.charts.jobs_per_day}>
                  <CartesianGrid strokeDasharray="3 3" strokeOpacity={0.2} />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#2563eb" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </ChartCard>

            <ChartCard title="Jobs by Engineer">
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={data.charts.jobs_per_engineer}>
                  <CartesianGrid strokeDasharray="3 3" strokeOpacity={0.2} />
                  <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#10b981" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </ChartCard>

            <ChartCard title="Billing Type Split">
              <ResponsiveContainer width="100%" height={240}>
                <PieChart>
                  <Pie data={data.charts.billing_split} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={80} label>
                    {data.charts.billing_split.map((_, idx) => (
                      <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </ChartCard>

            <ChartCard title="Top Spare Parts & Issues Caught">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                <div>
                  <div className="font-semibold text-slate-500 mb-2">Top Parts Used</div>
                  <div className="space-y-1.5">
                    {data.charts.top_parts.length === 0 ? (
                      <div className="text-slate-400">No parts logged yet.</div>
                    ) : (
                      data.charts.top_parts.map((p) => (
                        <div key={p.name} className="flex justify-between bg-slate-50 dark:bg-slate-800 px-3 py-1.5 rounded-lg">
                          <span className="truncate">{p.name}</span>
                          <span className="font-bold ml-2">{p.qty}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
                <div>
                  <div className="font-semibold text-slate-500 mb-2">Issues Caught on Site</div>
                  <div className="space-y-1.5">
                    {data.charts.issues_caught.length === 0 ? (
                      <div className="text-slate-400">None flagged in range.</div>
                    ) : (
                      data.charts.issues_caught.map((i) => (
                        <div key={i.type} className="flex justify-between bg-amber-50 dark:bg-amber-950/40 px-3 py-1.5 rounded-lg">
                          <span className="truncate">{i.type}</span>
                          <span className="font-bold ml-2">{i.count}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>
            </ChartCard>
          </div>
        </>
      )}
    </div>
  );
}

function KpiCard({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: string;
  sub: string;
  tone?: 'blue' | 'emerald' | 'amber' | 'red';
}) {
  const toneCls = {
    blue: 'text-blue-600 dark:text-blue-400',
    emerald: 'text-emerald-600 dark:text-emerald-400',
    amber: 'text-amber-600 dark:text-amber-400',
    red: 'text-red-600 dark:text-red-400',
  }[tone || 'blue'];

  return (
    <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 shadow-sm">
      <div className="text-xs font-medium text-slate-500 dark:text-slate-400">{label}</div>
      <div className={`text-2xl font-bold mt-1 ${tone ? toneCls : ''}`}>{value}</div>
      <div className="text-[11px] text-slate-400 mt-1 leading-snug">{sub}</div>
    </div>
  );
}

function ChartCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 shadow-sm">
      <h2 className="text-sm font-bold mb-3">{title}</h2>
      {children}
    </div>
  );
}

