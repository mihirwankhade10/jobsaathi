import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { apiFetch } from '../api/client';
import { StatusChip } from '../components/StatusChip';

interface JobItem {
  id: number;
  job_number: string;
  customer_name: string;
  product_model: string;
  asset_serial: string;
  status: string;
  warranty_decision?: string | null;
  billing_type?: string | null;
  total_amount: number;
  started_at: string;
}

export function History() {
  const [filter, setFilter] = useState<'all' | 'today' | 'week'>('all');
  const { data: jobs, isLoading } = useQuery({
    queryKey: ['engineer-jobs', filter],
    queryFn: () => apiFetch<JobItem[]>(`/api/engineer/jobs?scope=${filter === 'today' ? 'today' : 'all'}`),
  });

  const now = Date.now();
  const filtered = (jobs || []).filter((j) => {
    if (filter !== 'week') return true;
    return now - new Date(j.started_at).getTime() <= 7 * 86400_000;
  });

  return (
    <div className="p-4 space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-bold">Job History</h1>
        <div className="flex gap-1 bg-slate-200 dark:bg-slate-800 p-1 rounded-xl text-xs">
          {(['today', 'week', 'all'] as const).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`px-3 py-1.5 rounded-lg font-semibold capitalize transition ${
                filter === f ? 'bg-white dark:bg-slate-900 shadow-sm text-blue-600' : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              {f === 'week' ? 'This Week' : f}
            </button>
          ))}
        </div>
      </div>

      {isLoading ? (
        <div className="text-sm text-slate-500">Loading jobs...</div>
      ) : filtered.length === 0 ? (
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 text-center text-sm text-slate-500">
          No jobs found for this period.
        </div>
      ) : (
        <div className="space-y-2.5">
          {filtered.map((j) => (
            <Link
              key={j.id}
              to={`/app/jobs/${j.id}`}
              className="block rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 space-y-1.5 hover:border-blue-400 transition"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-mono text-slate-500">{j.job_number}</span>
                <StatusChip value={j.status} />
              </div>
              <div className="font-semibold text-sm">{j.customer_name}</div>
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>
                  {j.product_model} · {j.asset_serial}
                </span>
                <span className="font-semibold text-slate-800 dark:text-slate-200">
                  {j.billing_type === 'warranty_claim' ? 'Warranty' : `Rs ${j.total_amount.toFixed(0)}`}
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

