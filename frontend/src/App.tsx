import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './auth/AuthContext';
import { LoginPage } from './auth/LoginPage';
import { EngineerLayout } from './engineer/EngineerLayout';
import { Home } from './engineer/Home';
import { VoiceSession } from './engineer/VoiceSession';
import { JobDetail } from './engineer/JobDetail';
import { History } from './engineer/History';
import { Settings } from './engineer/Settings';

// Lazy-load the Admin & Manager panel (and Recharts) so Engineer PWA initial JS stays compact
const AdminLayout = lazy(() => import('./admin/AdminLayout').then((m) => ({ default: m.AdminLayout })));
const Dashboard = lazy(() => import('./admin/Dashboard').then((m) => ({ default: m.Dashboard })));
const AssignJobs = lazy(() => import('./admin/AssignJobs').then((m) => ({ default: m.AssignJobs })));
const Jobs = lazy(() => import('./admin/Jobs').then((m) => ({ default: m.Jobs })));
const AdminJobDetail = lazy(() => import('./admin/AdminJobDetail').then((m) => ({ default: m.AdminJobDetail })));
const Approvals = lazy(() => import('./admin/Approvals').then((m) => ({ default: m.Approvals })));
const Engineers = lazy(() => import('./admin/Engineers').then((m) => ({ default: m.Engineers })));
const CustomersAssets = lazy(() => import('./admin/CustomersAssets').then((m) => ({ default: m.CustomersAssets })));
const PartsInventory = lazy(() => import('./admin/PartsInventory').then((m) => ({ default: m.PartsInventory })));
const Policies = lazy(() => import('./admin/Policies').then((m) => ({ default: m.Policies })));
const Knowledge = lazy(() => import('./admin/Knowledge').then((m) => ({ default: m.Knowledge })));
const AgentConfigPage = lazy(() => import('./admin/AgentConfigPage').then((m) => ({ default: m.AgentConfigPage })));
const ReportsSummaries = lazy(() => import('./admin/ReportsSummaries').then((m) => ({ default: m.ReportsSummaries })));
const AuditLog = lazy(() => import('./admin/AuditLog').then((m) => ({ default: m.AuditLog })));
const SettingsPage = lazy(() => import('./admin/SettingsPage').then((m) => ({ default: m.SettingsPage })));

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 10_000 } },
});

function RequireAuth({ children, roles }: { children: React.ReactNode; roles?: string[] }) {
  const { user, loading } = useAuth();
  if (loading) {
    return <div className="min-h-[100dvh] flex items-center justify-center text-sm text-slate-500">Loading...</div>;
  }
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) {
    return <Navigate to={user.role === 'engineer' ? '/app' : '/admin'} replace />;
  }
  return <>{children}</>;
}

function RootRedirect() {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === 'engineer' ? '/app' : '/admin'} replace />;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={<div className="p-8 text-center text-sm text-slate-500">Loading view...</div>}>
            <Routes>
              <Route path="/" element={<RootRedirect />} />
              <Route path="/login" element={<LoginPage />} />

              {/* Engineer PWA */}
              <Route
                path="/app"
                element={
                  <RequireAuth roles={['engineer', 'manager', 'admin']}>
                    <EngineerLayout />
                  </RequireAuth>
                }
              >
                <Route index element={<Home />} />
                <Route path="talk" element={<VoiceSession />} />
                <Route path="jobs/:id" element={<JobDetail />} />
                <Route path="history" element={<History />} />
                <Route path="settings" element={<Settings />} />
              </Route>

              {/* Manager & Admin Panel */}
              <Route
                path="/admin"
                element={
                  <RequireAuth roles={['manager', 'admin']}>
                    <AdminLayout />
                  </RequireAuth>
                }
              >
                <Route index element={<Dashboard />} />
                <Route path="assign" element={<AssignJobs />} />
                <Route path="jobs" element={<Jobs />} />
                <Route path="jobs/:id" element={<AdminJobDetail />} />
                <Route path="approvals" element={<Approvals />} />
                <Route path="reports" element={<ReportsSummaries />} />
                <Route path="audit" element={<AuditLog />} />
                <Route path="engineers" element={<RequireAuth roles={['admin']}><Engineers /></RequireAuth>} />
                <Route path="customers" element={<RequireAuth roles={['admin']}><CustomersAssets /></RequireAuth>} />
                <Route path="parts" element={<RequireAuth roles={['admin']}><PartsInventory /></RequireAuth>} />
                <Route path="policies" element={<RequireAuth roles={['admin']}><Policies /></RequireAuth>} />
                <Route path="knowledge" element={<RequireAuth roles={['admin']}><Knowledge /></RequireAuth>} />
                <Route path="agent-config" element={<RequireAuth roles={['admin']}><AgentConfigPage /></RequireAuth>} />
                <Route path="settings" element={<RequireAuth roles={['admin']}><SettingsPage /></RequireAuth>} />
              </Route>

              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;

