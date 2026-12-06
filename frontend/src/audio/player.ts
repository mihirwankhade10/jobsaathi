/**
 * Web Audio API gapless player for 24 kHz mono PCM16 agent audio.
 * Supports instant flush() on barge-in interruption (<50ms).
 */
export class Pcm24kPlayer {
  private ctx: AudioContext | null = null;
  private nextStartTime = 0;
  private activeSources: AudioBufferSourceNode[] = [];
  private onPlaybackChange?: (playing: boolean) => void;
  private lastPlaying = false;

  public setOnPlaybackChange(cb: (playing: boolean) => void): void {
    this.onPlaybackChange = cb;
  }

  public isPlaying(): boolean {
    return this.activeSources.length > 0;
  }

  private emitPlayback(playing: boolean): void {
    if (this.lastPlaying !== playing) {
      this.lastPlaying = playing;
      this.onPlaybackChange?.(playing);
    }
  }

  public initFromGesture(): void {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new AudioCtx({ sampleRate: 24000 });
    }
    if (this.ctx.state === 'suspended') {
      void this.ctx.resume();
    }
  }

  public enqueuePcm16(buffer: ArrayBuffer): void {
    this.initFromGesture();
    if (!this.ctx) return;

    const int16 = new Int16Array(buffer);
    if (int16.length === 0) return;

    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      float32[i] = int16[i] / 0x8000;
    }

    const audioBuffer = this.ctx.createBuffer(1, float32.length, 24000);
    audioBuffer.copyToChannel(float32, 0);

    const src = this.ctx.createBufferSource();
    src.buffer = audioBuffer;
    src.connect(this.ctx.destination);

    const now = this.ctx.currentTime;
    const startAt = Math.max(now + 0.03, this.nextStartTime);
    src.start(startAt);
    this.nextStartTime = startAt + audioBuffer.duration;
    this.activeSources.push(src);
    this.emitPlayback(true);

    src.onended = () => {
      this.activeSources = this.activeSources.filter((s) => s !== src);
      if (this.activeSources.length === 0) {
        this.emitPlayback(false);
      }
    };
  }

  /** Immediately stop all queued and playing audio on interruption. */
  public flush(): void {
    for (const src of this.activeSources) {
      try {
        src.stop();
      } catch {
        // ignore already-stopped nodes
      }
    }
    this.activeSources = [];
    this.emitPlayback(false);
    if (this.ctx) {
      this.nextStartTime = this.ctx.currentTime;
    }
  }

  public async close(): Promise<void> {
    this.flush();
    if (this.ctx && this.ctx.state !== 'closed') {
      await this.ctx.close();
    }
    this.ctx = null;
  }
}

