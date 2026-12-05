import React from 'react';

const STATUS_STYLES: Record<string, string> = {
  closed: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  approved: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  in_warranty: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  amc: 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300',
  proposed: 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300',
  draft: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300',
  out_of_warranty: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  closed_pending_approval: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  pending: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  goodwill: 'bg-purple-100 text-purple-800 dark:bg-purple-950 dark:text-purple-300',
  rejected: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  cancelled: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  paid: 'bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300',
  warranty_claim: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
};

export function StatusChip({ value, label }: { value?: string | null; label?: string }) {
  const key = (value || 'draft').toLowerCase();
  const cls = STATUS_STYLES[key] || STATUS_STYLES.draft;
  const display = label || key.replace(/_/g, ' ');
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold capitalize ${cls}`}>
      {display}
    </span>
  );
}

export function MockBadge({ label = 'MOCK' }: { label?: string }) {
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200 border border-amber-300 dark:border-amber-700 text-[10px] font-bold tracking-wide uppercase">
      {label}
    </span>
  );
}

