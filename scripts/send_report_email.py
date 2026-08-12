#!/usr/bin/env python3
"""Email a generated PDF report (and optional highlight clips) via Gmail SMTP.

Usage: send_report_email.py <pdf_path> <subject> <body_text> [clip1 clip2 ...]

All attachments always get sent — nothing is silently dropped. The PDF goes
out in the first email together with as many clips as fit under Gmail's size
limit; any remaining clips are packed into additional follow-up emails
(subject suffixed with "(2/3)" etc.) until everything has been delivered.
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
MAX_BATCH_BYTES = 18 * 1024 * 1024


def load_env(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def make_batches(pdf_path: Path, clip_paths: list[Path]) -> list[list[Path]]:
    """First batch always starts with the PDF. Oversized single files (bigger
    than the whole budget on their own) get their own batch rather than being
    dropped."""
    batches: list[list[Path]] = [[pdf_path]]
    running = pdf_path.stat().st_size
    for p in clip_paths:
        size = p.stat().st_size
        if running + size <= MAX_BATCH_BYTES:
            batches[-1].append(p)
            running += size
        else:
            batches.append([p])
            running = size
    return batches


def send_one(sender: str, app_password: str, recipient: str, subject: str, body: str,
             files: list[Path]) -> None:
    """Opens a fresh SMTP connection for this single message. Reusing one
    connection across several large-attachment sends was observed to have
    Gmail silently swallow the 2nd/3rd message (accepted, never delivered,
    no bounce) — a fresh connect+login per email avoids that entirely."""
    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))
    for p in files:
        with open(p, "rb") as f:
            part = MIMEApplication(f.read(), Name=p.name)
        part["Content-Disposition"] = f'attachment; filename="{p.name}"'
        msg.attach(part)
    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(sender, app_password)
        server.sendmail(sender, [recipient], msg.as_string())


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

    missing = [p for p in clip_paths if not p.exists()]
    existing_clips = [p for p in clip_paths if p.exists()]

    env = load_env(ENV_FILE)
    sender = env["GMAIL_ADDR"]
    app_password = env["GMAIL_APP_PASSWORD"].replace(" ", "")
    recipient = env["REPORT_TO_EMAIL"]

    batches = make_batches(pdf_path, existing_clips)
    n = len(batches)

    missing_note = ""
    if missing:
        missing_note = "\n\n(경로를 찾지 못해 보내지 못한 파일: " + ", ".join(str(p) for p in missing) + ")"

    for i, batch in enumerate(batches, start=1):
        batch_subject = subject if n == 1 else f"{subject} ({i}/{n})"
        if i == 1:
            batch_body = body + missing_note
            if n > 1:
                batch_body += f"\n\n(용량 제한으로 첨부를 {n}통으로 나눠 보냅니다 — 이 메일이 1/{n})"
        else:
            batch_body = f"이전 메일({subject})의 나머지 첨부 파일입니다. ({i}/{n})"
        send_one(sender, app_password, recipient, batch_subject, batch_body, batch)

    total_files = sum(len(b) for b in batches)
    print(f"EMAIL_SENT_OK:{n} email(s), {total_files} files total, {len(missing)} missing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
