import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Lock, Mic } from 'lucide-react';
import { apiFetch } from '../api/client';

interface AgentConfigPayload {
  current: {
    persona_name: string;
    voice_name: string;
    languages_enabled: string[];
    system_prompt_extra: string;
    confidence_threshold: number;
    always_require_readback: boolean;
    enabled_tools: string[];
    greeting_style: string;
    version: number;
  };
  history: Array<{
    version: number;
    persona_name: string;
    voice_name: string;
    confidence_threshold: number;
    updated_at: string;
  }>;
}

const ALL_LANGUAGES = ['Hinglish', 'Hindi', 'English', 'Marathi', 'Tamil'];

export function AgentConfigPage() {
  const qc = useQueryClient();
  const { data } = useQuery({
    queryKey: ['admin-agent-config'],
    queryFn: () => apiFetch<AgentConfigPayload>('/api/admin/agent-config'),
  });

  const [persona, setPersona] = useState('Gayatri');
  const [voice, setVoice] = useState('Kore');
  const [langs, setLangs] = useState<string[]>(ALL_LANGUAGES);
  const [extra, setExtra] = useState('');
  const [threshold, setThreshold] = useState(0.75);
  const [tools, setTools] = useState<string[]>([]);
  const [greeting, setGreeting] = useState('warm_hinglish');
  const [msg, setMsg] = useState('');

  useEffect(() => {
    if (data?.current) {
      setPersona(data.current.persona_name);
      setVoice(data.current.voice_name);
      setLangs(data.current.languages_enabled);
      setExtra(data.current.system_prompt_extra);
      setThreshold(data.current.confidence_threshold);
      setTools(data.current.enabled_tools);
      setGreeting(data.current.greeting_style);
    }
  }, [data]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiFetch('/api/admin/agent-config', {
        method: 'PUT',
        body: JSON.stringify({
          persona_name: persona,
          voice_name: voice,
          languages_enabled: langs,
          system_prompt_extra: extra,
          confidence_threshold: threshold,
          enabled_tools: tools,
          greeting_style: greeting,
        }),
      }),
    onSuccess: () => {
      setMsg('Saved new agent config version.');
      void qc.invalidateQueries({ queryKey: ['admin-agent-config'] });
    },
  });

  const toggleItem = (list: string[], item: string, setter: (v: string[]) => void) => {
    setter(list.includes(item) ? list.filter((x) => x !== item) : [...list, item]);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Agent Configuration</h1>
          <p className="text-xs text-slate-500">Versioned voice persona, languages, and tool guardrails.</p>
        </div>
        <Link
          to="/app/talk"
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 text-white text-xs font-semibold"
        >
          <Mic className="w-4 h-4" /> Live Test Session
        </Link>
      </div>

      {msg && <div className="rounded-xl bg-emerald-50 dark:bg-emerald-950/40 px-4 py-2 text-xs text-emerald-700 dark:text-emerald-200">{msg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMut.mutate();
          }}
          className="lg:col-span-2 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-500 mb-1">Persona Name</label>
              <input value={persona} onChange={(e) => setPersona(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-500 mb-1">Gemini Live Voice</label>
              <select value={voice} onChange={(e) => setVoice(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm">
                <option value="Kore">Kore (Female)</option>
                <option value="Aoede">Aoede (Female)</option>
                <option value="Leda">Leda (Female)</option>
                <option value="Zephyr">Zephyr (Female)</option>
                <option value="Puck">Puck (Male)</option>
                <option value="Charon">Charon (Male)</option>
                <option value="Fenrir">Fenrir (Male)</option>
              </select>
              <p className="text-[11px] text-slate-400 mt-1">
                Hindi/Hinglish/Marathi grammar automatically matches the selected voice gender.
              </p>
            </div>
          </div>

          <div>
            <div className="text-xs font-semibold text-slate-500 mb-1.5">Enabled Languages</div>
            <div className="flex flex-wrap gap-2">
              {ALL_LANGUAGES.map((l) => (
                <button
                  key={l}
                  type="button"
                  onClick={() => toggleItem(langs, l, setLangs)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold border ${
                    langs.includes(l)
                      ? 'bg-blue-600 text-white border-blue-600'
                      : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
                  }`}
                >
                  {l}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-500 mb-1">
              Confidence Threshold ({threshold})
            </label>
            <input
              type="range"
              min="0.4"
              max="0.95"
              step="0.05"
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
              className="w-full"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-500 mb-1">Extra System Guidance</label>
            <textarea
              rows={3}
              value={extra}
              onChange={(e) => setExtra(e.target.value)}
              placeholder="Optional company-specific instructions..."
              className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm"
            />
          </div>

          {/* Locked Guardrail */}
          <div className="rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 p-3 flex items-center justify-between text-xs">
            <div>
              <div className="font-bold text-amber-900 dark:text-amber-200 flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5" /> Read-Back Before Commit (Hard Guardrail)
              </div>
              <div className="text-amber-800 dark:text-amber-300">
                Agent must always read back summary and obtain confirmation before closing a job.
              </div>
            </div>
            <span className="px-2.5 py-1 rounded-full bg-amber-200 dark:bg-amber-900 font-bold text-amber-900 dark:text-amber-100">
              LOCKED ON
            </span>
          </div>

          <button type="submit" className="px-5 py-2.5 rounded-xl bg-blue-600 text-white text-sm font-semibold">
            Save Config (Creates v{(data?.current.version || 1) + 1})
          </button>
        </form>

        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 space-y-3">
          <h2 className="text-sm font-bold">Version History</h2>
          <div className="space-y-2">
            {(data?.history || []).map((v) => (
              <div key={v.version} className="rounded-xl bg-slate-50 dark:bg-slate-800/60 p-3 text-xs">
                <div className="font-bold">
                  v{v.version} · {v.persona_name} ({v.voice_name})
                </div>
                <div className="text-slate-500">Confidence ≥ {v.confidence_threshold}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

