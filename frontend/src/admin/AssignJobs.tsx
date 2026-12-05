import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { ClipboardList, UserCheck } from 'lucide-react';
import { apiFetch } from '../api/client';
import { StatusChip } from '../components/StatusChip';

interface UserRow {
  id: number;
  name: string;
  phone?: string | null;
  role: string;
  preferred_language: string;
  active: boolean;
  jobs_total: number;
  jobs_closed: number;
}

interface CustomerRow {
  id: number;
  name: string;
  phone: string;
  city: string;
  assets: Array<{
    id: number;
    model: string;
    category: string;
    serial_number: string;
    warranty_end: string;
    amc_active: boolean;
  }>;
}

interface AdminJobRow {
  id: number;
  job_number: string;
  engineer_id: number;
  engineer_name: string;
  customer_name: string;
  asset_serial: string;
  product_model: string;
  status: string;
  issue_description?: string;
  started_at: string;
}

export function AssignJobs() {
  const qc = useQueryClient();
  const [searchParams] = useSearchParams();
  const initialEngId = searchParams.get('engineerId') || '';

  const [engineerId, setEngineerId] = useState(initialEngId);
  const [customerId, setCustomerId] = useState('');
  const [assetId, setAssetId] = useState('');
  const [issue, setIssue] = useState('');
  const [toast, setToast] = useState('');

  const { data: users } = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => apiFetch<UserRow[]>('/api/admin/users'),
  });

  const { data: customers } = useQuery({
    queryKey: ['admin-customers-all'],
    queryFn: () => apiFetch<CustomerRow[]>('/api/admin/customers'),
  });

  const { data: openJobsData } = useQuery({
    queryKey: ['admin-open-jobs'],
    queryFn: () => apiFetch<{ items: AdminJobRow[]; total: number }>('/api/admin/jobs?status_filter=draft&page_size=50'),
  });

  const engineers = (users || []).filter((u) => u.active && u.role === 'engineer');
  const selectedCustomer = (customers || []).find((c) => String(c.id) === customerId);
  const assets = selectedCustomer?.assets || [];

  useEffect(() => {
    if (!engineerId && engineers.length > 0) {
      setEngineerId(String(engineers[0].id));
    }
  }, [engineerId, engineers]);

  useEffect(() => {
    if (!customerId && customers && customers.length > 0) {
      setCustomerId(String(customers[0].id));
    }
  }, [customerId, customers]);

  useEffect(() => {
    if (assets.length > 0) {
      setAssetId(String(assets[0].id));
    } else {
      setAssetId('');
    }
  }, [customerId, assets.length]);

  const assignMut = useMutation({
    mutationFn: () =>
      apiFetch<{ job_number: string; engineer_name: string }>('/api/admin/jobs', {
        method: 'POST',
        body: JSON.stringify({
          engineer_id: Number(engineerId),
          customer_id: Number(customerId),
          asset_id: assetId ? Number(assetId) : null,
          issue_description: issue,
        }),
      }),
    onSuccess: (res) => {
      setIssue('');
      setToast(`Assigned ${res.job_number} to ${res.engineer_name}.`);
      void qc.invalidateQueries({ queryKey: ['admin-open-jobs'] });
      void qc.invalidateQueries({ queryKey: ['admin-jobs'] });
      void qc.invalidateQueries({ queryKey: ['admin-users'] });
    },
    onError: (err) => setToast(err instanceof Error ? err.message : 'Failed to assign job'),
  });

  const reassignMut = useMutation({
    mutationFn: ({ jobId, newEngineerId }: { jobId: number; newEngineerId: number }) =>
      apiFetch<{ job_number: string; engineer_name: string }>(`/api/admin/jobs/${jobId}/assign`, {
        method: 'PATCH',
        body: JSON.stringify({ engineer_id: newEngineerId }),
      }),
    onSuccess: (res) => {
      setToast(`Reassigned ${res.job_number} to ${res.engineer_name}.`);
      void qc.invalidateQueries({ queryKey: ['admin-open-jobs'] });
      void qc.invalidateQueries({ queryKey: ['admin-jobs'] });
    },
    onError: (err) => setToast(err instanceof Error ? err.message : 'Failed to reassign'),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <ClipboardList className="w-6 h-6 text-blue-600" /> Assign Jobs to Engineers
        </h1>
        <p className="text-xs text-slate-500">
          Create and dispatch field service jobs; assigned jobs immediately appear in the engineer&apos;s mobile app.
        </p>
      </div>

      {toast && (
        <div className="rounded-xl bg-blue-50 dark:bg-blue-950/50 border border-blue-200 dark:border-blue-800 px-4 py-2.5 text-xs font-medium text-blue-900 dark:text-blue-200">
          {toast}
        </div>
      )}

      {/* Assign New Job Form */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          assignMut.mutate();
        }}
        className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-4 shadow-sm"
      >
        <h2 className="text-sm font-bold">New Job Assignment</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label htmlFor="assign-engineer" className="block text-xs font-semibold text-slate-500 mb-1">
              Engineer / Worker
            </label>
            <select
              id="assign-engineer"
              value={engineerId}
              onChange={(e) => setEngineerId(e.target.value)}
              required
              className="w-full px-3 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm"
            >
              {engineers.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.preferred_language} · {u.jobs_total - u.jobs_closed} open)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="assign-customer" className="block text-xs font-semibold text-slate-500 mb-1">
              Customer
            </label>
            <select
              id="assign-customer"
              value={customerId}
              onChange={(e) => setCustomerId(e.target.value)}
              required
              className="w-full px-3 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm"
            >
              {(customers || []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.city} · {c.phone})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="assign-asset" className="block text-xs font-semibold text-slate-500 mb-1">
              Installed Unit / Serial
            </label>
            <select
              id="assign-asset"
              value={assetId}
              onChange={(e) => setAssetId(e.target.value)}
              required
              className="w-full px-3 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm"
            >
              {assets.length === 0 ? (
                <option value="">No registered assets</option>
              ) : (
                assets.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.category} · {a.model} ({a.serial_number})
                  </option>
                ))
              )}
            </select>
          </div>
        </div>

        <div>
          <label htmlFor="assign-issue" className="block text-xs font-semibold text-slate-500 mb-1">
            Reported Issue / Visit Instructions
          </label>
          <input
            id="assign-issue"
            type="text"
            value={issue}
            onChange={(e) => setIssue(e.target.value)}
            placeholder="e.g. Split AC cooling kam hai, outdoor compressor check karna hai"
            className="w-full px-3 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm"
          />
        </div>

        <button
          type="submit"
          disabled={assignMut.isPending || !engineerId || !customerId || !assetId}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold disabled:opacity-50"
        >
          <UserCheck className="w-4 h-4" /> {assignMut.isPending ? 'Assigning...' : 'Assign Job'}
        </button>
      </form>

      {/* Open Assigned Jobs Queue */}
      <div className="space-y-3">
        <h2 className="text-sm font-bold uppercase text-slate-500">
          Open Assigned Jobs ({openJobsData?.items.length ?? 0})
        </h2>
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 dark:border-slate-800 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Job #</th>
                <th className="px-4 py-3">Customer / Unit</th>
                <th className="px-4 py-3">Issue</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Assigned Engineer (Reassign)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {!openJobsData || openJobsData.items.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-slate-400">
                    No open draft jobs right now.
                  </td>
                </tr>
              ) : (
                openJobsData.items.map((j) => (
                  <tr key={j.id}>
                    <td className="px-4 py-3 font-mono text-xs font-semibold">
                      <Link to={`/admin/jobs/${j.id}`} className="text-blue-600 hover:underline">
                        {j.job_number}
                      </Link>
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium">{j.customer_name}</div>
                      <div className="text-xs text-slate-500">
                        {j.product_model} · {j.asset_serial}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-300 max-w-xs truncate">
                      {j.issue_description || '—'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusChip value={j.status} />
                    </td>
                    <td className="px-4 py-3">
                      <select
                        aria-label={`Reassign ${j.job_number}`}
                        value={j.engineer_id}
                        onChange={(e) =>
                          reassignMut.mutate({ jobId: j.id, newEngineerId: Number(e.target.value) })
                        }
                        className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs font-medium"
                      >
                        {engineers.map((eng) => (
                          <option key={eng.id} value={eng.id}>
                            {eng.name}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

