#!/usr/bin/env python3
"""Poll SOOP for the streamer's live status and for unprocessed VODs.

Trigger logic is transition-independent: every run compares the newest VOD
in the channel's VOD list against the last one we processed, regardless of
whether we ever directly observed a live->offline transition. This way a
broadcast that starts and ends between two polls (or while the app was
closed) still gets caught on the next poll, instead of being silently
missed forever.

Exit codes: always 0 (status communicated via stdout, not exit code).
Stdout (first line) is one of:
  LIVE
  OFFLINE_IDLE
  BASELINE_SET:<vod_id>
  NEW_VOD_READY:<vod_url>|<video_path>|<work_dir>
  ERROR:<message>
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CONFIG_DIR = Path.home() / ".config" / "soop-watch"
ENV_FILE = CONFIG_DIR / ".env"
STATE_FILE = Path(__file__).resolve().parent.parent / "state" / "state.json"
DOWNLOAD_ROOT = Path(__file__).resolve().parent.parent / "downloads"

LIVE_API_URL = "https://live.sooplive.com/afreeca/player_live_api.php"
VOD_LIST_URL = "https://chapi.sooplive.com/api/{bjid}/vods/all"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def load_env(path: Path) -> dict:
    out = {}
    if not path.exists():
        raise SystemExit(f"ERROR:config file not found: {path}")
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_processed_vod_id": None, "baseline_initialized": False}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def is_live(bjid: str) -> bool:
    data = urlencode({"bid": bjid}).encode()
    req = Request(LIVE_API_URL, data=data, headers={"User-Agent": UA})
    with urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    channel = payload.get("CHANNEL", {})
    return bool(channel.get("BNO")) and channel.get("RESULT") == 1


def find_newest_vod(bjid: str) -> dict | None:
    url = VOD_LIST_URL.format(bjid=bjid) + "?" + urlencode({"page": 1, "per_page": 5, "orderby": "reg_date"})
    req = Request(url, headers={"User-Agent": UA})
    with urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    items = payload.get("data") or []
    if not items:
        return None
    return items[0]


def download_vod(vod_url: str, work_dir: Path) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir = work_dir / "download"
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "yt-dlp", "-f", "hls-original", "--merge-output-format", "mp4",
        "--write-info-json", "--no-playlist", "--ignore-errors", "-N", "8",
        "-o", str(out_dir / "video.%(ext)s"),
        "--", vod_url,
    ]
    subprocess.run(cmd, check=False)
    candidates = list(out_dir.glob("video.mp4"))
    if not candidates:
        raise SystemExit("ERROR:yt-dlp did not produce video.mp4")
    return candidates[0]


def main() -> int:
    env = load_env(ENV_FILE)
    bjid = env.get("SOOP_BJID")
    if not bjid:
        print("ERROR:SOOP_BJID missing from config")
        return 0

    state = load_state()

    try:
        live_now = is_live(bjid)
    except Exception as exc:
        live_now = None
        print(f"ERROR:live check failed: {exc}", file=sys.stderr)

    try:
        vod = find_newest_vod(bjid)
    except Exception as exc:
        print(f"ERROR:vod list fetch failed: {exc}")
        return 0

    if not vod:
        print("LIVE" if live_now else "OFFLINE_IDLE")
        return 0

    vod_id = str(vod.get("title_no"))

    # First-ever run: record the current newest VOD as the baseline without
    # downloading it, so we don't retroactively process old backlog.
    if not state.get("baseline_initialized"):
        state["last_processed_vod_id"] = vod_id
        state["baseline_initialized"] = True
        save_state(state)
        print(f"BASELINE_SET:{vod_id}")
        return 0

    if vod_id == str(state.get("last_processed_vod_id")):
        # No unprocessed VOD right now.
        print("LIVE" if live_now else "OFFLINE_IDLE")
        return 0

    vod_url = f"https://vod.sooplive.com/player/{vod_id}/"
    work_dir = DOWNLOAD_ROOT / f"vod_{vod_id}_{int(time.time())}"
    try:
        video_path = download_vod(vod_url, work_dir)
    except SystemExit as exc:
        print(str(exc))
        return 0
    except Exception as exc:
        print(f"ERROR:download failed: {exc}")
        return 0

    state["last_processed_vod_id"] = vod_id
    save_state(state)
    print(f"NEW_VOD_READY:{vod_url}|{video_path}|{work_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
