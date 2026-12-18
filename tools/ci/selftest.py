#!/usr/bin/env python3
"""Render a synthetic clip through the whole PodcastShort path, no source video needed.

Proves the half of the pipeline that does not depend on YouTube: Chrome, the fonts, the
captions, the graphics and SFX layers, the loudness master and the contact sheet. Takes
about two minutes on a runner.

Usage: .venv/bin/python tools/ci/selftest.py
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLIP = "selftest-1"
D = ROOT / "public/podcast-shorts" / CLIP
OUT = ROOT / "out/podcast-shorts/selftest"
CLIPS = ROOT / "src/compositions/PodcastShort/clips.ts"
FPS, W, H, DUR = 30, 1920, 1080, 8.0


def run(cmd):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT)


def make_source():
    """A 1920x1080 test pattern with a moving 'speaker' box, so the 9:16 crop has something to follow."""
    D.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", f"testsrc2=size={W}x{H}:rate={FPS}:duration={DUR}",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={DUR}",
         "-vf", "drawbox=x='(w/2-160)+300*sin(t*2)':y='h*0.32':w=320:h=320:color=white@0.9:t=fill",
         "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-ar", "48000", "-b:a", "192k", "-shortest", D / "source.mp4"])


def make_data():
    words, t, i = [], 0.3, 0
    for w in "this is a test of the shorts pipeline so the renderer gets checked end to end".split():
        words.append({"w": w, "s": round(t, 2), "e": round(t + 0.28, 2)})
        t += 0.3
        i += 1
    crop = [{"t": round(x, 3), "shot": 0, "cx": W / 2 + 150, "cy": H * 0.4, "fh": 320}
            for x in [0.0, 2.0, 4.0, 6.0, DUR]]
    clip = {"id": CLIP, "fps": FPS, "width": W, "height": H, "duration": DUR,
            "moment": {"hook_title": "End to end test", "emotion": "surprising", "why": "checks the renderer"},
            "jumpCuts": [2.0, 4.0, 6.0], "splices": [], "teaserEnd": None,
            "words": words, "crop": crop,
            "shots": [{"shot": 0, "mode": "single", "start": 0.0, "end": DUR}],
            "captionStyle": "bold"}
    (D / "clip.json").write_text(json.dumps(clip, ensure_ascii=False))

    plan = {"hook": "END TO END TEST",
            "emphasis": [0, 4, 9, 13],
            "zooms": [{"t": 1.0, "dur": 0.8, "to": 1.3, "kind": "punch"},
                      {"t": 4.0, "dur": 2.0, "to": 1.2, "kind": "push"}],
            "graphics": [{"type": "kinetic", "t": 3.0, "dur": 1.4, "text": "IT RENDERS"},
                         {"type": "emoji", "t": 5.2, "dur": 1.5, "emoji": "🔥"},
                         {"type": "callout", "t": 6.8, "dur": 1.2, "text": "ALL CHECKS", "icon": "✅"}],
            "fx": [{"t": 2.2, "kind": "burst"}, {"t": 4.6, "kind": "underline"}]}
    (D / "plan.json").write_text(json.dumps(plan, ensure_ascii=False))
    CLIPS.write_text(
        "// One entry per prepared clip (public/podcast-shorts/<id>/).\n"
        f'export const PODCAST_SHORTS: string[] = ["{CLIP}"];\n')


def render():
    OUT.mkdir(parents=True, exist_ok=True)
    run([".venv/bin/python", "tools/podcast/sfx.py", CLIP])
    raw = OUT / f"{CLIP}.raw.mp4"
    run(["npx", "remotion", "render", CLIP, raw, "--log=warn", "--timeout=180000", "--concurrency=2"])
    run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-c:v", "copy",
         "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
         OUT / f"{CLIP}.mp4"])
    raw.unlink(missing_ok=True)
    # A frame from the middle: captions, hook card gone, graphics layer on.
    run(["npx", "remotion", "still", CLIP, OUT / f"{CLIP}.png", "--frame=100", "--scale=0.4"])
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "stream=width,height,codec_name:format=duration", "-of", "json",
                            str(OUT / f"{CLIP}.mp4")], capture_output=True, text=True, cwd=ROOT)
    print(probe.stdout, flush=True)


def main():
    make_source()
    make_data()
    render()
    print("selftest: ok", flush=True)


if __name__ == "__main__":
    main()
