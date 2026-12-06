import { PCM16_WORKLET_CODE } from './worklet';

export type MicCaptureError = 'permission_denied' | 'no_device' | 'unsupported' | 'unknown';

export interface MicCaptureController {
  stop: () => Promise<void>;
  setMuted: (muted: boolean) => void;
  isMuted: () => boolean;
}

/**
 * Start microphone capture with echoCancellation, noiseSuppression, and autoGainControl.
 * Must be invoked inside a user gesture for iOS Safari AudioContext compatibility.
 */
export async function startMicCapture(
  onChunk: (pcm16Buffer: ArrayBuffer) => void,
  onInterruptedByOS?: () => void
): Promise<MicCaptureController> {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    throw new Error('unsupported');
  }

  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
      video: false,
    });
  } catch (err: unknown) {
    const name = err instanceof DOMException ? err.name : '';
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
      throw new Error('permission_denied');
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      throw new Error('no_device');
    }
    throw new Error('unknown');
  }

  const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  const ctx = new AudioCtx();
  if (ctx.state === 'suspended') {
    await ctx.resume();
  }

  let muted = false;
  ctx.onstatechange = () => {
    if (ctx.state === 'suspended' && !muted) {
      void ctx.resume();
    } else if (ctx.state === ('interrupted' as AudioContextState)) {
      onInterruptedByOS?.();
    }
  };
  stream.getAudioTracks().forEach((track) => {
    track.addEventListener('ended', () => {
      onInterruptedByOS?.();
    });
  });
  const source = ctx.createMediaStreamSource(stream);
  let workletNode: AudioWorkletNode | null = null;
  let scriptNode: ScriptProcessorNode | null = null;

  if (ctx.audioWorklet) {
    const blob = new Blob([PCM16_WORKLET_CODE], { type: 'application/javascript' });
    const url = URL.createObjectURL(blob);
    try {
      await ctx.audioWorklet.addModule(url);
      workletNode = new AudioWorkletNode(ctx, 'pcm16-downsample-processor');
      workletNode.port.onmessage = (ev) => {
        if (!muted && ev.data instanceof ArrayBuffer) {
          onChunk(ev.data);
        }
      };
      source.connect(workletNode);
      // Keep node alive without audible loopback
      const gain = ctx.createGain();
      gain.gain.value = 0;
      workletNode.connect(gain);
      gain.connect(ctx.destination);
    } finally {
      URL.revokeObjectURL(url);
    }
  } else {
    // Fallback for older iOS Safari where AudioWorklet is unavailable
    scriptNode = ctx.createScriptProcessor(2048, 1, 1);
    const ratio = ctx.sampleRate / 16000;
    scriptNode.onaudioprocess = (ev) => {
      if (muted) return;
      const input = ev.inputBuffer.getChannelData(0);
      const outLen = Math.floor(input.length / ratio);
      const out = new Int16Array(outLen);
      for (let i = 0; i < outLen; i++) {
        const s = Math.max(-1, Math.min(1, input[Math.floor(i * ratio)]));
        out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      onChunk(out.buffer);
    };
    source.connect(scriptNode);
    const gain = ctx.createGain();
    gain.gain.value = 0;
    scriptNode.connect(gain);
    gain.connect(ctx.destination);
  }

  return {
    setMuted: (m: boolean) => {
      muted = m;
    },
    isMuted: () => muted,
    stop: async () => {
      workletNode?.disconnect();
      scriptNode?.disconnect();
      source.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      if (ctx.state !== 'closed') {
        await ctx.close();
      }
    },
  };
}

