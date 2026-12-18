#!/usr/bin/env python3
"""Turn a YouTube timedtext JSON3 or VTT file into words.json, off the network.

The runner's IP is refused by YouTube, so the captions are fetched from a browser session
this phone can reach and dropped in as a file; this converts it the same way vtt_words.py
converts a downloaded .vtt.

Usage: tools/ci/captions.py <captions.json|captions.vtt> podcasts/<slug>/words.json
"""
import json
import re
import sys
from pathlib import Path

CUE = re.compile(r"(\d+:\d\d:\d\d\.\d+) --> (\d+:\d\d:\d\d\.\d+)[^\n]*\n(.*?)(?:\n\n|\Z)", re.S)
TAG = re.compile(r"<(\d+:\d\d:\d\d\.\d+)><c>(.*?)</c>")


def secs(t):
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def from_json3(data):
    """json3 events: each carries text and a duration. Consecutive rolling cues are de-duplicated."""
    lines, cur = [], None
    for e in data.get("events", []):
        segs = e.get("segs") or []
        if not e.get("dDurationMs") or not segs:
            continue
        text = "".join(s.get("utf8", "") for s in segs).replace("\n", " ").strip()
        if not text:
            continue
        t, d = e["tStartMs"] / 1000, e["dDurationMs"] / 1000
        if cur and t - cur["e"] < 1.0:
            cur["e"] = max(cur["e"], t + d)
            cur["parts"].append(text)
        else:
            if cur:
                lines.append(cur)
            cur = {"s": t, "e": t + d, "parts": [text]}
    if cur:
        lines.append(cur)
    return lines


def from_vtt(text):
    lines = []
    for start, end, body in CUE.findall(text):
        line = next((ln for ln in body.split("\n") if "<c>" in ln), None)
        if not line:
            continue
        first = line.split("<", 1)[0].strip()
        words = [(secs(start), first)] if first else []
        words += [(secs(t), w.strip()) for t, w in TAG.findall(line) if w.strip()]
        lines.append({"s": secs(start), "e": secs(end), "parts": [" ".join(w for _, w in words)]})
    return lines


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    raw = src.read_text(encoding="utf-8")
    text = raw.lstrip()
    if text.startswith("{"):
        lines = from_json3(json.loads(text))
    else:
        lines = from_vtt(text)

    # A rolling caption set repeats text across cues; keep one copy of each new sentence.
    seen, segments = set(), []
    for line in lines:
        words = " ".join(line["parts"]).split()
        key = " ".join(words[:8]).lower()
        if not words or key in seen:
            continue
        seen.add(key)
        n = len(words)
        step = (line["e"] - line["s"]) / max(1, n)
        items = [{"w": w, "s": round(line["s"] + i * step, 2), "e": round(line["s"] + (i + 1) * step, 2)}
                 for i, w in enumerate(words)]
        segments.append({"start": items[0]["s"], "end": items[-1]["e"],
                         "text": " ".join(words), "words": items})

    duration = segments[-1]["end"] if segments else 0
    out.write_text(json.dumps({"duration": duration, "segments": segments,
                               "source": "youtube-captions"}, ensure_ascii=False))
    print(f"{sum(len(s['words']) for s in segments)} words in {len(segments)} segments, "
          f"{duration / 60:.1f} min")


if __name__ == "__main__":
    main()
