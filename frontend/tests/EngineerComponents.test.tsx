import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { DraftCard } from '../src/engineer/DraftCard';
import { StatusChip } from '../src/components/StatusChip';
import { VoiceSession } from '../src/engineer/VoiceSession';
import { JobDraft } from '../src/audio/ws';

let mockOnJson: ((ev: unknown) => void) | null = null;

vi.mock('../src/auth/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 3, name: 'Sameer Khan', role: 'engineer', preferred_language: 'Hinglish', active: true },
    token: 'test-token',
    loading: false,
    dark: false,
    toggleDark: vi.fn(),
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

vi.mock('../src/audio/ws', () => ({
  VoiceSocketClient: class {
    constructor(opts: { onJson: (ev: unknown) => void }) {
      mockOnJson = opts.onJson;
    }
    connect() {}
    sendAudio() {}
    sendJson() {}
    close() {}
  },
}));

describe('Engineer UI Components', () => {
  const sampleDraft: JobDraft = {
    job_id: 1,
    job_number: 'JOB-202612-0001',
    status: 'proposed',
    customer_id: 1,
    customer_name: 'Rajesh Gupta (Gupta ji)',
    asset_id: 1,
    asset_serial: 'CBAC2020031501',
    product_model: 'CB-SAC-15T-INV',
    issue_description: 'Compressor not cooling',
    resolution: 'Replaced compressor',
    warranty_decision: 'out_of_warranty',
    billing_type: 'paid',
    parts: [
      {
        id: 1,
        part_id: 1,
        part_code: 'PART-COMP-15T',
        name: 'Inverter Compressor 1.5T',
        qty: 1,
        unit_price: 4200,
      },
    ],
    documents: [],
    required_doc_types: ['serial_plate_photo', 'customer_signoff'],
    missing_docs: ['serial_plate_photo', 'customer_signoff'],
    missing_fields: [],
    is_complete: false,
    labour_charge: 650,
    parts_total: 4200,
    discount_pct: 0,
    discount_amount: 0,
    total_amount: 4850,
    oem_claim_amount: 0,
    claim_ready: false,
    errors_caught_count: 1,
    approvals: [],
  };

  it('renders DraftCard with customer, parts, warranty error alert, and totals', () => {
    const onReq = vi.fn();
    render(<DraftCard draft={sampleDraft} onRequestUpload={onReq} />);
    expect(screen.getByText('Rajesh Gupta (Gupta ji)')).toBeInTheDocument();
    expect(screen.getByText('Inverter Compressor 1.5T')).toBeInTheDocument();
    expect(screen.getByText(/1 claim error\(s\) caught on site/i)).toBeInTheDocument();
    expect(screen.getByText(/4850/)).toBeInTheDocument();
  });

  it('renders StatusChip nicely formatted', () => {
    render(<StatusChip value="out_of_warranty" />);
    expect(screen.getByText('out of warranty')).toBeInTheDocument();
  });

  it('transitions VoiceSession to Job Done screen with Go to Dashboard when job closes', async () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <VoiceSession />
        </MemoryRouter>
      </QueryClientProvider>
    );
    expect(mockOnJson).not.toBeNull();
    const { act } = await import('@testing-library/react');
    act(() => {
      mockOnJson?.({
        type: 'draft',
        draft: { ...sampleDraft, status: 'closed' },
      });
    });
    expect(screen.getByTestId('job-done-screen')).toBeInTheDocument();
    expect(screen.getByText('Job Done & Saved!')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Go to Dashboard/i })).toBeInTheDocument();
  });
});

