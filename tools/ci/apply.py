#!/usr/bin/env python3
"""Write moments.json / plan.json from JSON handed in by the agent.

The moment picking and the edit planning need an agent, and the runner has no agent
login. So those two JSON objects are written here and committed; tools/ci/advance.py
then cuts, tracks and renders from them. This keeps the pipeline's own rules intact
(snapping to word boundaries, the hook/rewind quiet zone, the graphics spacing).

Usage:
  python tools/ci/apply.py moments podcasts/<slug> <moments.json>
  python tools/ci/apply.py plan <clip-id> <plan.json>
  python tools/ci/apply.py teaser <slug> <index> <teaser.json>

<plan.json> is the raw shape plan.py's prompt asks for (hook, emphasis, zooms, graphics,
fx, fixes with word indices); this applies the same guards plan.py applies.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/podcast"))
from moments import find_phrase, total  # noqa: E402


def snap_moments(folder: Path, raw: dict) -> list:
    """Snap each pick to word boundaries and score it, exactly as moments.py does."""
    data = json.loads((folder / "words.json").read_text())
    words = [w for s in data["segments"] for w in s["words"]]
    out = []
    for m in raw["moments"]:
        m["score"] = total(m["scores"])
    for m in sorted(raw["moments"], key=lambda m: -m["score"]):
        a = find_phrase(words, m["first_words"], m["start"], want="start")
        b = find_phrase(words, m["last_words"], m["end"], want="end")
        start = words[a]["s"] if a is not None else m["start"]
        end = words[b]["e"] if b is not None else m["end"]
        snapped = a is not None and b is not None
        if m.get("segments"):
            for seg in m["segments"]:
                sa = find_phrase(words, seg["first_words"], seg["start"], want="start")
                sb = find_phrase(words, seg["last_words"], seg["end"], want="end")
                seg["start"] = round(words[sa]["s"], 2) if sa is not None else seg["start"]
                seg["end"] = round(words[sb]["e"], 2) if sb is not None else seg["end"]
                snapped = snapped and sa is not None and sb is not None
            start, end = m["segments"][0]["start"], m["segments"][-1]["end"]
        m.update(start=round(start, 2), end=round(end, 2), snapped=snapped,
                 duration=round(sum(g["end"] - g["start"] for g in m["segments"])
                                if m.get("segments") else end - start, 1))
        out.append(m)
        print(f"{m['score']:>3} {m['start']:7.1f}-{m['end']:7.1f} ({m['duration']:4.1f}s) "
              f"{'snapped' if snapped else 'UNSNAPPED'} | {m['hook_title']}")
    return out


def snap_teaser(folder: Path, index: int, t: dict):
    data = json.loads((folder / "words.json").read_text())
    moments = json.loads((folder / "moments.json").read_text())
    m = moments[index]
    spans = m.get("segments") or [{"start": m["start"], "end": m["end"]}]
    words = [w for s in data["segments"] for w in s["words"]
             if any(sp["start"] - 1 <= w["s"] <= sp["end"] + 1 for sp in spans)]
    a = find_phrase(words, t["first_words"], t["start"], want="start")
    b = find_phrase(words, t["last_words"], t["end"], want="end")
    t["start"] = round(words[a]["s"], 2) if a is not None else t["start"]
    t["end"] = round(words[b]["e"], 2) if b is not None else t["end"]
    m["teaser"] = t
    (folder / "moments.json").write_text(json.dumps(moments, indent=2, ensure_ascii=False))
    print(f"teaser {t['start']:.1f}-{t['end']:.1f} ({t['end'] - t['start']:.1f}s) "
          f"{'snapped' if a is not None and b is not None else 'UNSNAPPED'}: {t['label']}")


def apply_plan(clip_id: str, raw: dict):
    d = ROOT / "public/podcast-shorts" / clip_id
    clip = json.loads((d / "clip.json").read_text())
    words = clip["words"]
    n = len(words)

    quiet = max(2.6, (clip.get("teaserEnd") or 0) + 1.8)
    # Caption fixes go into clip.json (the recogniser's word stays in "asr"); this must happen before
    # the beats are anchored, because a fix changes neither the index nor the timing.
    fixed = []
    for f in raw.get("fixes", []):
        i, wd = f["index"], f["word"].strip()
        if 0 <= i < n and wd and wd != words[i]["w"]:
            words[i].setdefault("asr", words[i]["w"])
            fixed.append(f"{words[i]['w']}→{wd}")
            words[i]["w"] = wd
    (d / "clip.json").write_text(json.dumps(clip, ensure_ascii=False))

    at = lambda i: round(words[max(0, min(n - 1, int(i)))]["s"], 3)
    end = clip["duration"]
    fit = lambda t, dur: max(0.0, min(dur, end - t - 0.05))

    zooms = []
    for z in sorted(raw["zooms"], key=lambda z: z["at"]):
        t = at(z["at"])
        if zooms and t < zooms[-1]["t"] + zooms[-1]["dur"] + 0.3:
            continue
        zooms.append({"t": t, "dur": round(fit(t, z["dur"]), 2),
                      "to": max(1.05, min(1.5, z["to"])), "kind": z["kind"]})

    graphics, last_end = [], quiet
    for g in sorted(raw["graphics"], key=lambda g: g["at"]):
        t = max(at(g["at"]), quiet)
        if t < last_end + 0.5 or t > end - 1.0:
            continue
        g = {k: v for k, v in g.items() if k != "at" and v not in ("", None)}
        g["t"], g["dur"] = t, round(fit(t, g["dur"]), 2)
        if g["type"] == "stat" and "value" not in g:
            continue
        if g["type"] == "emoji" and "emoji" not in g:
            continue
        if g["type"] in ("kinetic", "callout", "quote") and "text" not in g:
            continue
        graphics.append(g)
        last_end = t + g["dur"]

    slams = [(g["t"] - 0.3, g["t"] + g["dur"]) for g in graphics if g["type"] == "kinetic"]
    fx = []
    for f in sorted(raw.get("fx", []), key=lambda f: f["at"]):
        t = at(f["at"])
        if t < quiet or t > end - 0.8 or (fx and t < fx[-1]["t"] + 2) or any(a <= t <= b for a, b in slams):
            continue
        fx.append({"t": t, "kind": f["kind"],
                   **({"color": f["color"]} if re.fullmatch(r"#[0-9A-Fa-f]{6}", f.get("color") or "") else {})})
    fx = fx[:6]

    plan = {"hook": raw["hook"], "emphasis": sorted({i for i in raw["emphasis"] if 0 <= i < n}),
            "zooms": zooms, "graphics": graphics, "fx": fx}
    (d / "plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False))
    print(f"{clip_id}: hook '{plan['hook']}', {len(zooms)} zooms, {len(graphics)} graphics "
          f"({', '.join(g['type'] for g in graphics)}), {len(plan['emphasis'])} emphasised, "
          f"{len(fx)} fx ({', '.join(f['kind'] for f in fx) or 'none'}), fixes: {', '.join(fixed) or 'none'}")


def main():
    what = sys.argv[1]
    if what == "moments":
        folder = ROOT / sys.argv[2]
        raw = json.loads(Path(sys.argv[3]).read_text())
        (folder / "moments.json").write_text(
            json.dumps(snap_moments(folder, raw), indent=2, ensure_ascii=False))
    elif what == "teaser":
        snap_teaser(ROOT / sys.argv[2], int(sys.argv[3]), json.loads(Path(sys.argv[4]).read_text()))
    elif what == "plan":
        apply_plan(sys.argv[2], json.loads(Path(sys.argv[3]).read_text()))
    else:
        sys.exit(f"unknown step {what} (moments, plan, teaser)")


if __name__ == "__main__":
    main()
