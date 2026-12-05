import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { apiFetch } from '../api/client';
import { StatusChip } from '../components/StatusChip';

interface AuditRow {
  id: number;
  job_id?: number | null;
  actor: string;
  action_type: string;
  status: string;
  duration_ms: number;
  created_at: string;
  output: Record<string, unknown>;
}

export function AuditLog() {
  const [actor, setActor] = useState('');
  const params = actor ? `?actor=${encodeURIComponent(actor)}` : '';
  const { data: rows } = useQuery({
    queryKey: ['admin-audit', actor],
    queryFn: () => apiFetch<AuditRow[]>(`/api/admin/audit-log${params}`),
  });

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Audit Log</h1>
        <select
          value={actor}
          onChange={(e) => setActor(e.target.value)}
          className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
        >
          <option value="">All Actors</option>
          <option value="agent">Agent</option>
          <option value="engineer">Engineer</option>
          <option value="manager">Manager</option>
          <option value="system">System</option>
        </select>
      </div>

      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 dark:border-slate-800 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Time</th>
              <th className="px-4 py-3">Actor</th>
              <th className="px-4 py-3">Action</th>
              <th className="px-4 py-3">Job</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3 text-right">Duration</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {(rows || []).map((a) => (
              <tr key={a.id}>
                <td className="px-4 py-2.5 text-xs text-slate-500 font-mono">{a.created_at.slice(11, 19)}</td>
                <td className="px-4 py-2.5 text-xs capitalize">{a.actor}</td>
                <td className="px-4 py-2.5 font-mono text-xs font-semibold">{a.action_type}</td>
                <td className="px-4 py-2.5 text-xs">
                  {a.job_id ? (
                    <Link to={`/admin/jobs/${a.job_id}`} className="text-blue-600 hover:underline">
                      Job #{a.job_id}
                    </Link>
                  ) : (
                    '—'
                  )}
                </td>
                <td className="px-4 py-2.5">
                  <StatusChip value={a.status === 'done' ? 'approved' : 'rejected'} label={a.status} />
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-xs text-slate-500">{a.duration_ms} ms</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

