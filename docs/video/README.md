# Demo video: build sources

A narrated explainer of Archive (about 6 minutes, 1920x1080, 30 fps) for a mentorship request. The MP4 is not committed (binary); these files rebuild it.

## Content rules

| Rule | How |
|---|---|
| No fabricated numbers (R9) | Every number on screen and in the narration comes from `docs/RESULTS.md`, `README.md`, `archive/context/budget.py` or a run of `python -m archive demo --embedder gemma` |
| Honest scope | Retrieval gains are shown with paired 95% CIs, including the non-significant and parity rows; the Hindsight comparison is labelled "different models, not a ranking" |
| Narration | Local TTS (Kokoro ONNX, voice `af_heart`), no external service; checked by a local speech recogniser (`asr.py`) |

## Files

| File | Role |
|---|---|
| `script.py` | Narration, one segment per visual cue; spoken forms for names (`SAY`) |
| `tts.py` | One WAV per segment, then `timeline.json` (cue times) and `narration.wav` |
| `index.html` | All 15 scenes; `seek(t)` draws the frame at time `t` from `timeline.json` |
| `build.py` | Injects `timeline.json` into `render.html` |
| `stills.js` | Screenshots at given times (QA) |
| `render.js` | Renders every frame in parallel workers to H.264 chunks |
| `subs.py` | `archive-demo.srt` (soft subtitles) and `transcript.md` |
| `mux.sh` | Joins chunks, adds loudness-normalised narration and subtitles: `out/archive-demo.mp4` |
| `asr.py` | Transcribes each narration segment (faster-whisper) and flags mismatches |

## Rebuild

Needs Python 3.11+, Node with Playwright and Chromium, ffmpeg, and the Inter font installed.

```bash
cd docs/video
python3 -m venv tts-venv && tts-venv/bin/pip install kokoro-onnx soundfile faster-whisper
mkdir -p tts-model fonts
curl -L -o tts-model/kokoro-v1.0.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -L -o tts-model/voices-v1.0.bin https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
# Source Serif 4 (OFL) from Google Fonts, saved as fonts/ss-400.ttf, fonts/ss-600.ttf, fonts/ss-italic.ttf
python3 script.py && tts-venv/bin/python tts.py af_heart 1.07
python3 build.py && python3 subs.py
node stills.js scenes          # optional QA: one still per scene in shots/
node render.js 4 30 && ./mux.sh
```
