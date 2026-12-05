import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';

interface PolicyRow {
  id: number;
  key: string;
  value: unknown;
  description: string;
  version: number;
}

interface DocReqRow {
  id: number;
  job_type_key: string;
  required_doc_types: string[];
  required_fields: string[];
  description: string;
}

export function Policies() {
  const qc = useQueryClient();
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState('');

  const { data: policies } = useQuery({
    queryKey: ['admin-policies'],
    queryFn: () => apiFetch<PolicyRow[]>('/api/admin/policies'),
  });

  const { data: docReqs } = useQuery({
    queryKey: ['admin-doc-reqs'],
    queryFn: () => apiFetch<DocReqRow[]>('/api/admin/document-requirements'),
  });

  const savePolicyMut = useMutation({
    mutationFn: ({ key, raw }: { key: string; raw: string }) => {
      let parsed: unknown = raw;
      try {
        parsed = JSON.parse(raw);
      } catch {
        parsed = raw;
      }
      return apiFetch(`/api/admin/policies/${key}`, {
        method: 'PUT',
        body: JSON.stringify({ value: parsed }),
      });
    },
    onSuccess: (_d, vars) => {
      setMsg(`Updated policy "${vars.key}" (versioned & audited).`);
      void qc.invalidateQueries({ queryKey: ['admin-policies'] });
    },
  });

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Policies &amp; Document Requirements</h1>
      {msg && <div className="rounded-xl bg-emerald-50 dark:bg-emerald-950/40 px-4 py-2 text-xs text-emerald-800 dark:text-emerald-200">{msg}</div>}

      <section className="space-y-3">
        <h2 className="text-sm font-bold uppercase text-slate-500">Deterministic Business Policies</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {(policies || []).map((p) => {
            const valStr = edits[p.key] ?? JSON.stringify(p.value);
            return (
              <div key={p.id} className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs font-bold text-blue-600">{p.key}</span>
                  <span className="text-[11px] text-slate-400">v{p.version}</span>
                </div>
                <p className="text-xs text-slate-500">{p.description}</p>
                <div className="flex gap-2">
                  <input
                    value={valStr}
                    onChange={(e) => setEdits((prev) => ({ ...prev, [p.key]: e.target.value }))}
                    className="flex-1 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs font-mono"
                  />
                  <button
                    type="button"
                    onClick={() => savePolicyMut.mutate({ key: p.key, raw: valStr })}
                    className="px-3 py-1.5 rounded-xl bg-blue-600 text-white text-xs font-semibold"
                  >
                    Save
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-bold uppercase text-slate-500">Document Requirements by Job Type</h2>
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 divide-y divide-slate-100 dark:divide-slate-800">
          {(docReqs || []).map((r) => (
            <div key={r.id} className="p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
              <div>
                <div className="font-mono text-xs font-bold text-slate-800 dark:text-slate-200">{r.job_type_key}</div>
                <div className="text-xs text-slate-500">{r.description}</div>
              </div>
              <div className="flex flex-wrap gap-1.5 text-[11px]">
                {r.required_doc_types.map((d) => (
                  <span key={d} className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 font-medium">
                    {d}
                  </span>
                ))}
                {r.required_fields.map((f) => (
                  <span key={f} className="px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                    {f}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

