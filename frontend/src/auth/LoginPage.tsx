import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Mic, ShieldCheck, Wrench } from 'lucide-react';
import { useAuth } from './AuthContext';

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [identifier, setIdentifier] = useState('9876543210');
  const [secret, setSecret] = useState('1234');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const user = await login(identifier.trim(), secret);
      navigate(user.role === 'engineer' ? '/app' : '/admin', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setSubmitting(false);
    }
  };

  const quickFill = (id: string, sec: string) => {
    setIdentifier(id);
    setSecret(sec);
    setError('');
  };

  return (
    <div className="min-h-[100dvh] flex flex-col justify-center bg-gradient-to-b from-blue-700 via-blue-800 to-slate-900 px-4 py-8">
      <div className="mx-auto w-full max-w-md rounded-2xl bg-white dark:bg-slate-900 p-6 shadow-2xl border border-slate-200 dark:border-slate-800">
        <div className="flex items-center gap-3 mb-6">
          <div className="h-12 w-12 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-md">
            <Mic className="w-6 h-6" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-slate-900 dark:text-white">JobSaathi</h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              CoolBreeze Appliances · Field Service Voice Agent
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="login-identifier" className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">
              Phone Number or Email
            </label>
            <input
              id="login-identifier"
              type="text"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="e.g. 9876543210 or priya@coolbreeze.test"
              className="w-full min-h-[48px] rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-4 text-base text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
            />
          </div>

          <div>
            <label htmlFor="login-secret" className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">
              PIN or Password
            </label>
            <input
              id="login-secret"
              type="password"
              value={secret}
              onChange={(e) => setSecret(e.target.value)}
              placeholder="4-digit PIN or password"
              className="w-full min-h-[48px] rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-4 text-base text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
            />
          </div>

          {error && (
            <div role="alert" className="rounded-xl bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-800 px-4 py-3 text-sm text-red-700 dark:text-red-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full min-h-[50px] rounded-xl bg-blue-600 hover:bg-blue-700 active:bg-blue-800 text-white font-semibold text-base transition disabled:opacity-60"
          >
            {submitting ? 'Signing in...' : 'Sign In'}
          </button>
        </form>

        <div className="mt-6 pt-5 border-t border-slate-200 dark:border-slate-800">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2.5 flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5" /> Demo Mode Quick Logins
          </p>
          <div className="grid grid-cols-1 gap-2">
            <button
              type="button"
              onClick={() => quickFill('9876543210', '1234')}
              className="flex items-center justify-between px-3 py-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-blue-50 dark:hover:bg-slate-700 text-left text-xs transition min-h-[44px]"
            >
              <span className="font-medium text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                <Wrench className="w-3.5 h-3.5 text-blue-600" /> Sameer Khan (Engineer · Hinglish)
              </span>
              <span className="font-mono text-slate-500">9876543210 / 1234</span>
            </button>
            <button
              type="button"
              onClick={() => quickFill('priya@coolbreeze.test', 'manager123')}
              className="flex items-center justify-between px-3 py-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-blue-50 dark:hover:bg-slate-700 text-left text-xs transition min-h-[44px]"
            >
              <span className="font-medium text-slate-800 dark:text-slate-200">Priya Nair (Service Manager)</span>
              <span className="font-mono text-slate-500">priya@... / manager123</span>
            </button>
            <button
              type="button"
              onClick={() => quickFill('admin@coolbreeze.test', 'admin123')}
              className="flex items-center justify-between px-3 py-2.5 rounded-xl bg-slate-100 dark:bg-slate-800 hover:bg-blue-50 dark:hover:bg-slate-700 text-left text-xs transition min-h-[44px]"
            >
              <span className="font-medium text-slate-800 dark:text-slate-200">Aarav Mehta (Admin)</span>
              <span className="font-mono text-slate-500">admin@... / admin123</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

