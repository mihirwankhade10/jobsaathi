import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw, Search, Trash2, Upload } from 'lucide-react';
import { apiFetch, getStoredToken } from '../api/client';

interface KbDoc {
  id: number;
  title: string;
  source_type: string;
  status: string;
  chunk_count: number;
}

interface SearchHit {
  chunk_id: number;
  title: string;
  source_type: string;
  score: number;
  text: string;
}

export function Knowledge() {
  const qc = useQueryClient();
  const [title, setTitle] = useState('');
  const [sourceType, setSourceType] = useState('manual');
  const [file, setFile] = useState<File | null>(null);
  const [testQuery, setTestQuery] = useState('What documents are required for a warranty compressor replacement?');
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [msg, setMsg] = useState('');

  const { data: docs } = useQuery({
    queryKey: ['admin-knowledge'],
    queryFn: () => apiFetch<KbDoc[]>('/api/knowledge'),
  });

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !title.trim()) return;
    const fd = new FormData();
    fd.append('title', title.trim());
    fd.append('source_type', sourceType);
    fd.append('file', file);
    const token = getStoredToken();
    const resp = await fetch('/api/knowledge/upload', {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: fd,
    });
    if (resp.ok) {
      setTitle('');
      setFile(null);
      setMsg('Document uploaded and indexed.');
      void qc.invalidateQueries({ queryKey: ['admin-knowledge'] });
    }
  };

  const searchMut = useMutation({
    mutationFn: () =>
      apiFetch<{ hits: SearchHit[] }>('/api/knowledge/search', {
        method: 'POST',
        body: JSON.stringify({ query: testQuery, top_k: 3 }),
      }),
    onSuccess: (d) => setHits(d.hits),
  });

  const delMut = useMutation({
    mutationFn: (id: number) => apiFetch(`/api/knowledge/${id}`, { method: 'DELETE' }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['admin-knowledge'] }),
  });

  const reindexMut = useMutation({
    mutationFn: () => apiFetch<{ documents_reindexed: number }>('/api/knowledge/reindex', { method: 'POST' }),
    onSuccess: (d) => setMsg(`Re-indexed ${d.documents_reindexed} documents.`),
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Knowledge Base (RAG)</h1>
        <button
          type="button"
          onClick={() => reindexMut.mutate()}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs font-semibold"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Re-index All
        </button>
      </div>

      {msg && <div className="rounded-xl bg-blue-50 dark:bg-blue-950/50 px-4 py-2 text-xs">{msg}</div>}

      {/* Test Search Box */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 space-y-3">
        <h2 className="text-sm font-bold">Test Agent Retrieval</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            searchMut.mutate();
          }}
          className="flex gap-2"
        >
          <input
            value={testQuery}
            onChange={(e) => setTestQuery(e.target.value)}
            className="flex-1 px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm"
          />
          <button type="submit" className="px-4 py-2 rounded-xl bg-blue-600 text-white text-sm font-semibold flex items-center gap-1.5">
            <Search className="w-4 h-4" /> Test Search
          </button>
        </form>
        {hits.length > 0 && (
          <div className="space-y-2 pt-2">
            {hits.map((h) => (
              <div key={h.chunk_id} className="rounded-xl bg-slate-50 dark:bg-slate-800/60 p-3 text-xs space-y-1">
                <div className="flex justify-between font-semibold text-blue-600">
                  <span>{h.title} ({h.source_type})</span>
                  <span>Score: {h.score}</span>
                </div>
                <p className="text-slate-700 dark:text-slate-300">{h.text}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Upload Form */}
      <form
        onSubmit={handleUpload}
        className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 grid grid-cols-1 sm:grid-cols-4 gap-2.5"
      >
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Document Title" required className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <select value={sourceType} onChange={(e) => setSourceType(e.target.value)} className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm">
          <option value="manual">Service Manual</option>
          <option value="warranty_policy">Warranty Policy</option>
          <option value="claim_rules">Claim Rules</option>
          <option value="sop">SOP</option>
          <option value="catalogue">Catalogue</option>
        </select>
        <input type="file" accept=".md,.txt,.pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} required className="text-xs py-2" />
        <button type="submit" className="rounded-xl bg-emerald-600 text-white text-sm font-semibold px-4 py-2 flex items-center justify-center gap-1.5">
          <Upload className="w-4 h-4" /> Upload &amp; Index
        </button>
      </form>

      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 divide-y divide-slate-100 dark:divide-slate-800">
        {(docs || []).map((d) => (
          <div key={d.id} className="px-4 py-3 flex items-center justify-between text-sm">
            <div>
              <div className="font-semibold">{d.title}</div>
              <div className="text-xs text-slate-500">
                {d.source_type} · {d.chunk_count} chunks · {d.status}
              </div>
            </div>
            <button type="button" onClick={() => delMut.mutate(d.id)} aria-label={`Delete ${d.title}`} className="p-2 text-red-600 hover:bg-red-50 rounded-lg">
              <Trash2 className="w-4 h-4" />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

