"""Narration script for the Archive demo video.

Each scene is a list of segments. A segment is one narration chunk and one
visual cue: the HTML shows elements with data-cue="<n>" when segment n starts.
`cap` is the caption (subtitles, transcript); `say` overrides the TTS text.
Every number here is copied from docs/RESULTS.md, README.md or a demo run.
"""

import json
import re
from pathlib import Path

SCENES = [
    (
        "title",
        [
            "Archive is a memory system for language model agents.",
            "This video shows how it works, what it achieves so far, and where it is still weak.",
        ],
    ),
    (
        "problem",
        [
            "An agent's memory grows with every chat, fact and task.",
            "But the model reads a fixed number of tokens: its context window.",
            "Keep only the recent chat, and older knowledge falls out, "
            "while the last task stays in.",
            "Search for each question, and you get similar text, but not what the task depends on.",
        ],
    ),
    (
        "tiers",
        [
            "Archive splits memory into three tiers.",
            "Short-term memory holds the current task and its plan. "
            "It is always in context, in full.",
            "Long-term memory holds everything: a graph with one embedding per node, every chat, "
            "every version, and a log of every read. Nothing is deleted.",
            "Between them is Limbo: the long-term knowledge that this task needs. "
            "It fills when a task starts, and clears when the task changes.",
            "The rest stays reachable through search tools.",
        ],
    ),
    (
        "budget",
        [
            "Limbo's size comes from the model's context window.",
            "After space for the answer, the prompt, the tools, the task and the dialogue, "
            "the rest goes to Limbo.",
            "A small model gets only the strongest knowledge. "
            "A large one gets a wider neighbourhood.",
        ],
    ),
    (
        "algorithm",
        [
            "To fill Limbo, the task and its steps become queries.",
            "The nearest nodes by embedding, plus keyword matches, become seeds.",
            "Activation spreads from the seeds along graph edges, for up to two hops, "
            "and gets weaker at each hop.",
            "Nodes with many links pass on less, so a hub cannot flood Limbo.",
            "Each candidate gets one score, from similarity, activation, keywords "
            "and direct references.",
            "The best are packed into the budget. Space that is left is filled "
            "from a hybrid search ranking.",
            "No language model is called, and the same input always gives the same Limbo.",
        ],
    ),
    (
        "demo",
        [
            "Here is the demo from the repository. The task is in Turkish: "
            "the rover's lidar drifts at every start.",
            "Limbo ranks the project, the calibration skill, the person, the script "
            "and its ROS version first. The poster material scores low.",
            "When the agent focuses on the step 'check the ROS version', ROS 2 Humble moves up.",
            "Then the task changes to the science fair poster. Limbo clears and fills again: "
            "now the poster, its layout and the design tool lead.",
        ],
    ),
    (
        "method",
        [
            "For a fair test, every method gets the same budget, the same memories "
            "and the same embedding model.",
            "The baselines are recent chat, BM25, vector search, hybrid search, graph search, "
            "and personalised PageRank, as in HippoRAG.",
            "Settings are tuned on development data. Results are on held-out data, "
            "with bootstrap confidence intervals.",
            "The evidence comes from two public benchmarks, LoCoMo and LongMemEval. "
            "Our own bilingual benchmark, TaskWorld, only probes the mechanism.",
            "We measure two levels: does the evidence reach the context, "
            "and is the final answer correct?",
        ],
    ),
    (
        "retrieval",
        [
            "First, retrieval on held-out data, with Limbo's first version "
            "and a small static embedder.",
            "At 4k and 8k windows, Limbo brings in three to four points more evidence "
            "than the best baseline, hybrid search. Only LongMemEval at 4k is not significant.",
            "At 32k there is no gain: Limbo matches standard retrieval. So the claim is narrow. "
            "Limbo helps when the window is small compared with what is stored.",
        ],
    ),
    (
        "ablation",
        [
            "Switching off one part at a time shows what matters.",
            "Clearing on task change is the largest effect. Without it, "
            "LoCoMo recall at 4k falls from 0.61 to 0.12.",
            "Without graph spreading, recall falls nine points at 4k, and twenty-two at 8k.",
            "Embedding expansion adds nothing measurable, so it will be removed.",
        ],
    ),
    (
        "amb",
        [
            "Retrieval is only a proxy. So the current version, Archive v6, runs end to end "
            "on the Agent Memory Benchmark. One model answers from Archive's context, "
            "and another model judges the answer.",
            "On held-out questions, at a 16k window, v6 is correct on 91.3 percent of LoCoMo "
            "and 95.0 percent of LongMemEval.",
            "With the same models at 8k, the BM25 baseline scores 65.7 percent on LoCoMo, "
            "and the earlier Archive v3 scores 84.3.",
        ],
    ),
    (
        "context",
        [
            "For reference, Hindsight's published results on the same questions are "
            "91.8 and 94.2 percent, with about four times more context.",
            "Its models are different, so this is not a ranking. But a small, task-scoped context "
            "reaches a similar level, at a lower cost per call.",
        ],
    ),
    (
        "limits",
        [
            "The weak points are clear.",
            "Temporal questions: 85 percent on LoCoMo, against 92 for Hindsight. "
            "Commonsense inference is the weakest, at 65.",
            "On development data, graph spreading helps LoCoMo, but hurts LongMemEval.",
            "The benchmark graphs come from simple rules, and the same-model baselines "
            "for v6 are still running.",
        ],
    ),
    (
        "novelty",
        [
            "What is new? MemGPT lets the model choose what to load. "
            "HippoRAG and Mem0 build memory with a language model, and retrieve for each query.",
            "Archive builds a working set for each task with no model call, on a CPU, "
            "with SQLite and numpy.",
            "It is deterministic, it is bilingual, and it never forgets: "
            "every version and every read is kept.",
        ],
    ),
    (
        "next",
        [
            "Next: finish the v6 baselines. Then version 7 targets temporal questions with "
            "rule-based date resolution, tuned on development data only.",
            "For the paper, guidance would help most on three things: framing the contribution, "
            "the experiments that reviewers expect, and where to submit.",
        ],
    ),
    (
        "close",
        [
            "Archive: what the task needs, in a small context.",
        ],
    ),
]

