import React from 'react';
import { Camera, CheckCircle2, CircleAlert, IndianRupee, Package, ShieldAlert } from 'lucide-react';
import { JobDraft } from '../audio/ws';
import { StatusChip } from '../components/StatusChip';

interface DraftCardProps {
  draft: JobDraft;
  onRequestUpload?: (docType: string) => void;
}

export function DraftCard({ draft, onRequestUpload }: DraftCardProps) {
  return (
    <div
      data-testid="job-draft-card"
      className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 shadow-sm space-y-3 transition-all duration-300"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-mono font-semibold text-slate-500">{draft.job_number}</span>
            <StatusChip value={draft.status} />
          </div>
          <h3 className="text-base font-bold text-slate-900 dark:text-white mt-0.5">
            {draft.customer_name || 'Identifying customer...'}
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {draft.product_model} {draft.asset_serial ? `· ${draft.asset_serial}` : ''}
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          {draft.warranty_decision && <StatusChip value={draft.warranty_decision} />}
          {draft.billing_type && <StatusChip value={draft.billing_type} />}
        </div>
      </div>

      {draft.errors_caught_count > 0 && (
        <div className="flex items-center gap-2 rounded-xl bg-amber-50 dark:bg-amber-950/50 border border-amber-200 dark:border-amber-800 px-3 py-2 text-xs text-amber-800 dark:text-amber-200">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>{draft.errors_caught_count} claim error(s) caught on site</span>
        </div>
      )}

      {draft.issue_description && (
        <div className="text-xs text-slate-700 dark:text-slate-300 bg-slate-50 dark:bg-slate-800/70 rounded-xl p-2.5">
          <span className="font-semibold">Issue:</span> {draft.issue_description}
        </div>
      )}

      {/* Parts list */}
      {draft.parts.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-xs font-semibold text-slate-500 flex items-center gap-1">
            <Package className="w-3.5 h-3.5" /> Parts Replaced
          </div>
          <div className="divide-y divide-slate-100 dark:divide-slate-800 rounded-xl border border-slate-100 dark:border-slate-800">
            {draft.parts.map((p) => (
              <div key={p.id || p.part_id} className="px-3 py-2 flex items-center justify-between text-xs">
                <div>
                  <span className="font-medium text-slate-800 dark:text-slate-200">{p.name}</span>
                  <span className="text-slate-400 ml-1.5">×{p.qty}</span>
                  {(p.serial_number_of_old_part || p.serial_number_of_new_part) && (
                    <div className="text-[11px] text-slate-400">
                      {p.serial_number_of_old_part ? `Old: ${p.serial_number_of_old_part} ` : ''}
                      {p.serial_number_of_new_part ? `New: ${p.serial_number_of_new_part}` : ''}
                    </div>
                  )}
                </div>
                <span className="font-semibold">Rs {(p.unit_price * p.qty).toFixed(0)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Required Documents Checklist */}
      {draft.required_doc_types.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-xs font-semibold text-slate-500">Required Proof</div>
          <div className="flex flex-wrap gap-1.5">
            {draft.required_doc_types.map((docType) => {
              const uploaded = draft.documents.find((d) => d.doc_type === docType);
              return (
                <button
                  key={docType}
                  type="button"
                  onClick={() => !uploaded && onRequestUpload?.(docType)}
                  className={`min-h-[36px] px-2.5 py-1 rounded-xl text-xs font-medium flex items-center gap-1.5 border transition ${
                    uploaded
                      ? uploaded.verified
                        ? 'bg-emerald-50 border-emerald-200 text-emerald-800 dark:bg-emerald-950/40 dark:border-emerald-800 dark:text-emerald-300'
                        : 'bg-amber-50 border-amber-200 text-amber-800 dark:bg-amber-950/40 dark:border-amber-800 dark:text-amber-200'
                      : 'bg-slate-50 border-dashed border-slate-300 text-slate-700 hover:bg-blue-50 dark:bg-slate-800 dark:border-slate-700 dark:text-slate-300'
                  }`}
                >
                  {uploaded ? (
                    <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                  ) : (
                    <Camera className="w-3.5 h-3.5 shrink-0 text-blue-600" />
                  )}
                  <span className="capitalize">{docType.replace(/_/g, ' ')}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {draft.missing_fields.length > 0 && (
        <div className="flex items-center gap-1.5 text-xs text-amber-700 dark:text-amber-300">
          <CircleAlert className="w-3.5 h-3.5 shrink-0" />
          <span>Missing: {draft.missing_fields.map((f) => f.replace(/_/g, ' ')).join(', ')}</span>
        </div>
      )}

      {/* Totals */}
      <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-sm">
        <div className="text-xs text-slate-500">
          Parts Rs {draft.parts_total.toFixed(0)} · Labour Rs {draft.labour_charge.toFixed(0)}
          {draft.discount_pct > 0 ? ` · Disc ${draft.discount_pct.toFixed(0)}%` : ''}
        </div>
        <div className="font-bold text-slate-900 dark:text-white flex items-center gap-0.5">
          <IndianRupee className="w-3.5 h-3.5" />
          {draft.billing_type === 'warranty_claim'
            ? `0 (Claim Rs ${draft.oem_claim_amount.toFixed(0)})`
            : draft.total_amount.toFixed(0)}
        </div>
      </div>

      {/* Approvals if any */}
      {draft.approvals.length > 0 && (
        <div className="space-y-1">
          {draft.approvals.map((a) => (
            <div
              key={a.id}
              className="flex items-center justify-between rounded-xl bg-slate-50 dark:bg-slate-800 px-3 py-2 text-xs"
            >
              <span>
                Approval ({a.type} {a.requested_value})
              </span>
              <StatusChip value={a.status} />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

