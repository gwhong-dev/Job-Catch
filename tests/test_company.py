"""회사 자료 모으기 · 하 등급 빼기 · 메일 회사 표 / 이미지 글자 (2026-12-03)."""

import unittest
from datetime import date, timedelta

from jobcatch import company, jobkorea
from jobcatch.ai import AiResult
from jobcatch.config import Common, Config, Track
from jobcatch.digest import ClosingItem, Digest, build
from jobcatch.history import Entry
from jobcatch.mail import render_html
from jobcatch.models import Company, Detail, Job

TODAY = date(2026, 11, 23)

SARAMIN_JOB = """<html><body>
<dl><dt>홈페이지</dt><dd><a href="http://www.gana-example.co.kr">www.gana-example.co.kr</a></dd></dl>
<a href="/zf_user/company-info/view?csn=abc">기업정보</a>
</body></html>"""

SARAMIN_COMPANY = """<html><body><div>메뉴</div>
<div>업력</div><div>12년차</div><div>사업내용</div><div>반도체 장비 제조</div>
<div>복리후생</div><div>식대</div></body></html>"""

HOME = """<html><body><h1>가나 정밀</h1><p>우리는 장비를 만듭니다</p>
<a href="/about/ceo.html">회사소개</a><a href="/talent">인재상</a><a href="/news">소식</a>
<a href="https://other.example.com/about">남의 사이트</a><a href="#top">위로</a></body></html>"""


class Resp:
    def __init__(self, text, status=200, ctype="text/html; charset=utf-8"):
        self.status_code = status
        self.content = text.encode("utf-8")
        self.encoding = "utf-8"
        self.headers = {"Content-Type": ctype}

    def iter_content(self, size):
        for i in range(0, len(self.content), size):
            yield self.content[i:i + size]

    def close(self):
        pass


class FakeGet:
    def __init__(self, pages):
        self.pages = pages
        self.urls: list[str] = []

    def __call__(self, url, headers=None, timeout=None, params=None, stream=False):
        self.urls.append(url)
        if url not in self.pages:
            raise ConnectionError("없음")
        page = self.pages[url]
        return page if isinstance(page, Resp) else Resp(page)


def job(job_id="1", source="saramin", **kw) -> Job:
    base = dict(source=source, job_id=job_id, title=f"공고{job_id}(예시)", company="가나(예시)",
                url=f"https://example.com/{job_id}", deadline_text="", deadline=None, location="경기 성남시",
                career="신입", education="", employment="정규직", salary="", track="설계")
    base.update(kw)
    return Job(**base)


class ParseTest(unittest.TestCase):
    def test_normalize_homepage(self):
        self.assertEqual(company.normalize_homepage("www.a-example.co.kr"), "http://www.a-example.co.kr")
        self.assertEqual(company.normalize_homepage("https://www.saramin.co.kr/x"), "")
        self.assertEqual(company.normalize_homepage("https://blog.naver.com/a"), "")
        self.assertEqual(company.normalize_homepage("없음"), "")
        self.assertEqual(company.normalize_homepage(""), "")

    def test_saramin_job(self):
        home, info = company.parse_saramin_job(SARAMIN_JOB)
        self.assertEqual(home, "http://www.gana-example.co.kr")
        self.assertEqual(info, "https://www.saramin.co.kr/zf_user/company-info/view?csn=abc")

    def test_saramin_company_cuts_at_welfare(self):
        text, _ = company.parse_saramin_company(SARAMIN_COMPANY)
        self.assertIn("반도체 장비 제조", text)
        self.assertNotIn("메뉴", text)
        self.assertNotIn("식대", text)

    def test_subpage_links_same_site_only(self):
        links = company.subpage_links(HOME, "http://www.gana-example.co.kr/")
        self.assertEqual(links, ["http://www.gana-example.co.kr/about/ceo.html",
                                 "http://www.gana-example.co.kr/talent"])

    def test_jobkorea_detail_company_url(self):
        html = '<html><body><a href="/Recruit/Co_Read/C/gana">기업정보</a></body></html>'
        self.assertEqual(jobkorea.parse_detail(html, TODAY).company_url,
                         "https://www.jobkorea.co.kr/Recruit/Co_Read/C/gana")


