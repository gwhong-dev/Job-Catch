"""휴대폰에서 읽기 좋은 메일 HTML 을 만들고 Gmail 로 보낸다.

메일 앱은 <style> 을 무시하기도 해서 인라인 style 만 쓴다. 모든 글자는 이스케이프한다.
"""

from __future__ import annotations

import smtplib
from datetime import date
from email.mime.text import MIMEText
from html import escape
from typing import Mapping

from .digest import ClosingItem, Digest
from .models import Company, Job

SITE_NAMES = {"saramin": "사람인", "jobkorea": "잡코리아"}
WEEKDAYS = "월화수목금토일"

C_TEXT = "#1f2328"
C_SUB = "#59636e"
C_LINE = "#d1d9e0"
C_ACCENT = "#0b57d0"
C_WARN_BG = "#fff4e5"
C_WARN = "#8a4b00"
C_URGENT = "#c5221f"
C_FIT = {"상": "#1a7f37", "중": C_ACCENT, "하": C_WARN}  # '하' 카드는 digest 에서 빠지지만 색은 남겨 둔다
CLIP_KB = 100  # Gmail 은 본문이 약 102KB 를 넘으면 뒷부분을 접는다 (run.py 가 경고)


class MailError(Exception):
    pass


def _day(d: date) -> str:
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})"


def subject(d: Digest) -> str:
    head = f"[Job-Catch] {_day(d.today)}"
    parts = [f"새 공고 {d.new_total}건" if d.new_total else "새 공고 없음"]
    top = sum(x.fit == "상" for x in [*d.closing, *(j for jobs in d.new_by_track.values() for j in jobs)])
    if top:
        parts.append(f"적합도 상 {top}건")
    if d.closing:
        parts.append(f"마감임박 {len(d.closing)}건")
    if d.reminders:
        parts.append(f"다시 알림 {len(d.reminders)}건")
    return f"{head} {' · '.join(parts)}"


def _dday(deadline: date | None, today: date, fallback: str) -> str:
    if deadline is None:
        return fallback or "마감일 확인"
    n = (deadline - today).days
    return "D-day" if n == 0 else (f"D-{n}" if n > 0 else "마감")


C_TAG_BG = "#eef1f4"


def _badges(items: list[str], bg: str, color: str) -> str:
    return "".join(
        f'<span style="display:inline-block;margin:6px 4px 0 0;padding:2px 8px;border-radius:10px;'
        f'background:{bg};color:{color};font-size:12px">{escape(x)}</span>'
        for x in items
    )


def _company_html(info: Company | None, homepage: str, repeated: bool) -> str:
    """🏢 회사 표 (회사소개 · 사업 · 제품 · 인재상 + 홈페이지). 같은 회사가 앞에 나왔으면 한 줄만."""
    if info is None and not homepage:
        return ""
    box = f'<div style="margin-top:8px;font-size:13px;color:{C_TEXT};line-height:1.5">'
    if repeated:
        return f'{box}<span style="color:{C_SUB}">🏢 회사 정보는 위 같은 회사 카드 참고</span></div>'
    cell = f"padding:4px 6px;border-top:1px solid {C_LINE};vertical-align:top"
    rows = [(k, escape(v)) for k, v in (info.rows() if info else [])]
    if homepage:
        rows.append(("홈페이지", f'<a href="{escape(homepage, quote=True)}" style="color:{C_ACCENT}">'
                                f"{escape(homepage)}</a>"))
    trs = "".join(f'<tr><td style="{cell};white-space:nowrap;color:{C_SUB};width:64px">{escape(k)}</td>'
                  f'<td style="{cell}">{v}</td></tr>' for k, v in rows)
    return (f'{box}<div style="font-weight:600">🏢 회사 정보</div>'
            f'<table role="presentation" style="border-collapse:collapse;width:100%;font-size:13px;'
            f'margin-top:2px">{trs}</table></div>')


def _image_text_html(text: str) -> str:
    """🖼 이미지로 된 공고의 글자 (줄바꿈 유지)."""
    if not text:
        return ""
    body = "<br>".join(escape(line) for line in text.splitlines())
    return (f'<div style="margin-top:8px;background:{C_TAG_BG};border-radius:8px;padding:8px 10px;'
            f'font-size:12px;color:{C_TEXT};line-height:1.6">'
            f'<div style="font-weight:600;margin-bottom:2px">🖼 이미지 공고 글자</div>{body}</div>')


