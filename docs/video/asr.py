"""Transcribe each narration segment with a local recogniser and flag mismatches."""

import difflib
import json
import re
from pathlib import Path

import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel

HERE = Path(__file__).parent
model = WhisperModel("small.en", device="cpu", compute_type="int8")
timeline = json.loads((HERE / "timeline.json").read_text())


def words(s: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).split()


for scene in timeline["scenes"]:
    for cue in scene["cues"]:
        audio, sr = sf.read(cue["wav"], dtype="float32")
        x = np.interp(np.arange(0, len(audio), sr / 16000), np.arange(len(audio)), audio)
        segs, _ = model.transcribe(x.astype(np.float32), beam_size=5)
        heard = " ".join(s.text for s in segs).strip()
        ratio = difflib.SequenceMatcher(None, words(cue["cap"]), words(heard)).ratio()
        flag = "  " if ratio > 0.9 else "!!"
        print(f"{flag} {ratio:.2f} [{scene['id']}] {heard}")
