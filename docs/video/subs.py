"""timeline.json -> archive-demo.srt (soft subtitles) and transcript.md (narration script)."""

import json
import re
from pathlib import Path

HERE = Path(__file__).parent
MAXC = 84  # two lines of about 42 characters
TITLES = {
    "title": "Title",
    "problem": "The problem",
    "tiers": "Three tiers",
    "budget": "Budget from the window",
    "algorithm": "How Limbo is filled",
    "demo": "A real run",
    "method": "A fair test",
    "retrieval": "Result 1: retrieval",
    "ablation": "Result 2: ablations",
    "amb": "Result 3: end to end (AMB)",
    "context": "Context size",
    "limits": "Where it falls short",
    "novelty": "What is new",
    "next": "Next steps",
    "close": "Close",
}


def chunks(text: str) -> list[str]:
    out = []
    for sent in re.split(r"(?<=[.?!])\s+", text.strip()):
        while len(sent) > MAXC:
            cut = max(sent.rfind(sep, 0, MAXC) for sep in (", ", ": ", "; "))
            if cut < 25:
                cut = sent.rfind(" ", 0, MAXC)
            out.append(sent[: cut + 1].strip())
            sent = sent[cut + 1 :].strip()
        out.append(sent)
    return [c for c in out if c]


def wrap(c: str) -> str:
    if len(c) <= 42:
        return c
    mid = len(c) // 2
    left, right = c.rfind(" ", 0, mid + 1), c.find(" ", mid)
    cut = left if right < 0 or (left >= 0 and mid - left <= right - mid) else right
    return c[:cut] + "\n" + c[cut + 1 :]


def ts(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def main() -> None:
    timeline = json.loads((HERE / "timeline.json").read_text())
    srt, n = [], 0
    for scene in timeline["scenes"]:
        for cue in scene["cues"]:
            parts = chunks(cue["cap"])
            total = sum(len(p) for p in parts)
            t = cue["t"]
            for p in parts:
                d = (cue["end"] - cue["t"]) * len(p) / total
                n += 1
                srt.append(f"{n}\n{ts(t)} --> {ts(t + d - 0.04)}\n{wrap(p)}\n")
                t += d
    (HERE / "archive-demo.srt").write_text("\n".join(srt))

    md = [
        "# Archive demo video: narration script",
        "",
        "Spoken by a local text-to-speech voice (Kokoro, af_heart). "
        "Every number comes from docs/RESULTS.md, README.md or a demo run.",
        "",
        "| Time | Scene | Narration |",
        "|---|---|---|",
    ]
    for scene in timeline["scenes"]:
        m, s = divmod(int(scene["start"]), 60)
        said = " ".join(c["cap"] for c in scene["cues"])
        md.append(f"| {m}:{s:02d} | {TITLES[scene['id']]} | {said} |")
    (HERE / "transcript.md").write_text("\n".join(md) + "\n")
    print(n, "subtitle lines")


if __name__ == "__main__":
    main()