def _card(*, dday: str, urgent: bool, company: str, source: str, title: str, place: str,
          commute_min: int | None, summary: str, required: str, tags: list[str], flags: list[str],
          url: str, fit: str = "", fit_reason: str = "", image_text: str = "",
          company_info: Company | None = None, homepage: str = "", company_repeated: bool = False) -> str:
    color = C_URGENT if urgent else C_ACCENT
    where = [f"📍 {escape(place)}"] if place else []
    if commute_min is not None:
        where.append(f"🚇 약 {commute_min}분")
    line = f'<div style="font-size:13px;color:{C_TEXT};line-height:1.5;margin-top:4px">'
    summary_html = ""
    if fit:
        reason = f" · {escape(fit_reason)}" if fit_reason else ""
        summary_html += (f'{line}🎯 <b style="color:{C_FIT.get(fit, C_TEXT)}">{escape(fit)}</b>'
                         f"{reason}</div>")
    if summary:
        summary_html += f"{line}📝 {escape(summary)}</div>"
    if required:
        summary_html += f"{line}✅ 필수: {escape(required)}</div>"
    return (
        f'<div style="border:1px solid {C_LINE};border-radius:12px;padding:12px 14px;margin:0 0 10px">'
        f'<div style="font-size:13px;color:{C_SUB}">'
        f'<b style="color:{color}">{escape(dday)}</b> · {escape(company)} '
        f'<span style="color:{C_SUB}">[{escape(SITE_NAMES.get(source, source))}]</span></div>'
        f'<div style="font-size:15px;font-weight:600;color:{C_TEXT};margin:4px 0 2px;line-height:1.4">'
        f'<a href="{escape(url, quote=True)}" style="color:{C_TEXT};text-decoration:none">{escape(title)}</a></div>'
        f'<div style="font-size:13px;color:{C_SUB};line-height:1.5">{" · ".join(where)}</div>'
        f"{summary_html}"
        f"{_badges(tags, C_TAG_BG, C_SUB)}{_badges(flags, C_WARN_BG, C_WARN)}"
        f"{_company_html(company_info, homepage, company_repeated)}"
        f"{_image_text_html(image_text)}"
        f'<div style="margin-top:8px"><a href="{escape(url, quote=True)}" '
        f'style="color:{C_ACCENT};font-size:14px;font-weight:600;text-decoration:none">공고 보기 →</a></div>'
        f"</div>"
    )


def _seen(seen: set[str] | None, company: str) -> bool:
    """이 메일에서 같은 회사 카드가 이미 나왔는지. 처음이면 기록한다."""
    if seen is None:
        return False
    name = " ".join(company.split())
    if name in seen:
        return True
    seen.add(name)
    return False


def _extras(x: Job | ClosingItem, seen: set[str] | None, slim: int) -> dict:
    """카드의 큰 덩어리(이미지 글자 · 회사 표). slim 1 이면 적합도 '상' 카드에만, 2 면 싣지 않는다."""
    if slim > 1 or (slim and x.fit != "상"):
        return {}
    return dict(image_text=x.image_text, company_info=x.company_info, homepage=x.homepage,
                company_repeated=bool(x.company_info or x.homepage) and _seen(seen, x.company))


def _job_card(j: Job, today: date, seen: set[str] | None = None, slim: int = 0) -> str:
    title = f"{j.title} ({j.career})" if j.career else j.title
    return _card(
        dday=_dday(j.deadline, today, j.deadline_text), urgent=False, company=j.company,
        source=j.source, title=title, place=j.address or j.location, commute_min=j.commute_min,
        summary=j.summary, required=j.required, tags=j.tags, flags=j.flags, url=j.url,
        fit=j.fit, fit_reason=j.fit_reason, **_extras(j, seen, slim),
    )


def _closing_card(c: ClosingItem, today: date, seen: set[str] | None = None, slim: int = 0) -> str:
    return _card(
        dday=_dday(c.deadline, today, ""), urgent=True, company=c.company, source=c.source,
        title=f"{c.title} · {c.track}", place=c.address or c.location, commute_min=c.commute_min,
        summary=c.summary, required=c.required, tags=c.tags, flags=c.flags, url=c.url,
        fit=c.fit, fit_reason=c.fit_reason, **_extras(c, seen, slim),
    )


