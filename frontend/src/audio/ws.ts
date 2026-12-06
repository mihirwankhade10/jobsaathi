export type AgentState = 'listening' | 'thinking' | 'speaking' | 'waiting_approval' | 'idle';

export interface DraftPart {
  id: number;
  part_id: number;
  part_code: string;
  name: string;
  qty: number;
  unit_price: number;
  serial_number_of_old_part?: string | null;
  serial_number_of_new_part?: string | null;
}

export interface DraftDocument {
  id: number;
  doc_type: string;
  verified: boolean;
  extracted_data?: Record<string, unknown>;
}

export interface JobDraft {
  job_id: number;
  job_number: string;
  status: string;
  customer_id: number;
  customer_name: string;
  asset_id: number;
  asset_serial: string;
  product_model: string;
  issue_description: string;
  resolution: string;
  warranty_decision?: string | null;
  billing_type?: string | null;
  parts: DraftPart[];
  documents: DraftDocument[];
  required_doc_types: string[];
  missing_docs: string[];
  missing_fields: string[];
  is_complete: boolean;
  labour_charge: number;
  parts_total: number;
  discount_pct: number;
  discount_amount: number;
  total_amount: number;
  oem_claim_amount: number;
  claim_ready: boolean;
  errors_caught_count: number;
  approvals: Array<{
    id: number;
    type: string;
    status: string;
    requested_value: string;
    reason: string;
    decision_note?: string | null;
  }>;
}

export type ServerWsEvent =
  | { type: 'transcript'; speaker: 'engineer' | 'agent'; text: string; final: boolean }
  | { type: 'interrupted' }
  | { type: 'action'; name: string; status: 'running' | 'done' | 'error'; summary: string; duration_ms: number }
  | { type: 'draft'; draft: JobDraft }
  | { type: 'request_document'; doc_type: string; reason: string }
  | { type: 'approval_update'; status: string; note: string; job_id?: number }
  | { type: 'state'; value: AgentState }
  | { type: 'agent_profile'; persona_name: string; voice_name: string }
  | { type: 'error'; message: string };

export interface VoiceSocketOptions {
  token: string;
  jobId?: number | null;
  customerId?: number | null;
  languageHint?: string;
  onJson: (event: ServerWsEvent) => void;
  onAudio: (pcm24k: ArrayBuffer) => void;
  onStatusChange: (status: 'connecting' | 'connected' | 'reconnecting' | 'closed') => void;
}

export class VoiceSocketClient {
  private ws: WebSocket | null = null;
  private closedByUser = false;
  private reconnectAttempt = 0;
  private timer: number | null = null;
  private keepaliveTimer: number | null = null;
  private opts: VoiceSocketOptions;

  constructor(opts: VoiceSocketOptions) {
    this.opts = opts;
  }

  public connect(): void {
    this.closedByUser = false;
    this.openSocket();
  }

  private openSocket(): void {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const params = new URLSearchParams({ token: this.opts.token });
    if (this.opts.jobId) params.set('job_id', String(this.opts.jobId));
    if (this.opts.customerId) params.set('customer_id', String(this.opts.customerId));
    if (this.opts.languageHint) params.set('language_hint', this.opts.languageHint);

    this.opts.onStatusChange(this.reconnectAttempt > 0 ? 'reconnecting' : 'connecting');
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/session?${params.toString()}`);
    ws.binaryType = 'arraybuffer';
    this.ws = ws;

    ws.onopen = () => {
      this.reconnectAttempt = 0;
      this.opts.onStatusChange('connected');
      this.sendJson({
        type: 'start',
        language_hint: this.opts.languageHint,
        job_id: this.opts.jobId || undefined,
        customer_id: this.opts.customerId || undefined,
      });
      if (this.keepaliveTimer) clearInterval(this.keepaliveTimer);
      this.keepaliveTimer = window.setInterval(() => {
        this.sendJson({ type: 'ping' });
      }, 25000);
    };

    ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer) {
        this.opts.onAudio(ev.data);
      } else if (typeof ev.data === 'string') {
        try {
          const parsed = JSON.parse(ev.data) as ServerWsEvent;
          this.opts.onJson(parsed);
        } catch {
          // ignore malformed frames
        }
      }
    };

    ws.onclose = (ev) => {
      this.ws = null;
      if (this.keepaliveTimer) {
        clearInterval(this.keepaliveTimer);
        this.keepaliveTimer = null;
      }
      if (this.closedByUser || ev.code === 4401 || ev.code === 4403 || ev.code === 4429) {
        this.opts.onStatusChange('closed');
        return;
      }
      this.opts.onStatusChange('reconnecting');
      const delayMs = Math.min(8000, 800 * Math.pow(1.6, this.reconnectAttempt));
      this.reconnectAttempt += 1;
      this.timer = window.setTimeout(() => this.openSocket(), delayMs);
    };
  }

  public sendAudio(pcm16: ArrayBuffer): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(pcm16);
    }
  }

  public sendJson(payload: Record<string, unknown>): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  public close(): void {
    this.closedByUser = true;
    if (this.keepaliveTimer) {
      clearInterval(this.keepaliveTimer);
      this.keepaliveTimer = null;
    }
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    if (this.ws) {
      try {
        this.sendJson({ type: 'end' });
        this.ws.close();
      } catch {
        // ignore
      }
      this.ws = null;
    }
    this.opts.onStatusChange('closed');
  }
}

