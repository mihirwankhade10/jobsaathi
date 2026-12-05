import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { MockBadge, StatusChip } from '../components/StatusChip';

interface PartsPayload {
  mock_erp_badge: boolean;
  parts: Array<{
    id: number;
    part_code: string;
    name: string;
    aliases: string[];
    unit_price: number;
    stock_qty: number;
    reorder_level: number;
    below_reorder: boolean;
    covered_under_warranty: boolean;
  }>;
  reorder_suggestions: Array<{
    id: number;
    part_code: string;
    part_name: string;
    remaining_stock: number;
    suggested_order_qty: number;
    mock_erp_note: string;
  }>;
  recent_movements: Array<{
    id: number;
    job_number: string;
    part_name: string;
    qty: number;
    created_at: string;
  }>;
}

export function PartsInventory() {
  const qc = useQueryClient();
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [aliases, setAliases] = useState('');
  const [price, setPrice] = useState('500');
  const [qty, setQty] = useState('10');

  const { data } = useQuery({
    queryKey: ['admin-parts'],
    queryFn: () => apiFetch<PartsPayload>('/api/admin/parts'),
  });

  const addMut = useMutation({
    mutationFn: () =>
      apiFetch('/api/admin/parts', {
        method: 'POST',
        body: JSON.stringify({
          part_code: code,
          name,
          aliases: aliases.split(',').map((s) => s.trim()).filter(Boolean),
          unit_price: Number(price),
          stock_qty: Number(qty),
          reorder_level: 5,
          covered_under_warranty: true,
        }),
      }),
    onSuccess: () => {
      setCode('');
      setName('');
      setAliases('');
      void qc.invalidateQueries({ queryKey: ['admin-parts'] });
    },
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2.5">
        <h1 className="text-2xl font-bold">Parts &amp; Inventory</h1>
        <MockBadge label="MOCK ERP INVENTORY" />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          addMut.mutate();
        }}
        className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 grid grid-cols-1 sm:grid-cols-6 gap-2.5"
      >
        <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="Part Code" required className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Part Name" required className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input value={aliases} onChange={(e) => setAliases(e.target.value)} placeholder="Aliases (comma)" className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input type="number" value={price} onChange={(e) => setPrice(e.target.value)} placeholder="Price" className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <input type="number" value={qty} onChange={(e) => setQty(e.target.value)} placeholder="Stock" className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm" />
        <button type="submit" className="rounded-xl bg-blue-600 text-white text-sm font-semibold px-4 py-2">
          Add Part
        </button>
      </form>

      {data && data.reorder_suggestions.length > 0 && (
        <div className="rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 p-4 space-y-2">
          <div className="text-xs font-bold uppercase text-amber-800 dark:text-amber-200">
            Mock Reorder Suggestions ({data.reorder_suggestions.length})
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
            {data.reorder_suggestions.map((r) => (
              <div key={r.id} className="bg-white dark:bg-slate-900 rounded-xl p-2.5 border border-amber-200 dark:border-amber-800 flex justify-between">
                <span>
                  <span className="font-semibold">{r.part_name}</span> ({r.part_code}) · Left: {r.remaining_stock}
                </span>
                <span className="font-bold text-amber-700">Order +{r.suggested_order_qty}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 dark:border-slate-800 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3">Code</th>
              <th className="px-4 py-3">Name &amp; Hinglish Aliases</th>
              <th className="px-4 py-3 text-right">Price</th>
              <th className="px-4 py-3 text-right">Stock / Reorder</th>
              <th className="px-4 py-3">Warranty</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {(data?.parts || []).map((p) => (
              <tr key={p.id}>
                <td className="px-4 py-3 font-mono text-xs">{p.part_code}</td>
                <td className="px-4 py-3">
                  <div className="font-medium">{p.name}</div>
                  <div className="text-xs text-slate-400">{p.aliases.join(', ')}</div>
                </td>
                <td className="px-4 py-3 text-right font-semibold">Rs {p.unit_price.toFixed(0)}</td>
                <td className="px-4 py-3 text-right">
                  <span className={`font-bold ${p.below_reorder ? 'text-amber-600' : ''}`}>
                    {p.stock_qty}
                  </span>{' '}
                  <span className="text-xs text-slate-400">/ {p.reorder_level}</span>
                </td>
                <td className="px-4 py-3">
                  <StatusChip value={p.covered_under_warranty ? 'in_warranty' : 'out_of_warranty'} label={p.covered_under_warranty ? 'Covered' : 'Non-warranty'} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

