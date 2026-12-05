"""Generate 16 kHz mono PCM16 WAV test samples (clean and noisy) for Live API smoke testing."""

import math
import random
import struct
import wave
from pathlib import Path

AUDIO_DIR = Path(__file__).resolve().parent / "audio"


def write_pcm_wav(path: Path, samples: list[int], sample_rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def generate_samples() -> list[Path]:
    sr = 16000
    duration_s = 1.5
    n = int(sr * duration_s)

    # 1. Clean speech-like modulated tone (16 kHz PCM16 mono)
    clean = [
        int(8000 * math.sin(2 * math.pi * (220 + 60 * math.sin(2 * math.pi * 3 * i / sr)) * i / sr))
        for i in range(n)
    ]
    # 2. Same signal with simulated outdoor/workshop background noise
    rng = random.Random(42)
    noisy = [
        max(-32767, min(32767, s + rng.randint(-2200, 2200)))
        for s in clean
    ]
    # 3. Short barge-in interruption burst
    barge_in = [
        int(10000 * math.sin(2 * math.pi * 310 * i / sr))
        for i in range(int(sr * 0.5))
    ]

    files = [
        (AUDIO_DIR / "sample_hinglish_clean_16k.wav", clean),
        (AUDIO_DIR / "sample_hinglish_noisy_16k.wav", noisy),
        (AUDIO_DIR / "sample_barge_in_16k.wav", barge_in),
    ]
    for p, data in files:
        write_pcm_wav(p, data, sr)
    return [p for p, _ in files]


if __name__ == "__main__":
    created = generate_samples()
    print(f"Generated {len(created)} WAV samples in {AUDIO_DIR}")

