import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  ArrowRight,
  Camera,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  FileText,
  Keyboard,
  Mic,
  MicOff,
  RotateCcw,
  Send,
  ShieldCheck,
  WifiOff,
  X,
} from 'lucide-react';
import { uploadJobDocument } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { MicCaptureController, startMicCapture } from '../audio/capture';
import { Pcm24kPlayer } from '../audio/player';
import { AgentState, JobDraft, ServerWsEvent, VoiceSocketClient } from '../audio/ws';
import { DraftCard } from './DraftCard';

interface CaptionItem {
  id: number;
  speaker: 'engineer' | 'agent';
  text: string;
  final: boolean;
}

interface ActionItem {
  id: number;
  name: string;
  status: 'running' | 'done' | 'error';
  summary: string;
  duration_ms: number;
}

export function VoiceSession() {
  const { user, token } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const initialJobId = searchParams.get('jobId') ? Number(searchParams.get('jobId')) : null;
  const languagePref = localStorage.getItem('jobsaathi_lang') || user?.preferred_language || 'Hinglish';
  const pushToTalk = localStorage.getItem('jobsaathi_ptt') === '1';

  const [wsStatus, setWsStatus] = useState<'connecting' | 'connected' | 'reconnecting' | 'closed'>('connecting');
  const [agentState, setAgentState] = useState<AgentState>('idle');
  const [agentName, setAgentName] = useState<string>('Gayatri');
  const [audioPlaying, setAudioPlaying] = useState(false);
  const [micActive, setMicActive] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [micPermissionMsg, setMicPermissionMsg] = useState('');
  const [showMicExplain, setShowMicExplain] = useState(false);
  const [pausedBySystem, setPausedBySystem] = useState(false);
  const [typedOpen, setTypedOpen] = useState(false);
  const [typedText, setTypedText] = useState('');
  const [captions, setCaptions] = useState<CaptionItem[]>([]);
  const [actions, setActions] = useState<ActionItem[]>([]);
  const [actionsExpanded, setActionsExpanded] = useState(false);
  const [draft, setDraft] = useState<JobDraft | null>(null);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [uploadPrompt, setUploadPrompt] = useState<{ docType: string; reason: string } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadFeedback, setUploadFeedback] = useState('');
  const [bannerMsg, setBannerMsg] = useState('');

  const wsRef = useRef<VoiceSocketClient | null>(null);
  const micRef = useRef<MicCaptureController | null>(null);
  const playerRef = useRef<Pcm24kPlayer>(new Pcm24kPlayer());
  const wakeLockRef = useRef<{ release: () => Promise<void> } | null>(null);
  const lastTurnStartRef = useRef<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const nextIdRef = useRef(1);

  const pushCaption = useCallback((speaker: 'engineer' | 'agent', text: string, final: boolean) => {
    const clean = text.trim();
    if (!clean || clean.toLowerCase() === '<noise>' || clean.toLowerCase() === '[noise]') {
      return;
    }
    setCaptions((prev) => {
      // Find last non-final bubble for this speaker so interleaved turns never duplicate
      for (let i = prev.length - 1; i >= 0; i--) {
        if (prev[i].speaker === speaker && !prev[i].final) {
          const copy = [...prev];
          copy[i] = { ...copy[i], text: clean, final };
          return copy;
        }
      }
      const lastSame = [...prev].reverse().find((c) => c.speaker === speaker);
      if (final && lastSame && lastSame.final && lastSame.text === clean) {
        return prev;
      }
      const id = nextIdRef.current++;
      return [...prev.slice(-16), { id, speaker, text: clean, final }];
    });
  }, []);

  // Connect WebSocket session
  useEffect(() => {
    if (!token) return;
    playerRef.current.setOnPlaybackChange((playing) => setAudioPlaying(playing));
    const client = new VoiceSocketClient({
      token,
      jobId: initialJobId,
      languageHint: languagePref,
      onStatusChange: (st) => setWsStatus(st),
      onAudio: (pcm24k) => {
        if (lastTurnStartRef.current !== null) {
          const ms = Math.round(performance.now() - lastTurnStartRef.current);
          lastTurnStartRef.current = null;
          setLatencyMs(ms);
          client.sendJson({ type: 'client_latency', ms });
        }
        playerRef.current.enqueuePcm16(pcm24k);
      },
      onJson: (ev: ServerWsEvent) => {
        if (ev.type === 'state') {
          setAgentState(ev.value);
        } else if (ev.type === 'agent_profile') {
          if (ev.persona_name) setAgentName(ev.persona_name);
        } else if (ev.type === 'transcript') {
          if (ev.speaker === 'agent' && lastTurnStartRef.current !== null) {
            const ms = Math.round(performance.now() - lastTurnStartRef.current);
            lastTurnStartRef.current = null;
            setLatencyMs(ms);
          }
          pushCaption(ev.speaker, ev.text, ev.final);
        } else if (ev.type === 'interrupted') {
          playerRef.current.flush();
          setAgentState('listening');
        } else if (ev.type === 'action') {
          setActions((prev) => {
            const idx = prev.findIndex((a) => a.name === ev.name && a.status === 'running');
            if (idx >= 0 && ev.status !== 'running') {
              const copy = [...prev];
              copy[idx] = { ...copy[idx], status: ev.status, summary: ev.summary, duration_ms: ev.duration_ms };
              return copy;
            }
            return [...prev.slice(-20), { id: nextIdRef.current++, ...ev }];
          });
        } else if (ev.type === 'draft') {
          setDraft(ev.draft);
          if (ev.draft.status === 'closed' || ev.draft.status === 'closed_pending_approval') {
            micRef.current?.setMuted(true);
            setMicActive(false);
            void queryClient.invalidateQueries({ queryKey: ['engineer-stats'] });
            void queryClient.invalidateQueries({ queryKey: ['engineer-jobs'] });
          }
        } else if (ev.type === 'request_document') {
          setUploadPrompt({ docType: ev.doc_type, reason: ev.reason });
        } else if (ev.type === 'approval_update') {
          setBannerMsg(`Manager ${ev.status} request${ev.note ? `: ${ev.note}` : ''}`);
        } else if (ev.type === 'error') {
          setBannerMsg(ev.message);
          if (ev.message.toLowerCase().includes('typed mode')) {
            setTypedOpen(true);
          }
        }
      },
    });
    wsRef.current = client;
    client.connect();

    return () => {
      client.close();
      void micRef.current?.stop();
      void playerRef.current.close();
      void wakeLockRef.current?.release();
    };
  }, [token, initialJobId, languagePref, pushCaption]);

  // Handle page visibility / phone call interruption
  useEffect(() => {
    const onVis = () => {
      if (document.hidden && micActive) {
        micRef.current?.setMuted(true);
        playerRef.current.flush();
        setMicActive(false);
        setPausedBySystem(true);
      }
    };
    document.addEventListener('visibilitychange', onVis);
    return () => document.removeEventListener('visibilitychange', onVis);
  }, [micActive]);

  const requestWakeLock = async () => {
    try {
      if ('wakeLock' in navigator) {
        const wl = await (navigator as unknown as { wakeLock: { request: (t: string) => Promise<{ release: () => Promise<void> }> } }).wakeLock.request('screen');
        wakeLockRef.current = wl;
      }
    } catch {
      // wake lock optional
    }
  };

  const enableMicNow = async () => {
    setShowMicExplain(false);
    setMicPermissionMsg('');
    setPausedBySystem(false);
    playerRef.current.initFromGesture();
    void requestWakeLock();

    if (micRef.current) {
      micRef.current.setMuted(false);
      setMicActive(true);
      wsRef.current?.sendJson({ type: 'mic_ready' });
      return;
    }

    try {
      const controller = await startMicCapture(
        (pcm16) => {
          const samples = new Int16Array(pcm16);
          let sumSq = 0;
          for (let i = 0; i < samples.length; i += 4) {
            sumSq += samples[i] * samples[i];
          }
          const rms = Math.sqrt(sumSq / Math.max(1, samples.length / 4));
          if (rms > 250) {
            lastTurnStartRef.current = performance.now();
          }
          setMicLevel(Math.min(100, Math.round((rms / 2500) * 100)));
          wsRef.current?.sendAudio(pcm16);
        },
        () => {
          setMicActive(false);
          setMicLevel(0);
          setPausedBySystem(true);
        }
      );
      micRef.current = controller;
      setMicActive(true);
      wsRef.current?.sendJson({ type: 'mic_ready' });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'unknown';
      if (msg === 'permission_denied') {
        setMicPermissionMsg('Microphone permission was denied. You can enable it in browser settings or use Typed Mode below.');
      } else if (msg === 'no_device') {
        setMicPermissionMsg('No microphone detected on this device. Switched to Typed Mode.');
      } else {
        setMicPermissionMsg('Could not access microphone on this browser. Switched to Typed Mode.');
      }
      setTypedOpen(true);
    }
  };

  const toggleMic = () => {
    if (micActive) {
      micRef.current?.setMuted(true);
      setMicActive(false);
      setMicLevel(0);
      return;
    }
    if (!micRef.current && !localStorage.getItem('jobsaathi_mic_explained')) {
      localStorage.setItem('jobsaathi_mic_explained', '1');
      setShowMicExplain(true);
      return;
    }
    void enableMicNow();
  };

  const sendTypedTurn = (e?: React.FormEvent) => {
    e?.preventDefault();
    const txt = typedText.trim();
    if (!txt) return;
    lastTurnStartRef.current = performance.now();
    wsRef.current?.sendJson({ type: 'text', text: txt });
    setTypedText('');
  };

  const handleConfirm = () => {
    if (!draft) return;
    wsRef.current?.sendJson({ type: 'confirm_draft', draft_id: draft.job_id });
  };

  const handleCancelProposal = () => {
    if (!draft) return;
    wsRef.current?.sendJson({ type: 'cancel_draft', draft_id: draft.job_id });
  };

  const handleUndo = () => {
    wsRef.current?.sendJson({ type: 'undo' });
  };

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !draft) return;
    const docType = uploadPrompt?.docType || draft.missing_docs[0] || 'serial_plate_photo';
    setUploading(true);
    setUploadFeedback('');
    try {
      const res = await uploadJobDocument(draft.job_id, docType, file);
      const docId = Number(res.id);
      const ext = (res.extracted_data || {}) as Record<string, unknown>;
      if (res.serial_mismatch) {
        setUploadFeedback(`Serial mismatch! Read "${String(ext.serial_number || '')}". Please verify or retake.`);
      } else if (ext.serial_number) {
        setUploadFeedback(`Read serial: ${String(ext.serial_number)} (verified: ${String(res.verified)})`);
      } else {
        setUploadFeedback(`${docType.replace(/_/g, ' ')} uploaded successfully.`);
      }
      if (res.draft) {
        setDraft(res.draft as JobDraft);
      }
      wsRef.current?.sendJson({ type: 'document_uploaded', document_id: docId });
      setUploadPrompt(null);
    } catch (err) {
      setUploadFeedback(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const effectiveState: AgentState = audioPlaying && agentState !== 'thinking' ? 'speaking' : agentState;

  const orbColors: Record<AgentState, string> = {
    listening: 'from-blue-500 to-cyan-500 shadow-blue-500/40',
    thinking: 'from-indigo-500 to-purple-500 shadow-indigo-500/40',
    speaking: 'from-emerald-500 to-teal-500 shadow-emerald-500/40',
    waiting_approval: 'from-amber-500 to-orange-500 shadow-amber-500/40',
    idle: 'from-slate-400 to-slate-500 shadow-slate-500/20',
  };

  const stateLabels: Record<AgentState, string> = {
    listening: micActive ? `${agentName} is listening · speak naturally` : `Tap mic or type to talk to ${agentName}`,
    thinking: `${agentName} is checking rules & tools...`,
    speaking: `${agentName} is speaking · talk anytime to interrupt`,
    waiting_approval: 'Waiting for manager approval',
    idle: `${agentName} is ready`,
  };

  // Paytm-style full completion screen once the job is confirmed & closed
  if (draft && (draft.status === 'closed' || draft.status === 'closed_pending_approval')) {
    const isPendingApproval = draft.status === 'closed_pending_approval';
    return (
      <div
        data-testid="job-done-screen"
        className="flex flex-col justify-between min-h-[calc(100dvh-8.5rem)] p-5 gap-5"
      >
        <div className="flex-1 flex flex-col items-center justify-center text-center space-y-5">
          {/* Animated Success Emblem */}
          <div className="relative flex items-center justify-center animate-pop-in">
            <span
              className={`absolute h-28 w-28 rounded-full opacity-20 animate-ping ${
                isPendingApproval ? 'bg-amber-500' : 'bg-emerald-500'
              }`}
            />
            <div
              className={`relative h-24 w-24 rounded-full flex items-center justify-center text-white shadow-xl ${
                isPendingApproval
                  ? 'bg-gradient-to-tr from-amber-500 to-orange-500 shadow-amber-500/30'
                  : 'bg-gradient-to-tr from-emerald-500 to-teal-500 shadow-emerald-500/30'
              }`}
            >
              {isPendingApproval ? <Clock className="w-12 h-12" /> : <CheckCircle2 className="w-12 h-12" />}
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="text-xs font-mono font-semibold uppercase tracking-wider text-slate-400">
              {draft.job_number}
            </div>
            <h1 className="text-2xl font-bold text-slate-900 dark:text-white">
              {isPendingApproval ? 'Job Closed · Approval Sent' : 'Job Done & Saved!'}
            </h1>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {isPendingApproval
                ? 'Stock reserved and sent to manager for approval.'
                : 'Job card closed, stock updated, and billing recorded.'}
            </p>
          </div>

          {/* Highlighted Amount / Billing Summary */}
          <div
            className={`w-full rounded-2xl p-4 border text-center ${
              isPendingApproval
                ? 'bg-amber-50 dark:bg-amber-950/40 border-amber-200 dark:border-amber-800'
                : 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800'
            }`}
          >
            <div className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              {draft.billing_type === 'warranty_claim'
                ? 'OEM Warranty Claim'
                : draft.billing_type === 'amc'
                  ? 'AMC Covered Visit'
                  : 'Customer Payable'}
            </div>
            <div className="text-3xl font-extrabold text-slate-900 dark:text-white mt-0.5">
              {draft.billing_type === 'warranty_claim'
                ? `Rs 0 (Claim Rs ${draft.oem_claim_amount.toFixed(0)})`
                : `Rs ${draft.total_amount.toFixed(0)}`}
            </div>
            {draft.discount_pct > 0 && (
              <div className="text-xs text-slate-500 mt-1">
                Includes {draft.discount_pct.toFixed(0)}% discount
              </div>
            )}
          </div>

          {/* Receipt Card */}
          <div className="w-full rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 text-left space-y-2.5 text-xs shadow-sm">
            <div className="flex justify-between">
              <span className="text-slate-500">Customer</span>
              <span className="font-semibold text-slate-900 dark:text-white">{draft.customer_name}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Appliance</span>
              <span className="font-medium text-slate-700 dark:text-slate-300">
                {draft.product_model} · {draft.asset_serial}
              </span>
            </div>
            {draft.parts.length > 0 && (
              <div className="flex justify-between gap-4">
                <span className="text-slate-500 shrink-0">Parts Deducted</span>
                <span className="font-medium text-right text-slate-700 dark:text-slate-300">
                  {draft.parts.map((p) => `${p.name} ×${p.qty}`).join(', ')}
                </span>
              </div>
            )}
            {draft.errors_caught_count > 0 && (
              <div className="flex items-center justify-between text-emerald-700 dark:text-emerald-300 font-semibold pt-1 border-t border-slate-100 dark:border-slate-800">
                <span className="flex items-center gap-1">
                  <ShieldCheck className="w-4 h-4" /> Errors Caught on Site
                </span>
                <span>{draft.errors_caught_count}</span>
              </div>
            )}
          </div>
        </div>

        {/* Thumb-Zone Actions */}
        <div className="space-y-2.5">
          <button
            type="button"
            onClick={() => navigate('/app', { replace: true })}
            className="w-full min-h-[54px] rounded-2xl bg-blue-600 hover:bg-blue-700 active:scale-[0.99] text-white font-bold text-base shadow-lg shadow-blue-600/25 flex items-center justify-center gap-2 transition"
          >
            Go to Dashboard <ArrowRight className="w-5 h-5" />
          </button>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => navigate(`/app/jobs/${draft.job_id}`)}
              className="min-h-[46px] rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-semibold flex items-center justify-center gap-1.5"
            >
              <FileText className="w-4 h-4" /> View Receipt
            </button>
            <button
              type="button"
              onClick={handleUndo}
              className="min-h-[46px] rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-semibold flex items-center justify-center gap-1.5"
            >
              <RotateCcw className="w-4 h-4" /> Undo Commit
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col min-h-[calc(100dvh-8.5rem)] p-4 gap-3">
      {/* Top context & latency bar */}
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="px-2.5 py-1 rounded-full bg-blue-100 dark:bg-blue-950 text-blue-800 dark:text-blue-200 text-xs font-semibold">
            {draft?.customer_name || 'New Voice Session'}
          </span>
          <span className="px-2.5 py-1 rounded-full bg-slate-200 dark:bg-slate-800 text-xs font-medium">
            {languagePref}
          </span>
        </div>
        {latencyMs !== null && (
          <span
            data-testid="latency-badge"
            className="px-2.5 py-1 rounded-full bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300 text-xs font-mono font-semibold"
          >
            {(latencyMs / 1000).toFixed(2)} s
          </span>
        )}
      </div>

      {/* Network / System Banners */}
      {wsStatus === 'reconnecting' && (
        <div className="rounded-xl bg-amber-100 dark:bg-amber-950 border border-amber-300 dark:border-amber-800 px-3 py-2 text-xs text-amber-900 dark:text-amber-200 flex items-center gap-2">
          <WifiOff className="w-4 h-4 shrink-0" /> Weak connection — reconnecting and restoring draft...
        </div>
      )}
      {pausedBySystem && (
        <button
          type="button"
          onClick={() => void enableMicNow()}
          className="rounded-xl bg-blue-100 dark:bg-blue-950 border border-blue-300 dark:border-blue-800 px-3 py-2.5 text-xs font-semibold text-blue-900 dark:text-blue-200 text-left"
        >
          Audio session paused by OS/tab switch. Tap here to resume microphone.
        </button>
      )}
      {bannerMsg && (
        <div className="rounded-xl bg-slate-100 dark:bg-slate-800 px-3 py-2 text-xs text-slate-700 dark:text-slate-200 flex items-center justify-between gap-2">
          <span>{bannerMsg}</span>
          <button type="button" onClick={() => setBannerMsg('')} aria-label="Dismiss message">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}
      {micPermissionMsg && (
        <div className="rounded-xl bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800 px-3 py-2 text-xs text-amber-800 dark:text-amber-200">
          {micPermissionMsg}
        </div>
      )}

      {/* Pre-permission explanation modal */}
      {showMicExplain && (
        <div className="rounded-2xl bg-white dark:bg-slate-900 border-2 border-blue-500 p-4 shadow-lg space-y-3">
          <div className="font-bold text-sm">Microphone Access for Hands-Free Job Logging</div>
          <p className="text-xs text-slate-600 dark:text-slate-300">
            {agentName} (JobSaathi) uses your microphone with noise suppression so you can speak naturally in Hinglish or regional languages. Audio is streamed live and not saved by default.
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => void enableMicNow()}
              className="flex-1 min-h-[44px] rounded-xl bg-blue-600 text-white text-xs font-semibold"
            >
              Allow Microphone
            </button>
            <button
              type="button"
              onClick={() => {
                setShowMicExplain(false);
                setTypedOpen(true);
              }}
              className="min-h-[44px] px-4 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-semibold"
            >
              Use Typed Mode
            </button>
          </div>
        </div>
      )}

      {/* Voice State Orb */}
      <div className="flex flex-col items-center py-2">
        <div className="mb-1.5 inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800/80 text-[11px] font-semibold text-slate-700 dark:text-slate-200">
          <span className={`h-2 w-2 rounded-full ${wsStatus === 'connected' ? 'bg-emerald-500' : 'bg-amber-500'}`} />
          {agentName} · Service Assistant
        </div>
        <div className="relative flex items-center justify-center">
          {(micActive || effectiveState === 'speaking' || effectiveState === 'thinking') && (
            <span
              style={
                micActive && effectiveState === 'listening'
                  ? { transform: `scale(${1 + (micLevel / 100) * 0.35})` }
                  : undefined
              }
              className={`absolute h-24 w-24 rounded-full bg-gradient-to-tr ${orbColors[effectiveState]} opacity-30 transition-transform duration-75 ${
                effectiveState === 'speaking' || effectiveState === 'thinking' ? 'animate-ping' : ''
              }`}
            />
          )}
          <button
            type="button"
            onClick={toggleMic}
            onMouseDown={() => pushToTalk && !micActive && void enableMicNow()}
            onMouseUp={() => pushToTalk && micActive && toggleMic()}
            aria-label={micActive ? 'Mute microphone' : 'Start microphone'}
            className={`relative h-20 w-20 rounded-full bg-gradient-to-tr ${orbColors[effectiveState]} shadow-xl flex items-center justify-center text-white transition-transform active:scale-95`}
          >
            {micActive ? <Mic className="w-8 h-8" /> : <MicOff className="w-8 h-8 opacity-90" />}
          </button>
        </div>
        <div className="mt-2 text-xs font-semibold text-slate-600 dark:text-slate-300 text-center">
          {stateLabels[effectiveState]}
        </div>
      </div>

      {/* Live Captions */}
      <div
        aria-live="polite"
        className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-3 space-y-2 max-h-48 overflow-y-auto"
      >
        {captions.length === 0 ? (
          <p className="text-xs text-slate-400 text-center py-3">
            Tap mic &amp; talk to {agentName} — e.g. &ldquo;Gupta ji ke yahan compressor badla, warranty mein hai.&rdquo;
          </p>
        ) : (
          captions.map((c) => (
            <div
              key={c.id}
              className={`flex ${c.speaker === 'engineer' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${
                  c.speaker === 'engineer'
                    ? 'bg-blue-600 text-white rounded-br-sm'
                    : 'bg-slate-100 dark:bg-slate-800 text-slate-900 dark:text-slate-100 rounded-bl-sm'
                } ${!c.final ? 'opacity-65 italic' : ''}`}
              >
                {c.speaker === 'agent' && (
                  <div className="text-[10px] font-bold uppercase tracking-wider text-blue-600 dark:text-blue-400 mb-0.5">
                    {agentName}
                  </div>
                )}
                {c.text}
              </div>
            </div>
          ))
        )}
      </div>

      {/* Document Capture / Upload Prompt */}
      {(uploadPrompt || uploadFeedback) && draft && (
        <div className="rounded-2xl bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-800 p-3 space-y-2">
          {uploadPrompt && (
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs text-blue-900 dark:text-blue-200">
                <span className="font-bold capitalize">{uploadPrompt.docType.replace(/_/g, ' ')}:</span>{' '}
                {uploadPrompt.reason}
              </div>
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={uploading}
                className="min-h-[40px] px-3 rounded-xl bg-blue-600 text-white text-xs font-semibold flex items-center gap-1.5 shrink-0"
              >
                <Camera className="w-4 h-4" /> {uploading ? 'Reading...' : 'Take Photo'}
              </button>
            </div>
          )}
          {uploadFeedback && (
            <div className="text-xs font-medium text-slate-800 dark:text-slate-200">{uploadFeedback}</div>
          )}
        </div>
      )}

      {/* Hidden camera file input */}
      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        onChange={handleFileSelected}
        className="hidden"
        data-testid="camera-file-input"
      />

      {/* Live Job Draft Card */}
      {draft && (
        <DraftCard
          draft={draft}
          onRequestUpload={(docType) => {
            setUploadPrompt({ docType, reason: 'Required for claim/job closure.' });
            fileInputRef.current?.click();
          }}
        />
      )}

      {/* Confirm / Cancel when proposed, Undo when committed */}
      {draft && draft.status === 'proposed' && (
        <div className="grid grid-cols-2 gap-2.5">
          <button
            type="button"
            onClick={handleConfirm}
            className="min-h-[52px] rounded-2xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-sm flex items-center justify-center gap-1.5 shadow-md"
          >
            <Check className="w-5 h-5" /> Confirm &amp; Close
          </button>
          <button
            type="button"
            onClick={handleCancelProposal}
            className="min-h-[52px] rounded-2xl bg-slate-200 dark:bg-slate-800 text-slate-800 dark:text-slate-100 font-semibold text-sm flex items-center justify-center gap-1.5"
          >
            <X className="w-5 h-5" /> Edit Draft
          </button>
        </div>
      )}

      {draft && (draft.status === 'closed' || draft.status === 'closed_pending_approval') && (
        <button
          type="button"
          onClick={handleUndo}
          className="w-full min-h-[48px] rounded-2xl border border-slate-300 dark:border-slate-700 text-xs font-semibold flex items-center justify-center gap-1.5"
        >
          <RotateCcw className="w-4 h-4" /> Undo Last Commit (Restore Stock)
        </button>
      )}

      {/* Collapsible Agent Action Timeline */}
      {actions.length > 0 && (
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 overflow-hidden">
          <button
            type="button"
            onClick={() => setActionsExpanded((v) => !v)}
            className="w-full min-h-[44px] px-4 py-2 flex items-center justify-between text-xs font-semibold text-slate-600 dark:text-slate-300"
          >
            <span>Agent Action Timeline ({actions.length})</span>
            {actionsExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
          {actionsExpanded && (
            <div className="px-4 pb-3 space-y-1.5 border-t border-slate-100 dark:border-slate-800 pt-2">
              {actions.map((a) => (
                <div key={a.id} className="flex items-start justify-between gap-2 text-xs">
                  <div>
                    <span className="font-mono font-semibold text-blue-700 dark:text-blue-400">{a.name}</span>
                    {a.summary && <div className="text-slate-500 dark:text-slate-400">{a.summary}</div>}
                  </div>
                  <span className="font-mono text-[11px] text-slate-400 shrink-0">
                    {a.status === 'done' ? `✓ ${a.duration_ms}ms` : a.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Typed Fallback Bar */}
      {typedOpen && (
        <form onSubmit={sendTypedTurn} className="flex items-center gap-2">
          <input
            type="text"
            value={typedText}
            onChange={(e) => setTypedText(e.target.value)}
            placeholder="Type in Hinglish, Hindi, Marathi, Tamil or English..."
            aria-label="Typed message"
            className="flex-1 min-h-[48px] rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3.5 text-base"
          />
          <button
            type="submit"
            aria-label="Send message"
            className="min-h-[48px] min-w-[48px] rounded-xl bg-blue-600 text-white flex items-center justify-center"
          >
            <Send className="w-5 h-5" />
          </button>
        </form>
      )}

      {/* Thumb-Zone Utility Row */}
      <div className="mt-auto grid grid-cols-3 gap-2 pt-1">
        <button
          type="button"
          onClick={toggleMic}
          className={`min-h-[48px] rounded-xl font-semibold text-xs flex items-center justify-center gap-1.5 ${
            micActive ? 'bg-red-600 text-white' : 'bg-blue-600 text-white'
          }`}
        >
          {micActive ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
          {micActive ? 'Mute' : 'Talk'}
        </button>
        <button
          type="button"
          onClick={() => draft && fileInputRef.current?.click()}
          disabled={!draft || uploading}
          className="min-h-[48px] rounded-xl bg-slate-200 dark:bg-slate-800 text-slate-800 dark:text-slate-100 font-semibold text-xs flex items-center justify-center gap-1.5 disabled:opacity-50"
        >
          <Camera className="w-4 h-4" /> Photo
        </button>
        <button
          type="button"
          onClick={() => setTypedOpen((v) => !v)}
          className="min-h-[48px] rounded-xl bg-slate-200 dark:bg-slate-800 text-slate-800 dark:text-slate-100 font-semibold text-xs flex items-center justify-center gap-1.5"
        >
          <Keyboard className="w-4 h-4" /> {typedOpen ? 'Hide Keys' : 'Type'}
        </button>
      </div>
    </div>
  );
}