def _line(c: Job | ClosingItem, today: date) -> str:
    """한 줄 공고: 이미 카드로 보낸 다시 알림, 카드 수를 넘친 공고, 메일이 너무 클 때."""
    dday = _dday(c.deadline, today, getattr(c, "deadline_text", ""))
    tail = "".join([f" · 🎯 {escape(c.fit)}" if c.fit else "",
                    f" · 🚇 약 {c.commute_min}분" if c.commute_min is not None else ""])
    return (f'<div style="font-size:14px;line-height:1.5;margin:0 0 8px">'
            f'<b style="color:{C_URGENT}">{escape(dday)}</b> · '
            f'<a href="{escape(c.url, quote=True)}" style="color:{C_ACCENT};text-decoration:none">{escape(c.title)}</a>'
            f'<span style="color:{C_SUB}"> · {escape(c.company)}{tail}</span></div>')


def _subheading(text: str) -> str:
    return (f'<div style="font-size:14px;font-weight:600;color:{C_SUB};margin:14px 0 8px">'
            f"{escape(text)}</div>")


def _group_counts(jobs: list[Job]) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for j in jobs:
        counts[j.group] = counts.get(j.group, 0) + 1
    return list(counts.items())


def _fit_label(fit: str) -> str:
    return f"적합도 {fit}" if fit else "적합도 미판정 (AI 응답 없음)"


def _toc(d: Digest) -> str:
    lines = []
    if d.closing:
        lines.append(f"마감 임박 새 공고 {len(d.closing)}건")
    for name, jobs in d.new_by_track.items():
        if not jobs:
            continue
        groups = [(g, n) for g, n in _group_counts(jobs) if g]
        detail = f" ({' · '.join(f'{g} {n}' for g, n in groups)})" if groups else ""
        lines.append(f"{name} {len(jobs)}건{detail}")
    if d.reminders:
        lines.append(f"다시 알림 {len(d.reminders)}건 (맨 아래)")
    if d.dropped_low:
        lines.append(f"적합도 하 {d.dropped_low}건은 뺐습니다")
    if d.missed:
        lines.append(f"이 메일 전에 마감된 {d.missed}건은 싣지 못했습니다")
    if not lines:
        return ""
    items = "".join(f"<div>• {escape(line)}</div>" for line in lines)
    return (f'<div style="background:{C_TAG_BG};border-radius:10px;padding:10px 14px;margin:10px 0 0;'
            f'font-size:13px;color:{C_TEXT};line-height:1.7">{items}</div>')


def _heading(text: str) -> str:
    return (f'<h2 style="font-size:17px;color:{C_TEXT};margin:22px 0 10px;padding-bottom:6px;'
            f'border-bottom:2px solid {C_TEXT}">{escape(text)}</h2>')


# 수집만 하는 날의 실패 (digest.failed_days 의 키, 나머지 키는 사이트 이름)
FAILED_DAYS = {
    "ai": ("AI 요약", "그날 찾은 공고는 적합도 미판정 · 규칙 요약일 수 있습니다"),
    "commute": ("통근 시간 계산", "그날은 지역 목록으로 걸렀습니다"),
    "detail": ("상세 페이지 읽기", "그날 찾은 공고는 주소 · 요약이 없을 수 있습니다"),
}


def _warning(text: str) -> str:
    return (f'<div style="background:{C_WARN_BG};color:{C_WARN};border-radius:10px;padding:12px 14px;'
            f'margin:0 0 12px;font-size:14px;line-height:1.5">{escape(text)}</div>')


def render_html(d: Digest) -> str:
    """Gmail 이 뒷부분을 접을 크기면 줄인다: 적합도 '상' 이 아닌 카드의 이미지 글자 · 회사 표를 빼고,
    그래도 크면 '상' 이 아닌 공고는 한 줄로, 다음은 '상' 카드의 이미지 글자 · 회사 표도 빼고,
    마지막에는 '상' 도 앞쪽 몇 건만 카드로 둔다."""
    html = ""
    for slim, lines, top in ((0, False, None), (1, False, None), (1, True, None), (2, True, None),
                             (2, True, 20), (2, True, 5), (2, True, 0)):
        html = _render(d, slim, lines, top)
        if len(html.encode("utf-8")) <= CLIP_KB * 1024:
            break
    return html


