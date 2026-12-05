import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Download, Search } from 'lucide-react';
import { apiFetch, getStoredToken } from '../api/client';
import { StatusChip } from '../components/StatusChip';

interface AdminJobRow {
  id: number;
  job_number: string;
  engineer_name: string;
  customer_name: string;
  asset_serial: string;
  product_model: string;
  status: string;
  warranty_decision?: string | null;
  billing_type?: string | null;
  total_amount: number;
  claim_ready: boolean;
  errors_caught_count: number;
  started_at: string;
  is_seeded: boolean;
}

export function Jobs() {
  const [q, setQ] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [billingFilter, setBillingFilter] = useState('');
  const [page, setPage] = useState(1);

  const params = new URLSearchParams({ page: String(page), page_size: '20' });
  if (q) params.set('q', q);
  if (statusFilter) params.set('status_filter', statusFilter);
  if (billingFilter) params.set('billing_type', billingFilter);

  const { data, isLoading } = useQuery({
    queryKey: ['admin-jobs', q, statusFilter, billingFilter, page],
    queryFn: () => apiFetch<{ items: AdminJobRow[]; total: number }>(`/api/admin/jobs?${params.toString()}`),
  });

  const downloadCsv = async () => {
    const token = getStoredToken();
    const resp = await fetch('/api/reports/jobs.csv', {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'jobsaathi_jobs.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <h1 className="text-2xl font-bold">Jobs</h1>
        <div className="flex items-center gap-2">
          <Link
            to="/admin/assign"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold"
          >
            + Assign Job
          </Link>
          <button
            type="button"
            onClick={() => void downloadCsv()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs font-semibold"
          >
            <Download className="w-4 h-4" /> Export CSV
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-2.5">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            placeholder="Search job #, customer, engineer, serial..."
            className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
        >
          <option value="">All statuses</option>
          <option value="draft">Draft</option>
          <option value="proposed">Proposed</option>
          <option value="closed">Closed</option>
          <option value="closed_pending_approval">Pending Approval</option>
          <option value="cancelled">Cancelled</option>
        </select>
        <select
          value={billingFilter}
          onChange={(e) => {
            setBillingFilter(e.target.value);
            setPage(1);
          }}
          className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
        >
          <option value="">All billing</option>
          <option value="paid">Paid</option>
          <option value="warranty_claim">Warranty Claim</option>
          <option value="amc">AMC</option>
        </select>
      </div>

      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 dark:border-slate-800 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Job #</th>
              <th className="px-4 py-3">Customer / Unit</th>
              <th className="px-4 py-3">Engineer</th>
              <th className="px-4 py-3">Warranty</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3 text-right">Amount</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {isLoading ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-slate-400">
                  Loading jobs...
                </td>
              </tr>
            ) : !data || data.items.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-slate-400">
                  No jobs match your filters.
                </td>
              </tr>
            ) : (
              data.items.map((j) => (
                <tr key={j.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="px-4 py-3 font-mono text-xs font-semibold">
                    <Link to={`/admin/jobs/${j.id}`} className="text-blue-600 hover:underline">
                      {j.job_number}
                    </Link>
                    {j.is_seeded && (
                      <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-500">
                        seeded
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-medium">{j.customer_name}</div>
                    <div className="text-xs text-slate-500">
                      {j.product_model} · {j.asset_serial}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs">{j.engineer_name}</td>
                  <td className="px-4 py-3">
                    {j.warranty_decision ? <StatusChip value={j.warranty_decision} /> : <span className="text-xs text-slate-400">—</span>}
                  </td>
                  <td className="px-4 py-3">
                    <StatusChip value={j.status} />
                  </td>
                  <td className="px-4 py-3 text-right font-semibold">
                    {j.billing_type === 'warranty_claim' ? 'Warranty' : `Rs ${j.total_amount.toFixed(0)}`}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {data && data.total > 20 && (
        <div className="flex items-center justify-between text-xs text-slate-500">
          <span>
            Showing page {page} of {Math.ceil(data.total / 20)} ({data.total} jobs)
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 disabled:opacity-40"
            >
              Prev
            </button>
            <button
              type="button"
              disabled={page * 20 >= data.total}
              onClick={() => setPage((p) => p + 1)}
              className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

