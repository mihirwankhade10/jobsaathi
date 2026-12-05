import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Sparkles } from 'lucide-react';
import { apiFetch } from '../api/client';

interface EngineerReportRow {
  id: number;
  name: string;
  preferred_language: string;
  today_closed: number;
  month_closed: number;
  total_closed: number;
  claim_ready_pct: number;
  revenue_recorded: number;
}

interface DailySummaryRow {
  id: number;
  date: string;
  scope: string;
  text: string;
  metrics: Record<string, unknown>;
}

export function ReportsSummaries() {
  const qc = useQueryClient();

  const { data: engineers } = useQuery({
    queryKey: ['reports-engineers'],
    queryFn: () => apiFetch<EngineerReportRow[]>('/api/reports/engineers'),
  });

  const { data: summaries } = useQuery({
    queryKey: ['reports-summaries'],
    queryFn: () => apiFetch<DailySummaryRow[]>('/api/reports/daily-summaries'),
  });

  const genMut = useMutation({
    mutationFn: () => apiFetch('/api/reports/daily-summary', { method: 'POST', body: JSON.stringify({}) }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['reports-summaries'] }),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Reports &amp; Daily Summaries</h1>
          <p className="text-xs text-slate-500">
            Daily summaries are generated strictly from DB facts as a free by-product of voice job closure.
          </p>
        </div>
        <button
          type="button"
          onClick={() => genMut.mutate()}
          disabled={genMut.isPending}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 text-white text-xs font-semibold"
        >
          <Sparkles className="w-4 h-4" /> {genMut.isPending ? 'Generating...' : 'Generate Now'}
        </button>
      </div>

      {/* Engineer Rollup */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 dark:border-slate-800 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Engineer</th>
              <th className="px-4 py-3">Language</th>
              <th className="px-4 py-3 text-right">Today</th>
              <th className="px-4 py-3 text-right">This Month</th>
              <th className="px-4 py-3 text-right">Claim-Ready %</th>
              <th className="px-4 py-3 text-right">Paid Revenue</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {(engineers || []).map((e) => (
              <tr key={e.id}>
                <td className="px-4 py-3 font-semibold">{e.name}</td>
                <td className="px-4 py-3 text-xs">{e.preferred_language}</td>
                <td className="px-4 py-3 text-right">{e.today_closed}</td>
                <td className="px-4 py-3 text-right">{e.month_closed}</td>
                <td className="px-4 py-3 text-right font-semibold text-emerald-600">{e.claim_ready_pct}%</td>
                <td className="px-4 py-3 text-right font-semibold">Rs {e.revenue_recorded.toFixed(0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Daily Summaries */}
      <section className="space-y-3">
        <h2 className="text-sm font-bold uppercase text-slate-500">Generated Daily Summaries</h2>
        <div className="space-y-3">
          {(summaries || []).map((s) => (
            <div key={s.id} className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 space-y-1.5">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span className="font-bold text-blue-600">{s.date} · {s.scope.toUpperCase()}</span>
                <span>Jobs closed: {String(s.metrics?.jobs_closed ?? 0)}</span>
              </div>
              <p className="text-sm text-slate-800 dark:text-slate-200 leading-relaxed">{s.text}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

