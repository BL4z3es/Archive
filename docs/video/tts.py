"""Narration: one WAV per segment (Kokoro ONNX, local), then timeline.json and narration.wav.

usage: tts.py <voice> <speed>      (model files in $KOKORO_DIR, default ./tts-model)
"""

import json
import os
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

HERE = Path(__file__).parent
TTS = Path(os.environ.get("KOKORO_DIR", HERE / "tts-model"))
VOICE = sys.argv[1] if len(sys.argv) > 1 else "af_heart"
SPEED = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
SR = 24000
GAP = 0.45  # silence between segments of one scene
LEAD = {"title": 1.6}  # silence at the start of a scene
TAIL = {"close": 3.5, "title": 1.2}  # silence at the end of a scene
DEFAULT_LEAD, DEFAULT_TAIL = 0.7, 1.0


def main() -> None:
    script = json.loads((HERE / "script.json").read_text())
    k = Kokoro(str(TTS / "kokoro-v1.0.onnx"), str(TTS / "voices-v1.0.bin"))
    seg_dir = HERE / "segments"
    seg_dir.mkdir(exist_ok=True)
    timeline, chunks, t = {"scenes": []}, [], 0.0
    for sc in script:
        start = t
        t += LEAD.get(sc["id"], DEFAULT_LEAD)
        cues = []
        for i, seg in enumerate(sc["segments"]):
            path = seg_dir / f"{sc['id']}_{i}.wav"
            audio, sr = k.create(seg["say"], voice=VOICE, speed=SPEED, lang="en-us")
            assert sr == SR
            nz = np.where(np.abs(audio) > 0.01)[0]  # trim near-silence at both ends
            audio = audio[max(0, nz[0] - 400) : nz[-1] + 1200]
            sf.write(path, audio, SR)
            dur = len(audio) / SR
            cue = {"t": round(t, 3), "end": round(t + dur, 3), "cap": seg["cap"], "wav": str(path)}
            cues.append(cue)
            chunks.append((t, audio))
            t += dur + (GAP if i < len(sc["segments"]) - 1 else 0)
        t += TAIL.get(sc["id"], DEFAULT_TAIL)
        scene = {"id": sc["id"], "start": round(start, 3), "end": round(t, 3), "cues": cues}
        timeline["scenes"].append(scene)
        print(f"{sc['id']:10s} {start:7.2f} -> {t:7.2f}  ({t - start:5.1f}s)")
    timeline["total"] = round(t, 3)
    out = np.zeros(int(t * SR) + SR, dtype=np.float32)
    for t0, a in chunks:
        i = int(t0 * SR)
        out[i : i + len(a)] += a
    sf.write(HERE / "narration.wav", out, SR)
    (HERE / "timeline.json").write_text(json.dumps(timeline, indent=1, ensure_ascii=False))
    print(f"total {t:.1f}s")


if __name__ == "__main__":
    main()
