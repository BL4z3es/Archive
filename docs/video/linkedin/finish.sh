#!/bin/sh
# out/video.mp4 -> out/archive-linkedin.mp4 (silent AAC track, plays everywhere) + out/thumbnail.jpg
set -e
cd "$(dirname "$0")"
ffmpeg -y -loglevel error -i out/video.mp4 -f lavfi -i anullsrc=r=48000:cl=stereo \
  -map 0:v -map 1:a -c:v copy -c:a aac -b:a 128k -t 60 \
  -metadata title="Archive: task-scoped memory for LLM agents" -movflags +faststart out/archive-linkedin.mp4
node stills.js 5.7 >/dev/null
ffmpeg -y -loglevel error -i shots/t005.7.png -q:v 2 out/thumbnail.jpg
ls -la out/archive-linkedin.mp4 out/thumbnail.jpg
