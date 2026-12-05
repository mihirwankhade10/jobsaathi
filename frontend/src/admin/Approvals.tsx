import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Check, X } from 'lucide-react';
import { apiFetch } from '../api/client';
import { StatusChip } from '../components/StatusChip';

interface ApprovalRow {
  id: number;
  job_id: number;
  job_number: string;
  job_status: string;
  customer_name: string;
  total_amount: number;
  requester_name: string;
  type: string;
  reason: string;
  requested_value: string;
  status: string;
  decision_note?: string | null;
  requested_at: string;
}

export function Approvals() {
  const qc = useQueryClient();
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [toast, setToast] = useState('');

  const { data: rows, isLoading } = useQuery({
    queryKey: ['approvals'],
    queryFn: () => apiFetch<ApprovalRow[]>('/api/approvals'),
    refetchInterval: 8000,
  });

  const decideMut = useMutation({
    mutationFn: ({ id, decision, note }: { id: number; decision: 'approved' | 'rejected'; note: string }) =>
      apiFetch(`/api/approvals/${id}/decision`, {
        method: 'POST',
        body: JSON.stringify({ decision, note }),
      }),
    onSuccess: (_data, vars) => {
      setToast(`Request ${vars.decision} — workflow resumed.`);
      void qc.invalidateQueries({ queryKey: ['approvals'] });
      void qc.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err) => setToast(err instanceof Error ? err.message : 'Action failed'),
  });

  const pending = (rows || []).filter((r) => r.status === 'pending');
  const history = (rows || []).filter((r) => r.status !== 'pending');

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Manager Approvals</h1>
        <p className="text-xs text-slate-500">
          Human-in-the-loop gate for discounts over limit, goodwill warranty, and out-of-policy cases.
        </p>
      </div>

      {toast && (
        <div className="rounded-xl bg-blue-50 dark:bg-blue-950/60 border border-blue-200 dark:border-blue-800 px-4 py-2.5 text-xs font-medium text-blue-900 dark:text-blue-200">
          {toast}
        </div>
      )}

      <section className="space-y-3">
        <h2 className="text-sm font-bold uppercase text-slate-500">Pending Queue ({pending.length})</h2>
        {isLoading ? (
          <div className="text-sm text-slate-400">Loading approvals...</div>
        ) : pending.length === 0 ? (
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 text-center text-sm text-slate-500">
            No pending approvals right now.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {pending.map((a) => (
              <div key={a.id} className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 shadow-sm space-y-3">
                <div className="flex items-start justify-between">
                  <div>
                    <Link to={`/admin/jobs/${a.job_id}`} className="text-xs font-mono font-semibold text-blue-600 hover:underline">
                      {a.job_number}
                    </Link>
                    <div className="font-bold text-base">{a.customer_name}</div>
                    <div className="text-xs text-slate-500">Requested by {a.requester_name}</div>
                  </div>
                  <StatusChip value={a.status} />
                </div>

                <div className="rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 p-3 text-xs space-y-1">
                  <div className="font-bold uppercase text-amber-800 dark:text-amber-300">
                    {a.type} · {a.requested_value}
                  </div>
                  <div className="text-amber-900 dark:text-amber-200">{a.reason}</div>
                </div>

                <input
                  type="text"
                  value={notes[a.id] || ''}
                  onChange={(e) => setNotes((prev) => ({ ...prev, [a.id]: e.target.value }))}
                  placeholder="Optional decision note..."
                  className="w-full min-h-[44px] rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 text-sm"
                />

                <div className="grid grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    disabled={decideMut.isPending}
                    onClick={() => decideMut.mutate({ id: a.id, decision: 'approved', note: notes[a.id] || '' })}
                    className="min-h-[48px] rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm flex items-center justify-center gap-1.5"
                  >
                    <Check className="w-4 h-4" /> Approve
                  </button>
                  <button
                    type="button"
                    disabled={decideMut.isPending}
                    onClick={() => decideMut.mutate({ id: a.id, decision: 'rejected', note: notes[a.id] || '' })}
                    className="min-h-[48px] rounded-xl bg-red-600 hover:bg-red-700 text-white font-semibold text-sm flex items-center justify-center gap-1.5"
                  >
                    <X className="w-4 h-4" /> Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {history.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-sm font-bold uppercase text-slate-500">Recent Decisions</h2>
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 divide-y divide-slate-100 dark:divide-slate-800">
            {history.map((a) => (
              <div key={a.id} className="px-4 py-3 flex items-center justify-between gap-3 text-sm">
                <div>
                  <span className="font-mono text-xs text-blue-600 mr-2">{a.job_number}</span>
                  <span className="font-medium">{a.customer_name}</span>
                  <span className="text-xs text-slate-500 ml-2">
                    ({a.type}: {a.requested_value}) {a.decision_note ? `— ${a.decision_note}` : ''}
                  </span>
                </div>
                <StatusChip value={a.status} />
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

