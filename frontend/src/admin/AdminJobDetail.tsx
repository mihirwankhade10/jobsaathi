import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, FileCheck, ShieldAlert } from 'lucide-react';
import { apiFetch } from '../api/client';
import { JobDraft } from '../audio/ws';
import { MockBadge, StatusChip } from '../components/StatusChip';

interface AdminJobDetailPayload {
  job: JobDraft & {
    engineer_name: string;
    language_used: string;
    started_at: string;
    closed_at?: string | null;
    mock_integrations: string[];
  };
  actions: Array<{
    id: number;
    actor: string;
    action_type: string;
    input: Record<string, unknown>;
    output: Record<string, unknown>;
    status: string;
    duration_ms: number;
    created_at: string;
  }>;
  transcripts: Array<{
    id: number;
    speaker: string;
    text: string;
    created_at: string;
  }>;
}

export function AdminJobDetail() {
  const { id } = useParams();
  const { data, isLoading } = useQuery({
    queryKey: ['admin-job', id],
    queryFn: () => apiFetch<AdminJobDetailPayload>(`/api/admin/jobs/${id}`),
  });

  if (isLoading) return <div className="text-sm text-slate-500">Loading job record...</div>;
  if (!data) return <div className="text-sm text-red-600">Job not found.</div>;

  const { job, actions, transcripts } = data;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link to="/admin/jobs" className="inline-flex items-center gap-1.5 text-sm font-semibold text-blue-600">
          <ArrowLeft className="w-4 h-4" /> All Jobs
        </Link>
        <div className="flex items-center gap-2">
          {job.mock_integrations.map((m) => (
            <MockBadge key={m} label={m} />
          ))}
          <StatusChip value={job.status} />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 space-y-5">
          {/* Structured Record */}
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-4">
            <div className="flex items-start justify-between">
              <div>
                <div className="text-xs font-mono text-slate-500">{job.job_number}</div>
                <h1 className="text-xl font-bold">{job.customer_name}</h1>
                <div className="text-xs text-slate-500">
                  {job.product_model} · Serial: {job.asset_serial} · Engineer: {job.engineer_name} ({job.language_used})
                </div>
              </div>
              <div className="flex flex-col items-end gap-1">
                {job.warranty_decision && <StatusChip value={job.warranty_decision} />}
                {job.billing_type && <StatusChip value={job.billing_type} />}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
              <div className="rounded-xl bg-slate-50 dark:bg-slate-800/60 p-3">
                <div className="text-xs font-semibold text-slate-500 mb-1">Reported Issue</div>
                <div>{job.issue_description || '—'}</div>
              </div>
              <div className="rounded-xl bg-slate-50 dark:bg-slate-800/60 p-3">
                <div className="text-xs font-semibold text-slate-500 mb-1">Resolution</div>
                <div>{job.resolution || '—'}</div>
              </div>
            </div>

            {/* Parts */}
            <div>
              <h2 className="text-xs font-bold uppercase text-slate-500 mb-2">Parts &amp; Stock Effect (Mock ERP)</h2>
              {job.parts.length === 0 ? (
                <div className="text-xs text-slate-400">No parts replaced.</div>
              ) : (
                <div className="divide-y divide-slate-100 dark:divide-slate-800 border border-slate-100 dark:border-slate-800 rounded-xl">
                  {job.parts.map((p) => (
                    <div key={p.id} className="px-3.5 py-2.5 flex items-center justify-between text-sm">
                      <div>
                        <span className="font-medium">{p.name}</span>
                        <span className="text-xs text-slate-500 ml-2">({p.part_code}) ×{p.qty}</span>
                      </div>
                      <span className="font-semibold">Rs {(p.unit_price * p.qty).toFixed(0)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between pt-3 border-t border-slate-100 dark:border-slate-800 text-sm">
              <div className="flex items-center gap-4 text-xs text-slate-500">
                <span>Parts: Rs {job.parts_total.toFixed(0)}</span>
                <span>Labour: Rs {job.labour_charge.toFixed(0)}</span>
                <span>Discount: {job.discount_pct}%</span>
              </div>
              <div className="text-lg font-bold">
                {job.billing_type === 'warranty_claim'
                  ? `Customer Rs 0 (Claim Rs ${job.oem_claim_amount.toFixed(0)})`
                  : `Total Rs ${job.total_amount.toFixed(0)}`}
              </div>
            </div>
          </div>

          {/* Agent Action Timeline */}
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-bold">Agent Action Timeline &amp; Audit Replay</h2>
            {actions.length === 0 ? (
              <p className="text-xs text-slate-400">No actions recorded.</p>
            ) : (
              <div className="space-y-2.5">
                {actions.map((a, idx) => (
                  <div key={a.id} className="flex items-start gap-3 border-l-2 border-blue-500 pl-3 py-1">
                    <div className="text-xs font-mono text-slate-400 mt-0.5">#{idx + 1}</div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold font-mono">{a.action_type}</span>
                        <div className="flex items-center gap-2 text-xs">
                          <StatusChip value={a.status === 'done' ? 'approved' : 'rejected'} label={a.status} />
                          <span className="font-mono text-slate-400">{a.duration_ms} ms</span>
                        </div>
                      </div>
                      <div className="text-xs text-slate-500 mt-0.5">
                        Actor: <span className="capitalize">{a.actor}</span>
                        {typeof a.output?.speak_hint === 'string' && a.output.speak_hint
                          ? ` · ${a.output.speak_hint}`
                          : ''}
                        {typeof a.output?.reason === 'string' && a.output.reason
                          ? ` · ${a.output.reason}`
                          : ''}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Documents + Transcript */}
        <div className="space-y-5">
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-bold flex items-center gap-1.5">
              <FileCheck className="w-4 h-4 text-blue-600" /> Proof Documents
            </h2>
            {job.documents.length === 0 ? (
              <p className="text-xs text-slate-400">No proof photos uploaded.</p>
            ) : (
              <div className="space-y-2.5">
                {job.documents.map((d) => (
                  <div key={d.id} className="rounded-xl border border-slate-200 dark:border-slate-800 p-3 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold capitalize">{d.doc_type.replace(/_/g, ' ')}</span>
                      <span className={`inline-flex items-center gap-1 font-semibold ${d.verified ? 'text-emerald-600' : 'text-amber-600'}`}>
                        {d.verified ? <CheckCircle2 className="w-3.5 h-3.5" /> : <ShieldAlert className="w-3.5 h-3.5" />}
                        {d.verified ? 'Verified' : 'Needs Review'}
                      </span>
                    </div>
                    {d.extracted_data && Boolean(d.extracted_data.serial_number) && (
                      <div className="text-slate-500">
                        Extracted Serial: <span className="font-mono font-semibold">{String(d.extracted_data.serial_number)}</span>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-3">
            <h2 className="text-sm font-bold">Conversation Transcript</h2>
            {transcripts.length === 0 ? (
              <p className="text-xs text-slate-400">No transcript logged.</p>
            ) : (
              <div className="space-y-2 max-h-96 overflow-y-auto">
                {transcripts.map((t) => (
                  <div key={t.id} className="rounded-xl bg-slate-50 dark:bg-slate-800/70 p-2.5 text-xs">
                    <span className="font-bold capitalize text-blue-600">{t.speaker}: </span>
                    <span>{t.text}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

