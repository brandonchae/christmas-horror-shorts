Applied with the snipshorts skill.

## What it does

Takes a long video, finds the strongest 20-45 s moments, and renders each as a 1080x1920 Short: jump-cut dead air, speaker-tracked 9:16 crop, word-synced bold captions, punch zooms, motion graphics, SFX, a cold-open rewind, and a -14 LUFS master.

## Where each step runs

| Step | Where | Why |
|---|---|---|
| Fetch, transcribe, cut, track the speaker, render | GitHub Actions | needs ffmpeg, OpenCV and Chrome |
| Pick the moments, write each edit plan | here, from the committed transcript | needs an agent CLI, which the runner has no login for |

The workflow stops at whichever input is missing, writes what it produced, commits it, and the next push carries on. Nothing gets uploaded or posted anywhere.

## One-time setup (only once per repo)

`podcasts/<slug>/source.json` holds the source. Everything else is derived from it.

## Sizing

At 1080x1920 a 45 s clip renders in about 2 minutes 40 on an M1 Max; the runner is a few times slower, so budget roughly 10 minutes per clip plus prep. A 5-clip run is around an hour, which sits inside the 350-minute job timeout.
