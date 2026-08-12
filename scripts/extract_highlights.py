#!/usr/bin/env python3
"""Cut highlight clips from a VOD around flagged timestamps. Pure ffmpeg,
no LLM cost. Produces both a 16:9 clip and a simple center-cropped 9:16
(shorts-style) clip per highlight.

Usage:
  extract_highlights.py <video_path> <highlights.json> <out_dir> [--top N] [--pre-roll S] [--post-roll S]

highlights.json: [{"t": 1234.0, "label": "펜타킬"}, ...]  (t = seconds, absolute video time)

IMPORTANT — pre-roll sizing depends on how precisely `t` was located:
  - Timestamps found from coarse sampling (e.g. the light tier's 60s-interval
    frames) are only accurate to within that sampling interval, and the
    on-screen evidence (a kill banner, a scoreboard swing) always shows up
    AFTER the actual action already happened. Using a short pre-roll there
    cuts the clip's own highlight off — the moment ends up entirely before
    the clip starts. Default pre-roll here is deliberately large (45s) to
    cover that. If your source timestamps came from 1s-dense frames (the
    deep-tier PLAYBOOK.md pass), you can safely pass --pre-roll 8 or so.
  - When in doubt, err toward a larger --pre-roll — a clip that starts a
    few seconds too early is much less broken than one that starts after
    the highlight is already over.

Output files per highlight i (0-indexed, ranked by input order):
  <out_dir>/hl_{i:02d}_16x9.mp4
  <out_dir>/hl_{i:02d}_9x16.mp4
Plus <out_dir>/manifest.json describing what was produced.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

DEFAULT_PRE_ROLL = 45.0   # seconds of context before the flagged moment
DEFAULT_POST_ROLL = 12.0  # seconds after
# Quality-first CRF encode rather than a fixed low bitrate — a highlight clip
# that looks bad defeats the point. Email attachment size is no longer a hard
# constraint since send_report_email.py splits oversized batches into
# follow-up emails instead of dropping anything.
CRF = "20"
PRESET = "medium"


def probe_dimensions(video_path: str) -> tuple[int, int]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", video_path],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    w, h = out.split("x")
    return int(w), int(h)


def cut_clip(video_path: str, start: float, duration: float, out_path: Path, vf: str | None = None) -> None:
    cmd = ["ffmpeg", "-y", "-ss", f"{max(0.0, start):.2f}", "-i", video_path, "-t", f"{duration:.2f}"]
    if vf:
        cmd += ["-vf", vf]
    cmd += ["-c:v", "libx264", "-crf", CRF, "-preset", PRESET, "-c:a", "aac", "-b:a", "160k", str(out_path)]
    subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video_path")
    ap.add_argument("highlights_json")
    ap.add_argument("out_dir")
    ap.add_argument("--top", type=int, default=5, help="max number of highlights to render")
    ap.add_argument("--pre-roll", type=float, default=DEFAULT_PRE_ROLL,
                     help=f"seconds before t to start the clip (default {DEFAULT_PRE_ROLL})")
    ap.add_argument("--post-roll", type=float, default=DEFAULT_POST_ROLL,
                     help=f"seconds after t to end the clip (default {DEFAULT_POST_ROLL})")
    args = ap.parse_args()
    pre_roll, post_roll = args.pre_roll, args.post_roll

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    highlights = json.loads(Path(args.highlights_json).read_text(encoding="utf-8"))
    highlights = highlights[: args.top]

    width, height = probe_dimensions(args.video_path)
    # simple center crop to 9:16 from the source (no motion tracking - v1)
    crop_w = int(height * 9 / 16)
    crop_w -= crop_w % 2
    crop_x = (width - crop_w) // 2
    vertical_vf = f"crop={crop_w}:{height}:{crop_x}:0,scale=1080:1920"

    manifest = []
    for i, hl in enumerate(highlights):
        t = float(hl["t"])
        label = hl.get("label", "")
        start = t - pre_roll
        duration = pre_roll + post_roll

        wide_path = out_dir / f"hl_{i:02d}_16x9.mp4"
        vert_path = out_dir / f"hl_{i:02d}_9x16.mp4"

        cut_clip(args.video_path, start, duration, wide_path)
        cut_clip(args.video_path, start, duration, vert_path, vf=vertical_vf)

        manifest.append({
            "index": i,
            "timestamp_seconds": t,
            "label": label,
            "clip_start_seconds": start,
            "clip_duration_seconds": duration,
            "wide_path": str(wide_path),
            "vertical_path": str(vert_path),
        })

    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"HIGHLIGHTS_DONE:{len(manifest)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
