"""Job-Catch 실행.

  python run.py            수집 → 메일 발송 → 보낸 기록 저장
  python run.py --dry-run  메일 대신 output/mail_<날짜>.html 저장 (기록은 건드리지 않음)
  python run.py --force    오늘(KST) 이미 보냈어도 다시 보냄

하루 한 번만 보낸다: 그날 발송에 성공한 기록(data/sent.json)이 있으면 수집도 하지 않고 끝낸다.

공개 실행 로그에 남으므로 건수만 출력한다 (키워드 · 제목 · 설정 내용은 출력하지 않음).
"""

from __future__ import annotations

import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Mapping

from jobcatch import company, history, jobkorea, mail, saramin
from jobcatch.ai import Gemini
from jobcatch.commute import Kakao
from jobcatch.config import ConfigError, load_config
from jobcatch.digest import DetailFetcher, Fetcher, build, collect

ROOT = Path(__file__).parent
KST = timezone(timedelta(hours=9))

FETCHERS: dict[str, Fetcher] = {"saramin": saramin.fetch, "jobkorea": jobkorea.fetch}
DETAILS: dict[str, DetailFetcher] = {"saramin": saramin.fetch_detail, "jobkorea": jobkorea.fetch_detail}


def main(
    argv: list[str],
    env: Mapping[str, str],
    root: Path,
    fetchers: dict[str, Fetcher] | None = None,
    sender: Callable[[str, str, Mapping[str, str]], None] = mail.send,
    today: date | None = None,
    details: dict[str, DetailFetcher] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    ai_factory: Callable[[str, str], object] = Gemini,
    gather: Callable = company.gather,
) -> int:
    dry_run = "--dry-run" in argv
    force = "--force" in argv
    today = today or datetime.now(KST).date()
    try:
        cfg = load_config(env, root / "config.toml")
    except ConfigError as err:
        print(f"설정 오류: {err}", file=sys.stderr)
        return 2

    sent_path = root / "data" / "sent.json"
    if not dry_run and not force and history.last_sent(sent_path) == today:
        # 예약 실행이 늦게 한 번 더 돌거나 손으로 다시 돌린 경우: 사이트 요청 · AI 호출도 아낀다
        print("오늘 이미 보냄 — 건너뜀")
        return 0

    collected = collect(cfg, today, fetchers or FETCHERS, sleep)
    seen_path = root / "data" / "seen.json"
    entries = history.load(seen_path)
    history.prune(entries, today)

    key = env.get("KAKAO_REST_KEY", "").strip()
    kakao = Kakao(key) if key else None
    ai_key = env.get("GEMINI_API_KEY", "").strip()
    ai = ai_factory(ai_key, cfg.ai_model) if ai_key else None
    digest, new_jobs = build(
        collected, cfg, entries, today,
        details=details if details is not None else DETAILS, kakao=kakao, sleep=sleep, ai=ai,
        gather=gather if ai is not None else None,
    )

    counts = ", ".join(f"{mail.SITE_NAMES.get(s, s)} {n}건" for s, n in collected.counts.items())
    commute_n = sum(1 for j in new_jobs if j.commute_min is not None)
    print(f"{counts} 수집 · 새 공고 {digest.new_total}건 · 마감임박 {len(digest.closing)}건"
          f" · 통근 계산 {commute_n}건 · 적합도 하로 뺌 {digest.dropped_low}건")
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

    history.record(entries, new_jobs, today)
    history.record_excluded(entries, digest.excluded_after_lookup, today)
    history.save(seen_path, entries)
    # 보낸 공고 기록을 먼저 남긴다: 날짜만 남고 공고 기록이 빠지면 다음 날 같은 공고가 다시 나간다
    history.mark_sent(sent_path, today)
    print("메일 발송 완료")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ, ROOT))