# Spoken forms for names the TTS would otherwise spell or misread.
SAY = [
    (r"\bLoCoMo\b", "Locomo"),
    (r"\bLongMemEval\b", "Long Mem Eval"),
    (r"\bTaskWorld\b", "Task World"),
    (r"\bHippoRAG\b", "Hippo Rag"),
    (r"\bMemGPT\b", "Mem G P T"),
    (r"\bMem0\b", "Mem Zero"),
    (r"\bBM25\b", "B M 25"),
    (r"\bSQLite\b", "S Q Lite"),
    (r"\bnumpy\b", "num pie"),
    (r"\bROS 2 Humble\b", "Ross 2 Humble"),
    (r"\bROS\b", "Ross"),
    (r"\bv6\b", "v 6"),
    (r"\bv3\b", "v 3"),
    (r"\b(\d+)k\b", r"\1 K"),
    (r"\bCPU\b", "C P U"),
    (r"0\.61", "zero point six one"),
    (r"0\.12", "zero point one two"),
    (r"\bArchive\b", "Archive"),
]


def say(text: str) -> str:
    for pat, rep in SAY:
        text = re.sub(pat, rep, text)
    return text


def build() -> list[dict]:
    out = []
    for sid, segs in SCENES:
        out.append({"id": sid, "segments": [{"cap": s, "say": say(s)} for s in segs]})
    return out


if __name__ == "__main__":
    data = build()
    out = Path(__file__).parent / "script.json"
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    words = sum(len(s["cap"].split()) for sc in data for s in sc["segments"])
    print(f"{len(data)} scenes, {sum(len(sc['segments']) for sc in data)} segments, {words} words")
