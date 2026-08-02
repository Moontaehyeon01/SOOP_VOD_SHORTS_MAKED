#!/usr/bin/env python3
"""Email a generated PDF report via Gmail SMTP.

Usage: send_report_email.py <pdf_path> <subject> [body_text]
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
    if len(sys.argv) < 3:
        print("usage: send_report_email.py <pdf_path> <subject> [body_text]", file=sys.stderr)
        return 2

    pdf_path = Path(sys.argv[1])
    subject = sys.argv[2]
    body = sys.argv[3] if len(sys.argv) > 3 else "자동 생성된 경기 분석 리포트를 첨부합니다."

    if not pdf_path.exists():
        print(f"ERROR: pdf not found: {pdf_path}", file=sys.stderr)
        return 1

    env = load_env(ENV_FILE)
    sender = env["GMAIL_ADDR"]
    app_password = env["GMAIL_APP_PASSWORD"].replace(" ", "")
    recipient = env["REPORT_TO_EMAIL"]

    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    with open(pdf_path, "rb") as f:
        part = MIMEApplication(f.read(), Name=pdf_path.name)
    part["Content-Disposition"] = f'attachment; filename="{pdf_path.name}"'
    msg.attach(part)

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(sender, app_password)
        server.sendmail(sender, [recipient], msg.as_string())

    print("EMAIL_SENT_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
