import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Check, Mic, RotateCcw } from 'lucide-react';
import { apiFetch } from '../api/client';
import { JobDraft } from '../audio/ws';
import { StatusChip } from '../components/StatusChip';
import { DraftCard } from './DraftCard';

interface EngineerJobDetailResponse {
  id: number;
  job_number: string;
  status: string;
  draft: JobDraft;
  actions: Array<{
    id: number;
    actor: string;
    action_type: string;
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

export function JobDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const { data, isLoading, error } = useQuery({
    queryKey: ['engineer-job', id],
    queryFn: () => apiFetch<EngineerJobDetailResponse>(`/api/engineer/jobs/${id}`),
  });

  const confirmMut = useMutation({
    mutationFn: () => apiFetch(`/api/engineer/jobs/${id}/confirm`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['engineer-job', id] }),
  });

  const undoMut = useMutation({
    mutationFn: () => apiFetch(`/api/engineer/jobs/${id}/undo`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['engineer-job', id] }),
  });

  if (isLoading) {
    return <div className="p-4 text-sm text-slate-500">Loading job details...</div>;
  }
  if (error || !data) {
    return <div className="p-4 text-sm text-red-600">Failed to load job.</div>;
  }

  return (
    <div className="p-4 space-y-4">
      <div className="flex items-center justify-between">
        <Link to="/app/history" className="inline-flex items-center gap-1.5 text-xs font-semibold text-blue-600">
          <ArrowLeft className="w-4 h-4" /> Back to History
        </Link>
        <StatusChip value={data.status} />
      </div>

      <DraftCard draft={data.draft} />

      <div className="flex gap-2">
        {(data.status === 'draft' || data.status === 'proposed') && (
          <button
            type="button"
            onClick={() => navigate(`/app/talk?jobId=${data.id}`)}
            className="flex-1 min-h-[48px] rounded-xl bg-blue-600 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <Mic className="w-4 h-4" /> Continue Voice Session
          </button>
        )}
        {data.status === 'proposed' && (
          <button
            type="button"
            onClick={() => confirmMut.mutate()}
            className="flex-1 min-h-[48px] rounded-xl bg-emerald-600 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <Check className="w-4 h-4" /> Confirm Close
          </button>
        )}
        {(data.status === 'closed' || data.status === 'closed_pending_approval') && (
          <button
            type="button"
            onClick={() => undoMut.mutate()}
            className="flex-1 min-h-[48px] rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-semibold flex items-center justify-center gap-1.5"
          >
            <RotateCcw className="w-4 h-4" /> Undo Commit
          </button>
        )}
      </div>

      {/* Transcript */}
      <section className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 space-y-2">
        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">Conversation Transcript</h2>
        {data.transcripts.length === 0 ? (
          <p className="text-xs text-slate-400">No voice transcript recorded yet.</p>
        ) : (
          <div className="space-y-2">
            {data.transcripts.map((t) => (
              <div key={t.id} className="text-xs">
                <span className="font-semibold capitalize text-blue-600">{t.speaker}: </span>
                <span className="text-slate-700 dark:text-slate-300">{t.text}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Action timeline */}
      <section className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 space-y-2">
        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">Agent Actions</h2>
        {data.actions.length === 0 ? (
          <p className="text-xs text-slate-400">No tool calls logged yet.</p>
        ) : (
          <div className="space-y-1.5">
            {data.actions.map((a) => (
              <div key={a.id} className="flex items-center justify-between text-xs border-b border-slate-100 dark:border-slate-800 pb-1.5 last:border-0">
                <div>
                  <span className="font-mono font-semibold">{a.action_type}</span>
                  <span className="text-slate-400 ml-2">({a.actor})</span>
                </div>
                <span className="font-mono text-slate-500">{a.duration_ms} ms</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

