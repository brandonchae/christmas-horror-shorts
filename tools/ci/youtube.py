#!/usr/bin/env python3
"""Find a YouTube player client that works from this machine, and write it to yt-dlp's config.

YouTube serves a "Sign in to confirm you're not a bot" page to datacenter IPs for its default
clients. One of the other player clients usually still answers, and a config file means every
yt-dlp call in the pipeline (including prepare.py's section fetches) picks it up.

Usage: .venv/bin/python tools/ci/youtube.py <video-url>
Writes ~/.config/yt-dlp/config. Prints the combo it settled on, or why none worked.
"""
import os
import subprocess
import sys
from pathlib import Path

CONFIG = Path.home() / ".config/yt-dlp/config"

# Tried in order; the first that returns a title wins. `default` is yt-dlp's own pick.
COMBOS = [
    None,
    "web_safari",
    "tv_embedded",
    "mweb",
    "android_vr",
    "web_embedded",
    "ios",
    "android",
    "tv",
    "web_safari,tv_embedded,mweb",
]


def probe(url: str, client):
    cmd = [".venv/bin/yt-dlp", "--simulate", "--skip-download", "--no-warnings",
           "--print", "%(title)s"]
    if client:
        cmd += ["--extractor-args", f"youtube:player_client={client}"]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    out = r.stdout.strip().splitlines()
    if r.returncode == 0 and out and out[-1] and "Sign in" not in out[-1]:
        return out[-1]
    return None


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else "https://www.youtube.com/watch?v=dI_MVjoctJM"
    for client in COMBOS:
        try:
            title = probe(url, client)
        except subprocess.TimeoutExpired:
            print(f"{client or 'default'}: timed out", flush=True)
            continue
        if title:
            print(f"{client or 'default'}: works ({title})", flush=True)
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            lines = ["--js-runtimes", "node"]
            if client:
                lines += ["--extractor-args", f"youtube:player_client={client}"]
            CONFIG.write_text("\n".join(lines) + "\n")
            print(f"wrote {CONFIG}", flush=True)
            return
        print(f"{client or 'default'}: blocked", flush=True)
    sys.exit("no player client worked; YouTube is refusing this IP")


if __name__ == "__main__":
    main()
