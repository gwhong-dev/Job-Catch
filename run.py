"""Job-Catch 실행.

  python run.py            수집해서 쌓기. 월요일 18시(KST)가 지났고 그 주 메일이 아직이면 한 통으로 발송
  python run.py --dry-run  메일 대신 output/mail_<날짜>.html 저장 (기록은 건드리지 않음)
  python run.py --force    요일 · 시각과 상관없이 지금 보냄

메일은 일주일에 한 번, 수집은 하루 한 번 (jobcatch/schedule.py · jobcatch/pending.py). 할 일이 없으면 바로 끝낸다.

공개 실행 로그에 남으므로 건수만 출력한다 (키워드 · 제목 · 설정 내용은 출력하지 않음).
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Mapping

from jobcatch import company, history, jobkorea, mail, pending, saramin, schedule
from jobcatch.ai import Gemini
from jobcatch.commute import Kakao
from jobcatch.config import ConfigError, load_config
from jobcatch.digest import DetailFetcher, Fetcher, build, collect

ROOT = Path(__file__).parent

FETCHERS: dict[str, Fetcher] = {"saramin": saramin.fetch, "jobkorea": jobkorea.fetch}
DETAILS: dict[str, DetailFetcher] = {"saramin": saramin.fetch_detail, "jobkorea": jobkorea.fetch_detail}


def main(
    argv: list[str],
    env: Mapping[str, str],
    root: Path,
    fetchers: dict[str, Fetcher] | None = None,
    sender: Callable[[str, str, Mapping[str, str]], None] = mail.send,
    now: datetime | None = None,
    details: dict[str, DetailFetcher] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    ai_factory: Callable[[str, str], object] = Gemini,
    gather: Callable = company.gather,
) -> int:
    dry_run = "--dry-run" in argv
    force = "--force" in argv
    now = now or datetime.now(schedule.KST)
    today = now.date()
    try:
        cfg = load_config(env, root / "config.toml")
    except ConfigError as err:
        print(f"설정 오류: {err}", file=sys.stderr)
        return 2

    sent_path = root / "data" / "sent.json"
    pending_path = root / "data" / "pending.json"
    held = pending.load(pending_path)
    sending = dry_run or force or schedule.due(now, history.last_sent(sent_path))
    mail_day = None if sending else schedule.next_send(now)
    if not sending:
        # 할 일이 없으면 사이트 요청 · AI 호출도 하지 않는다 (예약이 여러 번 걸려 있음)
        if today < schedule.COLLECT_FROM:
            print(f"쉬는 중 — 수집 {schedule.COLLECT_FROM}, 메일 {schedule.START} 부터")
            return 0
        if held.collected == today:
            print(f"오늘 수집 끝 · 다음 메일 {mail_day} — 건너뜀")
            return 0

    collected = collect(cfg, today, fetchers or FETCHERS, sleep)
    seen_path = root / "data" / "seen.json"
    entries = history.load(seen_path)
    history.prune(entries, today)

    key = env.get("KAKAO_REST_KEY", "").strip()
    kakao = Kakao(key) if key else None
    ai_key = env.get("GEMINI_API_KEY", "").strip()
    ai = ai_factory(ai_key, cfg.ai_model) if ai_key else None
    digest, waiting = build(
        collected, cfg, entries, today,
        details=details if details is not None else DETAILS, kakao=kakao, sleep=sleep, ai=ai,
        gather=gather if ai is not None else None, held=held.jobs, mail_day=mail_day,
    )
    digest.missed += held.missed
    # 같은 날 다시 수집해 성공했으면 그날 실패는 지운다
    failed_days = {s: rest for s, days in held.failed_days.items()
                   if (rest := [d for d in days if d != today.isoformat()])}
    digest.failed_days = {s: len(days) for s, days in failed_days.items()}

    counts = ", ".join(f"{mail.SITE_NAMES.get(s, s)} {n}건" for s, n in collected.counts.items())
    commute_n = sum(1 for j in waiting if j.commute_min is not None)
    print(f"{counts} 수집 · 이번에 찾은 새 공고 {digest.fresh_total}건 · 메일에 실릴 공고 {digest.new_total}건 · 마감임박 {len(digest.closing)}건"
          f" · 다시 알림 {len(digest.reminders)}건 · 중복 {digest.duplicates}건"
          f" · 통근 계산 {commute_n}건 · 적합도 하로 뺌 {digest.dropped_low}건 · 메일 전 마감 {digest.missed}건")
    for site in digest.failed_sites:
        print(f"경고: {mail.SITE_NAMES.get(site, site)} 수집 실패", file=sys.stderr)
    for reason in collected.errors:
        print(f"  실패 이유: {reason}", file=sys.stderr)
    if digest.commute_no_home:
        print("경고: 통근 계산 꺼짐 (집 주소 없음)", file=sys.stderr)
    if digest.commute_failed:
        print("경고: 통근 시간 계산 실패", file=sys.stderr)
    # 분석 적중률 (방법 2로 바꿀지 판단하는 재료). 건수만 남긴다
    print(f"상세 읽음 {digest.detail_read} · 상세 실패 {digest.detail_failed}"
          f" · 본문 {digest.with_body}건 중 요약 {digest.with_summary} · 필수조건 {digest.with_required}"
          f" · 내일 다시 {digest.deferred}")
    for site in digest.detail_failed_sites:
        print(f"경고: {mail.SITE_NAMES.get(site, site)} 상세 페이지 읽기 실패", file=sys.stderr)
    # AI 요약도 건수 · HTTP 상태만 (본문 · 응답 · 적합도 기준 · 키는 찍지 않음)
    a = digest.ai
    if a is None:
        print("AI 요약 꺼짐")
    else:
        reasons = f" ({a.failure_text()})" if a.failures else ""
        print(f"AI 요약 {a.done}건 / 대상 {a.targets}건 · 실패 {a.failed}{reasons} · 건너뜀 {a.skipped}"
              f" · 빠진 이미지 {a.dropped_images}"
              f" · 적합도 상 {a.fit['상']} 중 {a.fit['중']} 하 {a.fit['하']}"
              f" · 이미지 글자 {a.image_texts} · 회사 정리 {a.companies}")
        if getattr(ai, "fell_back", False):
            print(f"경고: {cfg.ai_model} 가 붐벼서 {ai.model} 로 바꿔 요약함", file=sys.stderr)
        if a.stopped is not None:
            print(f"경고: AI 요약 중단 (HTTP {a.stopped})", file=sys.stderr)
        elif a.all_failed:
            print("경고: AI 요약 전부 실패", file=sys.stderr)

    if not sending:
        problems = list(digest.failed_sites)
        if a is not None and (a.stopped is not None or a.all_failed):
            problems.append("ai")
        if digest.commute_failed:
            problems.append("commute")
        if digest.detail_failed_sites:
            problems.append("detail")
        for what in problems:
            failed_days.setdefault(what, []).append(today.isoformat())
        history.record_excluded(entries, digest.excluded_after_lookup, today)
        history.save(seen_path, entries)
        # 실패한 사이트가 있으면 수집을 끝낸 날로 적지 않는다: 그날 남은 예약이 다시 수집한다
        done = held.collected if digest.failed_sites else today
        pending.save(pending_path, pending.Pending(waiting, done, digest.missed, failed_days))
        print(f"수집만 함 · 쌓인 공고 {len(waiting)}건 · 다음 메일 {mail_day}")
        return 0

    subject = mail.subject(digest)
    html = mail.render_html(digest)
    size_kb = len(html.encode("utf-8")) / 1024
    print(f"메일 크기 {size_kb:.0f}KB")
    if size_kb > mail.CLIP_KB:
        # Gmail 은 본문이 약 102KB 를 넘으면 뒷부분을 '전체 메일 보기' 로 접는다
        print(f"경고: 메일이 {mail.CLIP_KB}KB 를 넘어 Gmail 에서 뒷부분이 접힐 수 있음", file=sys.stderr)
    if dry_run:
        out = root / "output" / f"mail_{today.isoformat()}.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html, encoding="utf-8")
        print(f"미리보기 저장: {out.relative_to(root)}")
        return 0

    try:
        sender(subject, html, env)
    except Exception as err:
        reason = str(err) if isinstance(err, mail.MailError) else type(err).__name__
        print(f"메일 발송 실패 ({reason})", file=sys.stderr)
        return 1

    history.record(entries, waiting, today)
    history.record_excluded(entries, digest.excluded_after_lookup, today)
    history.save(seen_path, entries)
    # 보낸 공고 기록을 먼저 남긴다: 날짜만 남고 공고 기록이 빠지면 다음 메일에 같은 공고가 다시 나간다
    pending.save(pending_path, pending.Pending(collected=today))
    history.mark_sent(sent_path, schedule.mark_day(now))
    print("메일 발송 완료")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ, ROOT))
