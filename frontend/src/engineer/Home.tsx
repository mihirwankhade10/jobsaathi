import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Clock, MapPin, Mic, AlertCircle } from 'lucide-react';
import { apiFetch } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { StatusChip } from '../components/StatusChip';

interface EngineerJob {
  id: number;
  job_number: string;
  customer_id: number;
  customer_name: string;
  customer_address: string;
  asset_serial: string;
  product_model: string;
  product_category: string;
  status: string;
  issue_description: string;
  warranty_decision?: string | null;
  total_amount: number;
}

interface EngineerStats {
  closed_today: number;
  open_drafts: number;
  pending_approval: number;
  total_jobs: number;
  agent_name?: string;
}

export function Home() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const { data: stats } = useQuery({
    queryKey: ['engineer-stats'],
    queryFn: () => apiFetch<EngineerStats>('/api/engineer/stats'),
  });

  const { data: jobs, isLoading } = useQuery({
    queryKey: ['engineer-jobs'],
    queryFn: () => apiFetch<EngineerJob[]>('/api/engineer/jobs'),
  });

  const openJobs = (jobs || []).filter((j) => j.status === 'draft' || j.status === 'proposed' || j.status === 'closed_pending_approval');

  return (
    <div className="p-4 space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white">
          Namaste, {user?.name.split(' ')[0]}
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Finish a repair? Talk to {stats?.agent_name || 'Gayatri'} right at the customer&apos;s door.
        </p>
      </div>

      {/* Primary Thumb-Friendly CTA */}
      <button
        type="button"
        onClick={() => navigate('/app/talk')}
        className="w-full min-h-[64px] rounded-2xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 active:scale-[0.99] text-white px-5 py-4 shadow-lg shadow-blue-600/25 flex items-center justify-between transition"
      >
        <div className="flex items-center gap-3.5 text-left">
          <div className="h-11 w-11 rounded-xl bg-white/20 flex items-center justify-center shrink-0">
            <Mic className="w-6 h-6" />
          </div>
          <div>
            <div className="font-bold text-base leading-snug">I finished a job</div>
            <div className="text-xs text-blue-100">Tap to talk in Hinglish / Marathi / Tamil</div>
          </div>
        </div>
        <ArrowRight className="w-5 h-5 shrink-0" />
      </button>

      {/* Compact Stats */}
      <div className="grid grid-cols-3 gap-2.5">
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-3">
          <div className="flex items-center gap-1 text-emerald-600 text-xs font-medium mb-1">
            <CheckCircle2 className="w-3.5 h-3.5" /> Closed Today
          </div>
          <div className="text-2xl font-bold">{stats?.closed_today ?? 0}</div>
        </div>
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-3">
          <div className="flex items-center gap-1 text-blue-600 text-xs font-medium mb-1">
            <Clock className="w-3.5 h-3.5" /> Open Drafts
          </div>
          <div className="text-2xl font-bold">{stats?.open_drafts ?? 0}</div>
        </div>
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-3">
          <div className="flex items-center gap-1 text-amber-600 text-xs font-medium mb-1">
            <AlertCircle className="w-3.5 h-3.5" /> Approval
          </div>
          <div className="text-2xl font-bold">{stats?.pending_approval ?? 0}</div>
        </div>
      </div>

      {/* Today's / Active Jobs */}
      <section className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Today&apos;s &amp; Active Jobs
          </h2>
          <Link to="/app/history" className="text-xs font-semibold text-blue-600 dark:text-blue-400">
            View all
          </Link>
        </div>

        {isLoading ? (
          <div className="space-y-2.5">
            {[1, 2].map((n) => (
              <div key={n} className="h-24 rounded-2xl bg-slate-200/70 dark:bg-slate-800/70 animate-pulse" />
            ))}
          </div>
        ) : openJobs.length === 0 ? (
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 text-center text-sm text-slate-500">
            No pending jobs right now. Tap &ldquo;I finished a job&rdquo; to log a visit.
          </div>
        ) : (
          <div className="space-y-2.5">
            {openJobs.map((job) => (
              <div
                key={job.id}
                className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 shadow-sm space-y-2.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold text-slate-900 dark:text-white">{job.customer_name}</div>
                    <div className="text-xs text-slate-500 dark:text-slate-400">
                      {job.product_category} · {job.product_model} · {job.asset_serial}
                    </div>
                  </div>
                  <StatusChip value={job.status} />
                </div>

                {job.customer_address && (
                  <div className="flex items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
                    <MapPin className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{job.customer_address}</span>
                  </div>
                )}

                {job.issue_description && (
                  <p className="text-xs text-slate-600 dark:text-slate-300 line-clamp-2">
                    {job.issue_description}
                  </p>
                )}

                <div className="flex items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => navigate(`/app/talk?jobId=${job.id}`)}
                    className="flex-1 min-h-[44px] rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
                  >
                    <Mic className="w-4 h-4" /> Close via Voice
                  </button>
                  <Link
                    to={`/app/jobs/${job.id}`}
                    className="min-h-[44px] px-4 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-semibold flex items-center justify-center"
                  >
                    Details
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

