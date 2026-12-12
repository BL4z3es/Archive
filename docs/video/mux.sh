#!/bin/sh
# concat video chunks, add narration (normalised) and soft English subtitles;
# length = timeline total (-shortest would stop at the last subtitle and cut the end)
set -e
cd "$(dirname "$0")"
T=$(python3 -c "import json; print(json.load(open('timeline.json'))['total'])")
ffmpeg -y -loglevel error -f concat -safe 0 -i out/list.txt -c copy out/video.mp4
ffmpeg -y -loglevel error -i out/video.mp4 -i narration.wav -i archive-demo.srt \
  -map 0:v -map 1:a -map 2:s -c:v copy \
  -af "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000" -c:a aac -b:a 192k \
  -c:s mov_text -metadata:s:s:0 language=eng -metadata:s:a:0 language=eng \
  -metadata title="Archive: task-scoped memory for LLM agents" \
  -movflags +faststart -t "$T" out/archive-demo.mp4
ffprobe -v error -show_entries format=duration,size -of default=nw=1 out/archive-demo.mp4
