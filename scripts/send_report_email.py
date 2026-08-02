#!/usr/bin/env python3
"""Email a generated PDF report (and optional highlight clips) via Gmail SMTP.

Usage: send_report_email.py <pdf_path> <subject> <body_text> [clip1 clip2 ...]

Attachments are added in order (PDF first, then clips) until the total
approaches Gmail's ~25MB limit; anything that would push it over is skipped
and listed in the email body instead, so the send never silently fails due
to size.
"""
from __future__ import annotations

import smtplib
import sys
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "soop-watch"
ENV_FILE = CONFIG_DIR / ".env"

# Stay well under Gmail's 25MB limit to leave room for MIME base64 overhead
# (~37% inflation) and headers.
MAX_TOTAL_BYTES = 18 * 1024 * 1024


def load_env(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def main() -> int:
    if len(sys.argv) < 4:
        print("usage: send_report_email.py <pdf_path> <subject> <body_text> [clip1 clip2 ...]", file=sys.stderr)
        return 2

    pdf_path = Path(sys.argv[1])
    subject = sys.argv[2]
    body = sys.argv[3]
    clip_paths = [Path(p) for p in sys.argv[4:]]

    if not pdf_path.exists():
        print(f"ERROR: pdf not found: {pdf_path}", file=sys.stderr)
        return 1

    env = load_env(ENV_FILE)
    sender = env["GMAIL_ADDR"]
    app_password = env["GMAIL_APP_PASSWORD"].replace(" ", "")
    recipient = env["REPORT_TO_EMAIL"]

    candidates = [pdf_path] + [p for p in clip_paths if p.exists()]
    missing = [p for p in clip_paths if not p.exists()]

    attached: list[Path] = []
    skipped: list[Path] = []
    running_total = 0
    for p in candidates:
        size = p.stat().st_size
        if running_total + size > MAX_TOTAL_BYTES and p != pdf_path:
            skipped.append(p)
            continue
        attached.append(p)
        running_total += size

    extra_note = ""
    if skipped:
        extra_note += "\n\n(용량 제한으로 첨부하지 못한 클립: " + ", ".join(p.name for p in skipped) + ")"
    if missing:
        extra_note += "\n\n(경로를 찾지 못해 첨부하지 못한 파일: " + ", ".join(str(p) for p in missing) + ")"

    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.attach(MIMEText(body + extra_note, "plain", "utf-8"))

    for p in attached:
        with open(p, "rb") as f:
            part = MIMEApplication(f.read(), Name=p.name)
        part["Content-Disposition"] = f'attachment; filename="{p.name}"'
        msg.attach(part)

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(sender, app_password)
        server.sendmail(sender, [recipient], msg.as_string())

    print(f"EMAIL_SENT_OK:{len(attached)} attachments ({running_total/1024/1024:.1f}MB), "
          f"{len(skipped)} skipped for size, {len(missing)} missing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
