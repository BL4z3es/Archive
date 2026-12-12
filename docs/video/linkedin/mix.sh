#!/bin/sh
# usage: ./mix.sh <music file> [downbeat_seconds]
# Puts a music track under out/video.mp4 -> out/archive-linkedin-music.mp4.
# downbeat_seconds: where the track's first strong beat is in the music file; it is placed at 0:00,
# so with a 120 BPM track every scene cut (0, 6, 12, 22, 36, 48, 54 s) lands on a bar line.
# Mix: loudness -16 LUFS integrated, true peak -1.5 dBTP, 0.2 s fade in, 4 s fade out (56 to 60 s).
set -e
cd "$(dirname "$0")"
M="$1"; OFF="${2:-0}"
[ -f "$M" ] || { echo "usage: ./mix.sh <music file> [downbeat_seconds]"; exit 1; }
ffmpeg -y -loglevel error -i out/video.mp4 -ss "$OFF" -i "$M" -map 0:v -map 1:a -c:v copy \
  -af "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,apad,afade=t=in:d=0.2,afade=t=out:st=56:d=4" \
  -c:a aac -b:a 192k -ac 2 -t 60 -movflags +faststart out/archive-linkedin-music.mp4
ffmpeg -hide_banner -i out/archive-linkedin-music.mp4 -vn -af ebur128 -f null - 2>&1 | grep -A1 "Integrated loudness" | tail -1
