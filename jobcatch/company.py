"""회사 자료 모으기: 채용 사이트의 기업정보 페이지 + 회사 홈페이지 글자.

AI 가 이 글자로 회사소개 · 사업 · 제품 · 인재상을 정리한다 (ai.py).
- 사람인: 공고 페이지(/zf_user/jobs/view)의 기업정보 칸에서 홈페이지 · 기업정보 페이지(csn) 주소를 읽고,
  기업정보 페이지에서 업종 · 사업내용 · 기업소개 · 비전 글자를 가져온다.
- 잡코리아: 상세 조회 때 읽어 둔 기업정보 페이지(Co_Read)에서 기업 상세 정보 · 기업소개 · 사업내용 글자와 홈페이지.
- 홈페이지: 첫 화면 + 같은 사이트 안의 회사소개 · 인재상 · 사업 · 제품 쪽 페이지 몇 장.

어느 단계가 실패해도 모은 만큼만 돌려준다 (회사 정보가 없어도 공고 카드는 나간다).
공개 실행 로그에는 회사 이름 · 주소를 찍지 않는다.
"""

from __future__ import annotations

import time
from typing import Callable
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .models import Job
from .saramin import USER_AGENT
from .summary import page_text

SARAMIN = "https://www.saramin.co.kr"
SITE_TIMEOUT = 20
HOME_TIMEOUT = 8  # 회사 홈페이지는 느리거나 죽어 있기도 해서 짧게
MAX_HOME_BYTES = 2_000_000
SITE_CHARS = 4_000
HOME_CHARS = 2_500
MAX_SUBPAGES = 2
MAX_TOTAL_CHARS = 9_000
# 홈페이지 안에서 더 읽을 페이지: 링크 글자나 주소에 이 말이 있으면
SUBPAGE_WORDS = ["인재상", "회사소개", "기업소개", "회사 소개", "about", "company", "사업", "business",
                 "제품", "product", "비전", "vision", "인재", "talent", "recruit", "채용", "ceo", "인사말"]
# 홈페이지로 보지 않을 곳 (채용 사이트 · SNS · 블로그)
NOT_HOMEPAGE = ("saramin.co.kr", "jobkorea.co.kr", "blog.naver.com", "facebook.com", "instagram.com",
                "youtube.com", "linkedin.com", "twitter.com", "x.com", "naver.me")

Getter = Callable[..., requests.Response]


def _between(text: str, starts: list[str], ends: list[str], limit: int) -> str:
    """starts 중 먼저 나오는 말부터 그 뒤 ends 중 먼저 나오는 말 전까지. 못 찾으면 앞부분."""
    found = [i for i in (text.find(w) for w in starts) if i >= 0]
    start = min(found) if found else 0
    stops = [i for i in (text.find(w, start + 1) for w in ends) if i > start]
    end = min(stops) if stops else len(text)
    return text[start:end][:limit]


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def normalize_homepage(url: str) -> str:
    """"www.x.co.kr" → "http://www.x.co.kr". 채용 사이트 · SNS 는 빈 값."""
    url = url.strip()
    if not url:
        return ""
    if not url.lower().startswith(("http://", "https://")):
        url = "http://" + url
    host = _host(url)
    if not host or "." not in host or any(host == h or host.endswith("." + h) for h in NOT_HOMEPAGE):
        return ""
    return url


def _label_value(lines: list[str], label: str) -> str:
    """"홈페이지" 다음 줄 값 (기업정보 페이지는 이름 · 값이 줄로 번갈아 나온다)."""
    for i, line in enumerate(lines[:-1]):
        if line == label:
            return lines[i + 1]
    return ""


def parse_saramin_job(html: str) -> tuple[str, str]:
    """사람인 공고 페이지 → (홈페이지, 기업정보 페이지 주소)."""
    soup = BeautifulSoup(html, "html.parser")
    homepage = ""
    for dt in soup.find_all("dt"):
        if dt.get_text(strip=True) == "홈페이지":
            dd = dt.find_next_sibling("dd")
            a = dd.find("a", href=True) if dd else None
            homepage = a["href"] if a else (dd.get_text(strip=True) if dd else "")
            break
    info = ""
    a = soup.select_one('a[href*="/zf_user/company-info/view"]')
    if a:
        info = urljoin(SARAMIN, a["href"])
    return normalize_homepage(homepage), info


def parse_saramin_company(html: str) -> tuple[str, str]:
    """사람인 기업정보 페이지 → (회사 글자, 홈페이지)."""
    text = page_text(html)
    homepage = _label_value(text.split("\n"), "홈페이지")
    body = _between(text, ["업력", "기업형태"], ["우리는 직원의 복리후생", "복리후생", "본 기업정보는"], SITE_CHARS)
    return body, normalize_homepage(homepage)


