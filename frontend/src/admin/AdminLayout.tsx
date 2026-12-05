import React, { useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  BarChart3,
  BookOpen,
  Bot,
  Briefcase,
  CheckSquare,
  ClipboardList,
  FileText,
  History,
  LogOut,
  Menu,
  Mic,
  Moon,
  Package,
  Settings,
  Shield,
  Sun,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { MockBadge } from '../components/StatusChip';

export function AdminLayout() {
  const { user, dark, toggleDark, logout } = useAuth();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const navItems = [
    { to: '/admin', label: 'Dashboard', icon: BarChart3, end: true, roles: ['manager', 'admin'] },
    { to: '/admin/assign', label: 'Assign Jobs', icon: ClipboardList, roles: ['manager', 'admin'] },
    { to: '/admin/jobs', label: 'Jobs', icon: Briefcase, roles: ['manager', 'admin'] },
    { to: '/admin/approvals', label: 'Approvals', icon: CheckSquare, roles: ['manager', 'admin'] },
    { to: '/admin/reports', label: 'Reports & Summaries', icon: FileText, roles: ['manager', 'admin'] },
    { to: '/admin/engineers', label: 'Engineers & Users', icon: Users, roles: ['admin'] },
    { to: '/admin/customers', label: 'Customers & Assets', icon: Users, roles: ['admin'] },
    { to: '/admin/parts', label: 'Parts & Inventory', icon: Package, roles: ['admin'] },
    { to: '/admin/policies', label: 'Policies & Docs', icon: Shield, roles: ['admin'] },
    { to: '/admin/knowledge', label: 'Knowledge Base', icon: BookOpen, roles: ['admin'] },
    { to: '/admin/agent-config', label: 'Agent Config', icon: Bot, roles: ['admin'] },
    { to: '/admin/audit', label: 'Audit Log', icon: History, roles: ['manager', 'admin'] },
    { to: '/admin/settings', label: 'Settings', icon: Settings, roles: ['admin'] },
  ].filter((item) => user && item.roles.includes(user.role));

  const sidebarContent = (
    <div className="flex flex-col h-full bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-800">
      <div className="p-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
        <div>
          <div className="font-bold text-base text-slate-900 dark:text-white flex items-center gap-2">
            <span className="h-7 w-7 rounded-lg bg-blue-600 text-white flex items-center justify-center text-xs font-bold">
              JS
            </span>
            JobSaathi
          </div>
          <div className="mt-1 flex items-center gap-1.5">
            <span className="text-[11px] text-slate-500 capitalize">{user?.role} Portal</span>
            <MockBadge label="MOCK ERP" />
          </div>
        </div>
        <button
          type="button"
          onClick={() => setDrawerOpen(false)}
          className="lg:hidden p-2 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800"
          aria-label="Close menu"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto p-2.5 space-y-1">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setDrawerOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-sm font-medium transition ${
                  isActive
                    ? 'bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300'
                    : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="p-3 border-t border-slate-200 dark:border-slate-800 space-y-2">
        <NavLink
          to="/app/talk"
          className="w-full min-h-[40px] rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
        >
          <Mic className="w-4 h-4" /> Test Voice App
        </NavLink>
        <div className="flex items-center justify-between text-xs text-slate-500 px-1">
          <span className="truncate">{user?.name}</span>
          <div className="flex items-center gap-1">
            <button type="button" onClick={toggleDark} aria-label="Toggle theme" className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800">
              {dark ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
            </button>
            <button type="button" onClick={logout} aria-label="Sign out" className="p-1.5 rounded-lg hover:bg-red-50 text-red-600">
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-[100dvh] flex bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <aside className="hidden lg:block w-64 shrink-0 sticky top-0 h-[100dvh]">{sidebarContent}</aside>

      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div className="w-64 h-full">{sidebarContent}</div>
          <div className="flex-1 bg-black/40" onClick={() => setDrawerOpen(false)} />
        </div>
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="lg:hidden sticky top-0 z-20 bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800 px-4 py-3 flex items-center justify-between">
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="p-2 -ml-2 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800"
            aria-label="Open menu"
          >
            <Menu className="w-5 h-5" />
          </button>
          <span className="font-bold text-sm">JobSaathi {user?.role}</span>
          <MockBadge label="MOCK ERP" />
        </header>

        <main className="flex-1 p-4 md:p-6 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

