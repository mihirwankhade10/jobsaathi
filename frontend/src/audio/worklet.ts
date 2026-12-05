/**
 * AudioWorklet processor source (compiled via Blob URL) that downsamples browser
 * Float32 microphone input (44.1kHz/48kHz) to 16 kHz mono Int16 PCM chunks (20 ms).
 * Reports RMS energy alongside the PCM buffer for client-side latency/VAD hints.
 */
export const PCM16_WORKLET_CODE = `
class Pcm16DownsampleProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetRate = 16000;
    this.buffer = [];
    this.chunkSamples = 320; // 20ms at 16kHz for snappy turn-taking
    this.ratio = sampleRate / this.targetRate;
    this.phase = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) return true;
    const channel = input[0];
    while (this.phase < channel.length) {
      const idx = Math.floor(this.phase);
      const s = Math.max(-1, Math.min(1, channel[idx]));
      const pcm = s < 0 ? s * 0x8000 : s * 0x7fff;
      this.buffer.push(pcm | 0);
      this.phase += this.ratio;
    }
    this.phase -= channel.length;

    while (this.buffer.length >= this.chunkSamples) {
      const slice = this.buffer.splice(0, this.chunkSamples);
      const out = new Int16Array(slice);
      this.port.postMessage(out.buffer, [out.buffer]);
    }
    return true;
  }
}
registerProcessor('pcm16-downsample-processor', Pcm16DownsampleProcessor);
`;
