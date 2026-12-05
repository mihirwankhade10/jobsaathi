import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { apiFetch } from '../api/client';
import { StatusChip } from '../components/StatusChip';

interface UserRow {
  id: number;
  name: string;
  email?: string | null;
  phone?: string | null;
  role: 'engineer' | 'manager' | 'admin';
  preferred_language: string;
  manager_id?: number | null;
  active: boolean;
  discount_limit_pct?: number | null;
  jobs_total: number;
  jobs_closed: number;
}

const LANGUAGES = ['Hinglish', 'Hindi', 'English', 'Marathi', 'Tamil'];

export function Engineers() {
  const qc = useQueryClient();
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [secret, setSecret] = useState('1234');
  const [role, setRole] = useState<'engineer' | 'manager' | 'admin'>('engineer');
  const [lang, setLang] = useState('Hinglish');
  const [managerId, setManagerId] = useState('');
  const [discountLimit, setDiscountLimit] = useState('');
  const [msg, setMsg] = useState('');

  const { data: users } = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => apiFetch<UserRow[]>('/api/admin/users'),
  });

  const managers = (users || []).filter((u) => u.role === 'manager' || u.role === 'admin');

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch('/api/admin/users', {
        method: 'POST',
        body: JSON.stringify({
          name,
          phone: phone || null,
          email: email || null,
          secret,
          role,
          preferred_language: lang,
          manager_id: managerId ? Number(managerId) : null,
          discount_limit_pct: discountLimit ? Number(discountLimit) : null,
        }),
      }),
    onSuccess: () => {
      setName('');
      setPhone('');
      setEmail('');
      setDiscountLimit('');
      setMsg('User added.');
      void qc.invalidateQueries({ queryKey: ['admin-users'] });
    },
    onError: (err) => setMsg(err instanceof Error ? err.message : 'Failed'),
  });

  const updateMut = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      apiFetch(`/api/admin/users/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: () => {
      setMsg('User updated.');
      void qc.invalidateQueries({ queryKey: ['admin-users'] });
    },
    onError: (err) => setMsg(err instanceof Error ? err.message : 'Update failed'),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Engineers &amp; Users</h1>
          <p className="text-xs text-slate-500">
            Create and manage field engineers, managers, languages, discount limits, and job assignments.
          </p>
        </div>
        <Link
          to="/admin/assign"
          className="px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold"
        >
          + Assign Jobs
        </Link>
      </div>

      {msg && <div className="rounded-xl bg-blue-50 dark:bg-blue-950/50 px-4 py-2 text-xs">{msg}</div>}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          createMut.mutate();
        }}
        className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 grid grid-cols-1 sm:grid-cols-4 gap-2.5"
      >
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Full name" required className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Phone" className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email (optional)" className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input value={secret} onChange={(e) => setSecret(e.target.value)} placeholder="PIN / Password" required className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <select value={role} onChange={(e) => setRole(e.target.value as 'engineer' | 'manager' | 'admin')} className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm">
          <option value="engineer">Engineer</option>
          <option value="manager">Manager</option>
          <option value="admin">Admin</option>
        </select>
        <select value={lang} onChange={(e) => setLang(e.target.value)} className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm">
          {LANGUAGES.map((l) => (
            <option key={l} value={l}>{l}</option>
          ))}
        </select>
        <select value={managerId} onChange={(e) => setManagerId(e.target.value)} className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm">
          <option value="">No Manager Assigned</option>
          {managers.map((m) => (
            <option key={m.id} value={m.id}>Mgr: {m.name}</option>
          ))}
        </select>
        <div className="flex gap-2">
          <input type="number" min="0" max="50" value={discountLimit} onChange={(e) => setDiscountLimit(e.target.value)} placeholder="Disc % limit" className="w-28 px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
          <button type="submit" className="flex-1 rounded-xl bg-blue-600 text-white text-sm font-semibold px-4 py-2">
            Add User
          </button>
        </div>
      </form>

      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 dark:border-slate-800 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Name &amp; Contact</th>
              <th className="px-4 py-3">Role / Language</th>
              <th className="px-4 py-3">Manager</th>
              <th className="px-4 py-3">Jobs Closed</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {(users || []).map((u) => (
              <tr key={u.id}>
                <td className="px-4 py-3">
                  <div className="font-medium">{u.name}</div>
                  <div className="text-xs text-slate-500">{u.phone || u.email}</div>
                </td>
                <td className="px-4 py-3 text-xs space-y-1">
                  <div className="flex items-center gap-1.5">
                    <span className="capitalize font-semibold">{u.role}</span>
                    <select
                      aria-label={`Language for ${u.name}`}
                      value={u.preferred_language}
                      onChange={(e) => updateMut.mutate({ id: u.id, body: { preferred_language: e.target.value } })}
                      className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs"
                    >
                      {LANGUAGES.map((l) => (
                        <option key={l} value={l}>{l}</option>
                      ))}
                    </select>
                  </div>
                  {u.discount_limit_pct !== null && u.discount_limit_pct !== undefined && (
                    <div className="text-[11px] text-slate-400">Discount limit: {u.discount_limit_pct}%</div>
                  )}
                </td>
                <td className="px-4 py-3 text-xs">
                  {u.role === 'engineer' ? (
                    <select
                      aria-label={`Manager for ${u.name}`}
                      value={u.manager_id ?? ''}
                      onChange={(e) =>
                        updateMut.mutate({
                          id: u.id,
                          body: { manager_id: e.target.value ? Number(e.target.value) : null },
                        })
                      }
                      className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs"
                    >
                      <option value="">None</option>
                      {managers.map((m) => (
                        <option key={m.id} value={m.id}>{m.name}</option>
                      ))}
                    </select>
                  ) : (
                    <span className="text-slate-400">—</span>
                  )}
                </td>
                <td className="px-4 py-3 text-xs font-semibold">
                  {u.jobs_closed} / {u.jobs_total}
                </td>
                <td className="px-4 py-3">
                  <StatusChip value={u.active ? 'approved' : 'rejected'} label={u.active ? 'Active' : 'Inactive'} />
                </td>
                <td className="px-4 py-3 text-right space-x-1.5 whitespace-nowrap">
                  {u.role === 'engineer' && u.active && (
                    <Link
                      to={`/admin/assign?engineerId=${u.id}`}
                      className="inline-block px-2.5 py-1 rounded-lg bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 text-xs font-semibold"
                    >
                      Assign Job
                    </Link>
                  )}
                  <button
                    type="button"
                    onClick={() => updateMut.mutate({ id: u.id, body: { active: !u.active } })}
                    className="px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold"
                  >
                    {u.active ? 'Deactivate' : 'Activate'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      updateMut.mutate({ id: u.id, body: { new_secret: '1234' } });
                      setMsg(`PIN reset to 1234 for ${u.name}`);
                    }}
                    className="px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold"
                  >
                    Reset PIN
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
