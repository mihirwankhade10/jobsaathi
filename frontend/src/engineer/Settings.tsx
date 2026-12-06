import React, { useState } from 'react';
import { LogOut, Volume2 } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';

export function Settings() {
  const { user, dark, toggleDark, logout } = useAuth();
  const [lang, setLang] = useState(
    () => localStorage.getItem('jobsaathi_lang') || user?.preferred_language || 'Hinglish'
  );
  const [ptt, setPtt] = useState(() => localStorage.getItem('jobsaathi_ptt') === '1');

  const handleLangChange = (val: string) => {
    setLang(val);
    localStorage.setItem('jobsaathi_lang', val);
  };

  const handlePttToggle = () => {
    const next = !ptt;
    setPtt(next);
    localStorage.setItem('jobsaathi_ptt', next ? '1' : '0');
  };

  return (
    <div className="p-4 space-y-4">
      <h1 className="text-lg font-bold">Settings</h1>

      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 space-y-4">
        <div>
          <label htmlFor="pref-lang" className="block text-xs font-semibold text-slate-500 mb-1.5">
            Preferred Spoken Language
          </label>
          <select
            id="pref-lang"
            value={lang}
            onChange={(e) => handleLangChange(e.target.value)}
            className="w-full min-h-[48px] rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 text-base"
          >
            <option value="Hinglish">Hinglish (Hindi + English)</option>
            <option value="Hindi">Hindi (हिन्दी)</option>
            <option value="Marathi">Marathi (मराठी)</option>
            <option value="Tamil">Tamil (தமிழ்)</option>
            <option value="English">English</option>
          </select>
        </div>

        <div className="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-slate-800">
          <div>
            <div className="text-sm font-semibold">Push-to-Talk Mode</div>
            <div className="text-xs text-slate-500">Default is hands-free with barge-in interruption</div>
          </div>
          <button
            type="button"
            onClick={handlePttToggle}
            className={`min-h-[44px] px-4 rounded-xl text-xs font-bold ${
              ptt ? 'bg-blue-600 text-white' : 'bg-slate-200 dark:bg-slate-800'
            }`}
          >
            {ptt ? 'Push-to-Talk' : 'Hands-Free'}
          </button>
        </div>

        <div className="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-slate-800">
          <div>
            <div className="text-sm font-semibold">Outdoor High-Contrast Dark Mode</div>
            <div className="text-xs text-slate-500">Switch theme for bright sunlight or night</div>
          </div>
          <button
            type="button"
            onClick={toggleDark}
            className="min-h-[44px] px-4 rounded-xl bg-slate-200 dark:bg-slate-800 text-xs font-bold"
          >
            {dark ? 'Dark On' : 'Light On'}
          </button>
        </div>
      </div>

      <div className="rounded-2xl bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-800 p-4 flex gap-3 text-xs text-blue-900 dark:text-blue-200">
        <Volume2 className="w-5 h-5 shrink-0" />
        <div>
          <div className="font-bold mb-0.5">Outdoor Audio Tip</div>
          Use your phone earpiece or speakerphone at moderate volume — hardware echo cancellation is enabled automatically so you can interrupt Gayatri anytime.
        </div>
      </div>

      <button
        type="button"
        onClick={logout}
        className="w-full min-h-[48px] rounded-2xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-800 text-red-700 dark:text-red-300 font-semibold text-sm flex items-center justify-center gap-2"
      >
        <LogOut className="w-4 h-4" /> Sign Out ({user?.name})
      </button>
    </div>
  );
}

