# LinkedIn cut: 60 s, 1080x1350 (4:5)

A separate, sound-off cut of the demo video for the LinkedIn feed. Every number comes from `docs/RESULTS.md` §10 or the repository demo (`python -m archive demo --embedder gemma`).

## Why it looks like this

| Choice | Reason |
|---|---|
| 4:5, 1080x1350 | Fills most of a phone screen in the main feed, where your network sees posts; LinkedIn lists 4:5 (max 1080x1350) as a supported vertical ratio. 9:16 suits the separate vertical video feed |
| 60 s | Organic LinkedIn video does best at 30 to 90 s; videos under 60 s get the highest completion |
| Claim on screen in frame 0 | The first 1 to 3 s decide if people stop scrolling; no logo or title card first |
| All meaning on screen, no voice | About 80 to 85% of LinkedIn plays are muted; on-screen text is the script |
| Problem, mechanism, real run, proof, limit, close | Show the pain first, then the product doing a real job, then evidence |
| One weakness on screen | Researchers trust a result more when its limits are stated |
| Custom thumbnail (`out/thumbnail.jpg`) | LinkedIn otherwise picks a frame itself |

## Timeline (cuts on a 2 s grid = one 4/4 bar at 120 BPM)

| Time | Scene |
|---|---|
| 0 to 6 s | Hook: AI agents remember more than they can read |
| 6 to 12 s | Two common fixes miss what the task needs |
| 12 to 22 s | Three tiers: short-term memory, Limbo, long-term memory |
| 22 to 36 s | Real demo run: task change, Limbo clears and refills |
| 36 to 48 s | End-to-end results, and the same-window comparison with BM25 |
| 48 to 54 s | Weakness: questions about time |
| 54 to 60 s | Close |

## Sound (optional)

The video needs no sound. If you add music:

- Instrumental only, no vocals, 120 BPM, 4/4, calm and steady (minimal electronic or soft piano with a light pulse), at least 60 s long
- Source with a clear license: Pixabay Music (free, commercial use, no credit needed). Not the YouTube Audio Library: its use outside YouTube is not clearly allowed
- Place the first strong beat at 0:00. Loudness -16 LUFS integrated, true peak -1.5 dBTP, 0.2 s fade in, 4 s fade out from 56 s
- No sound effects and no synthetic voice
- `./mix.sh <music file> [seconds to the first beat]` does all of this and writes `out/archive-linkedin-music.mp4`

## Rebuild

Needs Node with Playwright and Chromium, ffmpeg, the Inter font, and Source Serif 4 in `../fonts/` (see `../README.md`).

```bash
node stills.js 0 9 18 27 42 51 57   # optional QA stills in shots/
node render.js 4 30                 # out/chunk_*.mp4
ffmpeg -f concat -safe 0 -i out/list.txt -c copy out/video.mp4
./finish.sh                         # out/archive-linkedin.mp4 (silent track) and out/thumbnail.jpg
```