def _render(d: Digest, slim: int, lines: bool = False, top: int | None = None) -> str:
    """top: 갈래 · 마감 임박마다 카드로 두는 '상' 공고 수 (None 이면 전부)."""
    parts: list[str] = []
    for site in d.failed_sites:
        name = SITE_NAMES.get(site, site)
        parts.append(_warning(f"⚠ {name} 수집 실패 — 사이트 구조가 바뀌었거나 접속이 막혔을 수 있습니다."))
    for what, n in d.failed_days.items():
        label, effect = FAILED_DAYS.get(what, (f"{SITE_NAMES.get(what, what)} 수집", "빠진 공고가 있을 수 있습니다"))
        parts.append(_warning(f"⚠ 지난 메일 뒤 {label} 실패 {n}일 — {effect}."))
    for site in d.detail_failed_sites:
        name = SITE_NAMES.get(site, site)
        parts.append(_warning(f"⚠ {name} 상세 페이지 읽기 실패 — 주소 · 요약 없이 지역 목록으로 걸렀습니다."))
    if d.commute_no_home:
        parts.append(_warning("⚠ 통근 계산 꺼짐 — 설정에 집 주소(home_address)가 없습니다."
                              " 오늘은 지역 목록으로 걸렀습니다."))
    if d.commute_failed:
        parts.append(_warning("⚠ 통근 시간 계산 실패 — 오늘은 지역 목록으로 걸렀습니다."))
    if d.ai is not None and d.ai.stopped is not None:
        parts.append(_warning("⚠ AI 요약 중단 — 일부 카드는 규칙 요약입니다."))
    elif d.ai is not None and d.ai.all_failed:
        parts.append(_warning("⚠ AI 요약 실패 — 오늘 찾은 공고는 규칙 요약입니다."))

    parts.append(_toc(d))
    seen: set[str] = set()  # 회사 표는 회사마다 처음 한 번만

    if d.closing:
        parts.append(_heading(f"마감 임박 새 공고 ({len(d.closing)}건)"))
        parts += [_line(c, d.today) if lines and (c.fit != "상" or (top is not None and i >= top))
                  else _closing_card(c, d.today, seen, slim) for i, c in enumerate(d.closing)]

    if d.new_total == 0:
        parts.append(f'<p style="font-size:15px;color:{C_SUB};margin:22px 0">새 공고가 없습니다.</p>')
    else:
        for name, jobs in d.new_by_track.items():
            if not jobs:
                continue
            parts.append(_heading(f"■ {name} ({len(jobs)}건)"))
            # AI 가 적합도를 매긴 날은 적합도로, 아니면 세부 묶음으로 나눈다 (digest 가 그 순서로 정렬해 둠)
            judged = any(j.fit for j in jobs)
            labels = [_fit_label(j.fit) if judged else j.group for j in jobs]
            current = None
            for i, (j, label) in enumerate(zip(jobs, labels)):
                if label and label != current:
                    parts.append(_subheading(f"▸ {label} ({labels.count(label)})"))
                current = label
                short = (top is not None and i >= top) if j.fit == "상" else (lines or i >= d.max_cards)
                parts.append(_line(j, d.today) if short else _job_card(j, d.today, seen, slim))

    if d.reminders:
        parts.append(_heading(f"다시 알림 · 곧 마감 ({len(d.reminders)}건)"))
        parts += [_line(c, d.today) for c in d.reminders]
        if d.reminders_more:
            parts.append(f'<p style="font-size:13px;color:{C_SUB}">외 {d.reminders_more}건은 줄였습니다.</p>')

    parts.append(
        f'<p style="font-size:12px;color:{C_SUB};margin-top:28px;line-height:1.5">'
        "출처: 사람인 · 잡코리아 검색 결과. 지원 전 원문 공고를 확인하세요.</p>"
    )
    body = "".join(parts)
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        f'<body style="margin:0;padding:0;background:#ffffff">'
        f'<div style="max-width:600px;margin:0 auto;padding:16px;font-family:-apple-system,'
        f"'Apple SD Gothic Neo','Malgun Gothic',sans-serif;color:{C_TEXT}\">"
        f'<div style="font-size:13px;color:{C_SUB}">Job-Catch · {escape(_day(d.today))}</div>'
        f"{body}</div></body></html>"
    )


def send(subject_text: str, html_body: str, env: Mapping[str, str], smtp_factory=smtplib.SMTP_SSL) -> None:
    for name in ("GMAIL_USER", "GMAIL_APP_PASSWORD", "MAIL_TO"):
        if not env.get(name):
            raise MailError(f"메일 설정 누락: {name}")
    msg = MIMEText(html_body, "html", "utf-8")
    msg["Subject"] = subject_text
    msg["From"] = env["GMAIL_USER"]
    msg["To"] = env["MAIL_TO"]
    with smtp_factory("smtp.gmail.com", 465) as smtp:
        smtp.login(env["GMAIL_USER"], env["GMAIL_APP_PASSWORD"])
        smtp.send_message(msg)