class GatherTest(unittest.TestCase):
    def test_saramin_site_and_homepage(self):
        get = FakeGet({
            "https://www.saramin.co.kr/zf_user/jobs/view": SARAMIN_JOB,
            "https://www.saramin.co.kr/zf_user/company-info/view?csn=abc": SARAMIN_COMPANY,
            "http://www.gana-example.co.kr": HOME,
            "http://www.gana-example.co.kr/about/ceo.html": "<p>대표 인사말</p>",
            "http://www.gana-example.co.kr/talent": "<p>도전하는 사람</p>",
        })
        text, home = company.gather(job(), get=get, sleep=lambda s: None)
        self.assertEqual(home, "http://www.gana-example.co.kr")
        self.assertIn("[채용 사이트 기업정보]", text)
        self.assertIn("반도체 장비 제조", text)
        self.assertIn("[회사 홈페이지]", text)
        self.assertIn("도전하는 사람", text)
        self.assertLessEqual(len(text), company.MAX_TOTAL_CHARS)

    def test_everything_down_gives_empty(self):
        text, home = company.gather(job(), get=FakeGet({}), sleep=lambda s: None)
        self.assertEqual((text, home), ("", ""))

    def test_pdf_subpage_skipped_and_big_page_capped(self):
        get = FakeGet({
            "http://www.gana-example.co.kr": HOME,
            "http://www.gana-example.co.kr/about/ceo.html": Resp("%PDF", ctype="application/pdf"),
            "http://www.gana-example.co.kr/talent": "<p>" + "가" * 2_000_000 + "</p>",
        })
        text = company.homepage_text("http://www.gana-example.co.kr", get, lambda s: None)
        self.assertNotIn("%PDF", text)
        self.assertIn("우리는 장비를 만듭니다", text)

    def test_jobkorea_without_company_url_fetches_nothing(self):
        get = FakeGet({})
        self.assertEqual(company.gather(job(source="jobkorea"), get=get, sleep=lambda s: None), ("", ""))
        self.assertEqual(get.urls, [])


# ---- 하 등급 빼기 ----
def config() -> Config:
    return Config(common=Common(), max_cards_per_track=10,
                  tracks=[Track(name="설계", sites=["saramin"], keywords=["설계"], career=["신입"], fit="기준")])


class FitAi:
    """본문 끝 숫자 공고는 정한 적합도로."""

    def __init__(self, fits):
        self.fits = fits

    def analyze(self, body, images, fit_rule, time_left=None, company_text=""):
        job_id = body.rsplit("본문", 1)[-1]
        return AiResult("요약", "", self.fits[job_id], "이유")


def details(job_id, today):
    return Detail(address="a", body=f"본문{job_id}")


class DropLowTest(unittest.TestCase):
    def build(self, jobs, fits, entries=None):
        from jobcatch.digest import Collected
        return build(Collected(jobs=jobs, failed_sites=[], counts={}), config(), entries or {}, TODAY,
                     details={"saramin": details}, sleep=lambda s: None, ai=FitAi(fits))

    def test_low_removed_from_cards_but_kept_in_history(self):
        jobs = [job("1"), job("2"), job("3", deadline=TODAY + timedelta(days=2))]
        d, kept = self.build(jobs, {"1": "상", "2": "하", "3": "하"})
        self.assertEqual([j.job_id for j in d.new_by_track["설계"]], ["1"])
        self.assertEqual(d.closing, [])
        self.assertEqual((d.new_total, d.dropped_low), (1, 2))
        self.assertEqual(sorted(j.job_id for j in kept), ["1", "2", "3"])  # 내일 다시 오지 않게

    def test_low_reminder_skipped(self):
        OLD = TODAY - timedelta(days=5)
        entries = {"saramin:9": Entry("옛 공고", "c", "u", "saramin", "설계", TODAY + timedelta(days=3), OLD,
                                      fit="하"),
                   "saramin:8": Entry("옛 공고2", "c", "u", "saramin", "설계", TODAY + timedelta(days=3), OLD,
                                      fit="상")}
        d, _ = self.build([], {}, entries)
        self.assertEqual([c.title for c in d.reminders], ["옛 공고2"])


# ---- 메일 ----
def digest(jobs, closing=None) -> Digest:
    return Digest(today=TODAY, new_by_track={"설계": jobs}, closing=closing or [],
                  failed_sites=[], new_total=len(jobs), dropped_low=2)


class MailTest(unittest.TestCase):
    def test_company_table_once_per_company(self):
        info = Company("장비 <회사>", "반도체", "", "도전")
        a, b = job("1"), job("2")
        for j in (a, b):
            j.company_info, j.homepage = info, "http://www.gana-example.co.kr"
        html = render_html(digest([a, b]))
        self.assertEqual(html.count("🏢 회사 정보</div>"), 1)
        self.assertIn("위 같은 회사 카드 참고", html)
        self.assertIn("장비 &lt;회사&gt;", html)
        self.assertIn("인재상", html)
        self.assertNotIn(">제품<", html)  # 빈 칸은 줄을 만들지 않음
        self.assertIn('href="http://www.gana-example.co.kr"', html)

    def test_closing_card_shows_company_first(self):
        info = Company("소개", "", "", "")
        c = ClosingItem("c", "가나(예시)", "u", "saramin", "설계", TODAY + timedelta(days=1),
                        company_info=info, image_text="- 마감")
        j = job("1")
        j.company_info = info
        html = render_html(digest([j], [c]))
        self.assertEqual(html.count("🏢 회사 정보</div>"), 1)
        self.assertIn("🖼 이미지 공고 글자", html)

    def test_image_text_escaped_with_breaks(self):
        j = job("1")
        j.image_text = "[주요업무]\n- <설계>"
        html = render_html(digest([j]))
        self.assertIn("[주요업무]<br>- &lt;설계&gt;", html)

    def test_toc_mentions_dropped(self):
        self.assertIn("적합도 하 2건은 뺐습니다", render_html(digest([job("1")])))


if __name__ == "__main__":
    unittest.main()
