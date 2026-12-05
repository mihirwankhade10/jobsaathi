import React from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import { History, Home, Mic, Moon, Settings, Sun } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';

export function EngineerLayout() {
  const { user, dark, toggleDark } = useAuth();

  return (
    <div className="min-h-[100dvh] flex flex-col bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 max-w-md mx-auto shadow-x border-x border-slate-200/70 dark:border-slate-800/70">
      <header className="safe-top sticky top-0 z-20 bg-white/95 dark:bg-slate-900/95 backdrop-blur border-b border-slate-200 dark:border-slate-800 px-4 py-2.5 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className="h-8 w-8 rounded-lg bg-blue-600 text-white flex items-center justify-center font-bold text-sm">
            JS
          </div>
          <div>
            <div className="text-sm font-bold leading-tight">JobSaathi</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              {user?.name} · {user?.preferred_language}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {user && user.role !== 'engineer' && (
            <NavLink
              to="/admin"
              className="px-2.5 py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 text-xs font-medium text-blue-600 dark:text-blue-400"
            >
              Admin
            </NavLink>
          )}
          <button
            type="button"
            onClick={toggleDark}
            aria-label="Toggle dark mode"
            className="min-w-[44px] min-h-[44px] flex items-center justify-center rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            {dark ? <Sun className="w-5 h-5 text-amber-400" /> : <Moon className="w-5 h-5 text-slate-600" />}
          </button>
        </div>
      </header>

      <main className="flex-1 overflow-y-auto pb-24">
        <Outlet />
      </main>

      <nav
        aria-label="Engineer Navigation"
        className="safe-bottom fixed bottom-0 left-1/2 -translate-x-1/2 w-full max-w-md z-30 bg-white/95 dark:bg-slate-900/95 backdrop-blur border-t border-slate-200 dark:border-slate-800 grid grid-cols-4 px-2 pt-1.5"
      >
        {[
          { to: '/app', label: 'Home', icon: Home, end: true },
          { to: '/app/talk', label: 'Talk', icon: Mic, end: false },
          { to: '/app/history', label: 'History', icon: History, end: false },
          { to: '/app/settings', label: 'Settings', icon: Settings, end: false },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `min-h-[48px] flex flex-col items-center justify-center gap-0.5 rounded-xl text-[11px] font-medium transition ${
                  isActive
                    ? 'text-blue-600 dark:text-blue-400 bg-blue-50/80 dark:bg-blue-950/50'
                    : 'text-slate-500 dark:text-slate-400'
                }`
              }
            >
              <Icon className="w-5 h-5" />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>
    </div>
  );
}

