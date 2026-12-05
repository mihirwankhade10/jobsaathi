import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Upload } from 'lucide-react';
import { apiFetch, getStoredToken } from '../api/client';
import { StatusChip } from '../components/StatusChip';

interface CustomerRow {
  id: number;
  name: string;
  phone: string;
  address: string;
  city: string;
  preferred_language: string;
  assets: Array<{
    id: number;
    model: string;
    category: string;
    serial_number: string;
    warranty_end: string;
    amc_active: boolean;
  }>;
}

export function CustomersAssets() {
  const qc = useQueryClient();
  const [q, setQ] = useState('');
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [city, setCity] = useState('');
  const [address, setAddress] = useState('');
  const [msg, setMsg] = useState('');

  const { data: customers } = useQuery({
    queryKey: ['admin-customers', q],
    queryFn: () => apiFetch<CustomerRow[]>(`/api/admin/customers?q=${encodeURIComponent(q)}`),
  });

  const addMut = useMutation({
    mutationFn: () =>
      apiFetch('/api/admin/customers', {
        method: 'POST',
        body: JSON.stringify({ name, phone, city, address, preferred_language: 'Hinglish' }),
      }),
    onSuccess: () => {
      setName('');
      setPhone('');
      setCity('');
      setAddress('');
      setMsg('Customer created.');
      void qc.invalidateQueries({ queryKey: ['admin-customers'] });
    },
  });

  const handleCsvUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const token = getStoredToken();
    const resp = await fetch('/api/admin/customers/import-csv', {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: fd,
    });
    const data = await resp.json();
    setMsg(`Imported ${data.imported_customers} customers and ${data.imported_assets} assets.`);
    void qc.invalidateQueries({ queryKey: ['admin-customers'] });
    e.target.value = '';
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">Customers &amp; Installed Assets</h1>
        <label className="cursor-pointer inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-xs font-semibold">
          <Upload className="w-4 h-4" /> Import CSV
          <input type="file" accept=".csv" onChange={handleCsvUpload} className="hidden" />
        </label>
      </div>

      {msg && <div className="rounded-xl bg-blue-50 dark:bg-blue-950/50 px-4 py-2 text-xs">{msg}</div>}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          addMut.mutate();
        }}
        className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 grid grid-cols-1 sm:grid-cols-5 gap-2.5"
      >
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Customer Name" required className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Phone" required className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input value={city} onChange={(e) => setCity(e.target.value)} placeholder="City" className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Address" className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <button type="submit" className="rounded-xl bg-blue-600 text-white text-sm font-semibold px-4 py-2">
          Add Customer
        </button>
      </form>

      <input
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Filter customers by name, phone, or city..."
        className="w-full max-w-md px-3.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm"
      />

      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 dark:border-slate-800 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Customer</th>
              <th className="px-4 py-3">City / Address</th>
              <th className="px-4 py-3">Installed Assets &amp; Warranty End</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {(customers || []).map((c) => (
              <tr key={c.id}>
                <td className="px-4 py-3">
                  <div className="font-semibold">{c.name}</div>
                  <div className="text-xs text-slate-500">{c.phone}</div>
                </td>
                <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-300">
                  {c.city} · {c.address}
                </td>
                <td className="px-4 py-3 space-y-1">
                  {c.assets.map((a) => (
                    <div key={a.id} className="flex items-center gap-2 text-xs">
                      <span className="font-mono font-semibold">{a.serial_number}</span>
                      <span className="text-slate-500">{a.model}</span>
                      <StatusChip value={a.amc_active ? 'amc' : 'draft'} label={a.amc_active ? 'AMC Active' : `Exp ${a.warranty_end}`} />
                    </div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

