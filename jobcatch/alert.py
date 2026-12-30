"""메일을 보낼 차례(월요일 18시 뒤)의 실행이 실패하면 짧은 알림 메일 (그 주에 한 번).

수집만 하는 날의 실패에는 보내지 않는다: 같은 문제가 월요일까지 남으면 그때 알린다.

11/24~11/30 예약 실행이 매일 실패했는데 메일이 안 오는 것 말고는 알 길이 없어 6일을 놓쳤다.
실패 이유(실행 로그 끝 몇 줄)와 로그 링크를 보낸다. 로그는 원래 공개라 건수 · 오류 이유만 담겨 있다.
"""

from __future__ import annotations

import json
import os
import smtplib
import sys
from datetime import date, datetime
from email.mime.text import MIMEText
from html import escape
from pathlib import Path
from typing import Callable, Mapping

from . import schedule

# 패키지 설치(pip)가 실패한 날에도 보내야 해서 표준 라이브러리만 쓴다 (jobcatch.mail 은 requests · bs4 까지 불러옴)

TAIL_LINES = 15


def _read_date(path: Path) -> date | None:
    try:
        return date.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["date"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _tail(log: Path) -> str:
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return "(실행 로그 없음: 수집 단계 전에 멈춤)"
    return "\n".join(lines[-TAIL_LINES:]) or "(출력 없음)"


def send(subject: str, html_body: str, env: Mapping[str, str]) -> None:
    for name in ("GMAIL_USER", "GMAIL_APP_PASSWORD", "MAIL_TO"):
        if not env.get(name):
            raise RuntimeError(f"메일 설정 누락: {name}")
    msg = MIMEText(html_body, "html", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, env["GMAIL_USER"], env["MAIL_TO"]
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(env["GMAIL_USER"], env["GMAIL_APP_PASSWORD"])
        smtp.send_message(msg)


def notify(env: Mapping[str, str], now: datetime, log: Path, mark: Path, sent: Path,
           sender: Callable[[str, str, Mapping[str, str]], None] = send) -> bool:
    """이번 주 메일이 밀렸고 아직 알리지 않았으면 알림을 보내고 True (예약이 모두 실패해도 한 통)."""
    if not schedule.due(now, _read_date(sent)):
        print("메일 보낼 차례가 아님 — 실패 알림 건너뜀")
        return False
    last = _read_date(mark)
    if last is not None and last >= schedule.slot(now):
        print("이번 주 실패 알림 이미 보냄 — 건너뜀")
        return False
    run_url = ""
    if env.get("GITHUB_RUN_ID"):
        run_url = (f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/"
                   f"{env.get('GITHUB_REPOSITORY', '')}/actions/runs/{env['GITHUB_RUN_ID']}")
    link = f'<p><a href="{escape(run_url)}">실행 로그 보기 →</a></p>' if run_url else ""
    body = (
        '<div style="font-family:sans-serif;max-width:600px">'
        f"<p>이번 주 공고 메일을 만들다 실패했습니다. 다음 예약 시각에 다시 시도합니다.</p>{link}"
        '<pre style="white-space:pre-wrap;background:#f6f6f6;padding:12px;border-radius:8px;font-size:12px">'
        f"{escape(_tail(log))}</pre></div>"
    )
    sender(f"[Job-Catch] {now:%m/%d} 실행 실패", body, env)
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(json.dumps({"date": schedule.mark_day(now).isoformat()}), encoding="utf-8")
    print("실패 알림 메일 보냄")
    return True


if __name__ == "__main__":
    data = Path(__file__).resolve().parent.parent / "data"
    try:
        notify(os.environ, datetime.now(schedule.KST), data / "run.log", data / "alerted.json", data / "sent.json")
    except Exception as err:  # 알림이 실패해도 원래 실패를 가리지 않게 이름만 남긴다
        print(f"실패 알림도 못 보냄: {type(err).__name__}", file=sys.stderr)
        sys.exit(1)
