import React, { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { MockBadge } from '../components/StatusChip';

interface SettingsPayload {
  company_name: string;
  cost_per_job_baseline_inr: number;
  manual_baseline_seconds: number;
  voice_baseline_seconds: number;
  claim_rejection_baseline_pct: number;
  demo_mode: boolean;
  mocked_integrations: Array<{ name: string; status: string }>;
}

export function SettingsPage() {
  const { data } = useQuery({
    queryKey: ['admin-settings'],
    queryFn: () => apiFetch<SettingsPayload>('/api/admin/settings'),
  });

  const [form, setForm] = useState({
    company_name: 'CoolBreeze Appliances',
    cost_per_job_baseline_inr: 3,
    manual_baseline_seconds: 420,
    voice_baseline_seconds: 65,
    claim_rejection_baseline_pct: 8,
    demo_mode: true,
  });
  const [msg, setMsg] = useState('');

  useEffect(() => {
    if (data) {
      setForm({
        company_name: data.company_name,
        cost_per_job_baseline_inr: data.cost_per_job_baseline_inr,
        manual_baseline_seconds: data.manual_baseline_seconds,
        voice_baseline_seconds: data.voice_baseline_seconds,
        claim_rejection_baseline_pct: data.claim_rejection_baseline_pct,
        demo_mode: data.demo_mode,
      });
    }
  }, [data]);

  const saveMut = useMutation({
    mutationFn: () => apiFetch('/api/admin/settings', { method: 'PUT', body: JSON.stringify(form) }),
    onSuccess: () => setMsg('Settings saved.'),
  });

  return (
    <div className="space-y-6 max-w-2xl">
      <h1 className="text-2xl font-bold">System &amp; Assumption Settings</h1>
      {msg && <div className="rounded-xl bg-emerald-50 dark:bg-emerald-950/40 px-4 py-2 text-xs text-emerald-700">{msg}</div>}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          saveMut.mutate();
        }}
        className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-4"
      >
        <div>
          <label className="block text-xs font-semibold text-slate-500 mb-1">Company Name</label>
          <input value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-500 mb-1">Manual Recording Baseline (sec · illustrative)</label>
            <input type="number" value={form.manual_baseline_seconds} onChange={(e) => setForm({ ...form, manual_baseline_seconds: Number(e.target.value) })} className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-500 mb-1">Voice Baseline (sec · illustrative)</label>
            <input type="number" value={form.voice_baseline_seconds} onChange={(e) => setForm({ ...form, voice_baseline_seconds: Number(e.target.value) })} className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-500 mb-1">Cost / Job Baseline (INR · illustrative)</label>
            <input type="number" step="0.5" value={form.cost_per_job_baseline_inr} onChange={(e) => setForm({ ...form, cost_per_job_baseline_inr: Number(e.target.value) })} className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
          </div>
          <div className="flex items-center gap-2 pt-5">
            <input id="demo-mode" type="checkbox" checked={form.demo_mode} onChange={(e) => setForm({ ...form, demo_mode: e.target.checked })} />
            <label htmlFor="demo-mode" className="text-sm font-medium">Demo Mode Badges Active</label>
          </div>
        </div>

        <button type="submit" className="px-5 py-2.5 rounded-xl bg-blue-600 text-white text-sm font-semibold">
          Save Settings
        </button>
      </form>

      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-3">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-bold">External Integration Status</h2>
          <MockBadge label="PROTOTYPE MOCKS" />
        </div>
        <div className="space-y-2 text-xs">
          {(data?.mocked_integrations || []).map((m) => (
            <div key={m.name} className="flex items-center justify-between bg-slate-50 dark:bg-slate-800/60 px-3 py-2 rounded-xl">
              <span className="font-medium">{m.name}</span>
              <MockBadge label={m.status} />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