def parse_jobkorea_company(html: str) -> tuple[str, str]:
    """잡코리아 기업정보 페이지(Co_Read) → (회사 글자, 홈페이지)."""
    text = page_text(html)
    homepage = _label_value(text.split("\n"), "홈페이지")
    body = _between(text, ["기업 상세 정보", "기업정보"], ["복리후생", "기업위치", "잡코리아 기업정보와"], SITE_CHARS)
    return body.replace("\n더보기", ""), normalize_homepage(homepage)


def subpage_links(html: str, base: str) -> list[str]:
    """같은 사이트 안의 회사소개 · 인재상 · 사업 · 제품 쪽 링크 (앞에서부터, 중복 제외)."""
    host = _host(base)
    out: list[str] = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        url = urljoin(base, href).split("#", 1)[0]
        if _host(url) != host or url.rstrip("/") == base.rstrip("/"):
            continue
        hay = (a.get_text(" ", strip=True) + " " + href).lower()
        if any(w in hay for w in SUBPAGE_WORDS) and url not in out:
            out.append(url)
    return out


def _read_capped(resp) -> bytes:
    """본문을 MAX_HOME_BYTES 까지만 읽는다 (큰 파일을 끝까지 받지 않도록 stream 으로)."""
    chunks, size = [], 0
    for chunk in resp.iter_content(64 * 1024):
        chunks.append(chunk)
        size += len(chunk)
        if size >= MAX_HOME_BYTES:
            break
    resp.close()
    return b"".join(chunks)[:MAX_HOME_BYTES]


def _fetch(get: Getter, url: str, timeout: float, **kw) -> str:
    resp = get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, stream=True, **kw)
    if resp.status_code != 200:
        resp.close()
        raise RuntimeError(f"HTTP {resp.status_code}")
    ctype = (resp.headers.get("Content-Type") or "").lower()
    if ctype and "html" not in ctype and not ctype.startswith("text/"):
        resp.close()  # 회사소개서 PDF · 이미지 같은 것은 읽지 않는다
        raise RuntimeError("HTML 아님")
    data = _read_capped(resp)
    # 국내 회사 홈페이지는 EUC-KR 도 많다: 헤더 인코딩이 없으면 자른 데이터로 짐작한다
    enc = resp.encoding if resp.encoding and resp.encoding.lower() != "iso-8859-1" else None
    if not enc:
        try:
            from charset_normalizer import from_bytes
            best = from_bytes(data[:200_000]).best()
            enc = best.encoding if best else None
        except Exception:
            enc = None
    try:
        return data.decode(enc or "utf-8", errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


def homepage_text(url: str, get: Getter = requests.get, sleep: Callable[[float], None] = time.sleep) -> str:
    """홈페이지 첫 화면 + 회사소개 · 인재상 쪽 페이지 MAX_SUBPAGES 장의 글자."""
    try:
        html = _fetch(get, url, HOME_TIMEOUT)
    except Exception:
        return ""
    parts = [page_text(html)[:HOME_CHARS]]
    for sub in subpage_links(html, url)[:MAX_SUBPAGES]:
        sleep(0.5)
        try:
            parts.append(page_text(_fetch(get, sub, HOME_TIMEOUT))[:HOME_CHARS])
        except Exception:
            continue
    return "\n\n".join(p for p in parts if p.strip())


def gather(job: Job, get: Getter = requests.get, sleep: Callable[[float], None] = time.sleep) -> tuple[str, str]:
    """(AI 에 보낼 회사 자료 글자, 홈페이지 주소). 못 모으면 빈 값."""
    site_text, homepage = "", ""
    try:
        if job.source == "saramin":
            homepage, info = parse_saramin_job(
                _fetch(get, f"{SARAMIN}/zf_user/jobs/view", SITE_TIMEOUT, params={"rec_idx": job.job_id}))
            if info:
                sleep(1)
                site_text, home2 = parse_saramin_company(_fetch(get, info, SITE_TIMEOUT))
                homepage = homepage or home2
        elif job.source == "jobkorea" and job.company_url:
            site_text, homepage = parse_jobkorea_company(_fetch(get, job.company_url, SITE_TIMEOUT))
    except Exception:
        pass
    home_text = homepage_text(homepage, get, sleep) if homepage else ""
    parts = []
    if site_text.strip():
        parts.append("[채용 사이트 기업정보]\n" + site_text)
    if home_text.strip():
        parts.append("[회사 홈페이지]\n" + home_text)
    return "\n\n".join(parts)[:MAX_TOTAL_CHARS], homepage
