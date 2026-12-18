#!/usr/bin/env python3
"""Run the snipshorts pipeline as far as the committed inputs allow, in one pass.

Heavy steps run on GitHub Actions. The two steps that need an agent — picking the moments
and writing each edit plan — happen outside the runner, so the pipeline stops and waits:

  words.json     missing -> YouTube auto-captions (Whisper as fallback), plus transcript.txt
  moments.json   missing -> stop; pick from transcript.txt
  clip.json      missing -> cut, jump-cut, track the speaker
  plan.json      missing -> stop; write the edit plan per clip
  render         all there -> sfx, render, master to -14 LUFS, contact sheet

Environment: SLUG (podcast folder name), COUNT (number of Shorts).
.github/workflows/shorts.yml commits what it wrote.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SLUG = os.environ.get("SLUG", "caseoh-christmas-horror")
COUNT = int(os.environ.get("COUNT", "5"))
FOLDER = ROOT / "podcasts" / SLUG
PY = str(ROOT / ".venv/bin/python")
OUT = ROOT / "out/podcast-shorts" / SLUG
CLIPS = ROOT / "src/compositions/PodcastShort/clips.ts"


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def clip_ids():
    return [f"{SLUG}-{i}" for i in range(1, COUNT + 1)]


def write_clips():
    """One Composition per prepared clip (src/Root.tsx maps over this list)."""
    ids = ", ".join(f'"{i}"' for i in clip_ids())
    CLIPS.write_text(
        "// One entry per prepared clip (public/podcast-shorts/<id>/). tools/ci/advance.py writes this list.\n"
        f"export const PODCAST_SHORTS: string[] = [{ids}];\n"
    )


def transcribe():
    source = json.loads((FOLDER / "source.json").read_text())
    url = source["url"]

    # A captions file committed by hand wins: YouTube refuses the runner's IP, so fetch the
    # captions from a browser that YouTube answers and drop them in here.
    given = sorted(list(FOLDER.glob("captions*.vtt")) + list(FOLDER.glob("captions*.json")))
    if given:
        print(f"using committed captions: {given[0].name}", flush=True)
        run([PY, "tools/ci/captions.py", given[0], FOLDER / "words.json"], cwd=ROOT)
    else:
        # Pick a player client YouTube will answer from this machine, and put it in yt-dlp's
        # config so prepare.py's section fetches use it too.
        probe = subprocess.run([PY, "tools/ci/youtube.py", url], cwd=ROOT)
        if probe.returncode != 0:
            print("stage=blocked-youtube: YouTube refuses this machine's IP. Commit "
                  f"{FOLDER.name}/captions.en.vtt (browser download) or run with a cookies file.",
                  flush=True)
            return
        # YouTube's own auto-captions carry per-word timings and cost nothing to fetch.
        subprocess.run([PY, "-m", "yt_dlp", "--skip-download", "--write-auto-subs",
                        "--sub-langs", "en-orig,en", "--sub-format", "vtt",
                        "-o", str(FOLDER / "src"), url], cwd=ROOT)
        vtt = sorted(FOLDER.glob("src*.vtt"))
        if vtt:
            print(f"auto-captions: {vtt[0].name}", flush=True)
            run([PY, "tools/podcast/vtt_words.py", vtt[0], FOLDER / "words.json"], cwd=ROOT)
        else:
            # No captions on the video: a 720p copy and Whisper.
            print("no auto-captions; falling back to Whisper", flush=True)
            run([PY, "-m", "yt_dlp", "-f", "bv*[height<=720]+ba", "--merge-output-format", "mp4",
                 "-o", FOLDER / "source.mp4", url], cwd=ROOT)
            run([PY, "tools/podcast/transcribe.py", FOLDER / "source.mp4", FOLDER / "words.json"], cwd=ROOT)

    # A compact, one-line-per-cue transcript: what the moment picker reads.
    words = json.loads((FOLDER / "words.json").read_text())
    (FOLDER / "transcript.txt").write_text(
        "\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in words["segments"]) + "\n"
    )


def prepare():
    for i, cid in enumerate(clip_ids()):
        d = ROOT / "public/podcast-shorts" / cid
        if (d / "clip.json").exists():
            print(f"{cid}: already prepared", flush=True)
            continue
        run([PY, "tools/podcast/prepare.py", FOLDER, i, "--id", cid], cwd=ROOT)
        # Where the tracked crop sits on the source: usually the only cut worth a look.
        run([PY, "tools/podcast/trackviz.py", cid, f"out/track-{cid}.jpg", "12"], cwd=ROOT)


def sheet(cid):
    """Six frames across the clip, for a quick look at the finished render."""
    video = OUT / f"{cid}.mp4"
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "csv=p=0", str(video)], capture_output=True, text=True).stdout.strip())
    run(["ffmpeg", "-y", "-v", "error", "-i", video, "-vf",
         f"fps=6/{dur},scale=270:-1,tile=6x1", "-frames:v", "1", str(OUT / f"{cid}.sheet.png")])


def render():
    OUT.mkdir(parents=True, exist_ok=True)
    run(["npx", "remotion", "browser", "ensure"], cwd=ROOT)
    for cid in clip_ids():
        run([PY, "tools/podcast/sfx.py", cid], cwd=ROOT)
        raw = OUT / f"{cid}.raw.mp4"
        run(["npx", "remotion", "render", cid, raw, "--log=warn", "--timeout=180000",
             "--concurrency=2"], cwd=ROOT)
        # Master to -14 LUFS for Shorts/Reels.
        run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-c:v", "copy",
             "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
             str(OUT / f"{cid}.mp4")])
        raw.unlink(missing_ok=True)
        sheet(cid)
        # Loudness proof for the run log.
        ebur = subprocess.run(["ffmpeg", "-i", str(OUT / f"{cid}.mp4"), "-af", "ebur128", "-f", "null", "-"],
                              capture_output=True, text=True).stderr
        print(cid, " ".join(ln.strip() for ln in ebur.splitlines() if " I:" in ln or " LRA:" in ln), flush=True)


def main():
    if not (FOLDER / "source.json").exists():
        sys.exit(f"missing {FOLDER}/source.json")

    if not (FOLDER / "words.json").exists():
        transcribe()
        if not (FOLDER / "words.json").exists():
            return
    if not (FOLDER / "moments.json").exists():
        print("stage=waiting-moments", flush=True)
        return
    if len(json.loads((FOLDER / "moments.json").read_text())) != COUNT:
        sys.exit(f"moments.json does not have {COUNT} moments")

    write_clips()
    if any(not (ROOT / "public/podcast-shorts" / cid / "clip.json").exists() for cid in clip_ids()):
        prepare()
    missing = [cid for cid in clip_ids() if not (ROOT / "public/podcast-shorts" / cid / "plan.json").exists()]
    if missing:
        print(f"stage=waiting-plan: {', '.join(missing)}", flush=True)
        return

    render()
    print("stage=render", flush=True)


if __name__ == "__main__":
    main()
