import unittest
from datetime import date, timedelta

from jobcatch.ai import AiResult
from jobcatch.commute import KakaoUnavailable
from jobcatch.config import Common, Config, Track
from jobcatch.digest import build, collect
from jobcatch.history import Entry
from jobcatch.models import Detail, Job

TODAY = date(2026, 11, 22)
NO_SLEEP = lambda s: None  # noqa: E731


def job(job_id: str, source: str = "saramin", **kw) -> Job:
    base = dict(
        source=source, job_id=job_id, title=f"설계 공고{job_id}(예시)", company="가나(예시)",
        url=f"u{job_id}", deadline_text="", deadline=None, location="경기 성남시 분당구",
        career="신입", education="학력무관", employment="정규직", salary="",
    )
    base.update(kw)
    return Job(**base)


def config(**common) -> Config:
    c = dict(education="초대졸", allow_locations=["경기 성남시", "서울 금천구"])
    c.update(common)
    return Config(
        common=Common(**c),
        tracks=[
            Track(name="설계", sites=["saramin"], keywords=["기구설계"], career=["신입", "경력"]),
            Track(name="개발", sites=["jobkorea"], keywords=["백엔드"], career=["신입"]),
        ],
        max_cards_per_track=30,
    )


def collected(*jobs: Job, failed=None):
    from jobcatch.digest import Collected

    for j in jobs:
        j.track = j.track or "설계"
    return Collected(jobs=list(jobs), failed_sites=failed or [], counts={})


class FakeKakao:
    def __init__(self, minutes: dict[str, int | None] | None = None, fail_geocode=False):
        self.minutes = minutes or {}
        self.fail_geocode = fail_geocode

    def geocode(self, addr):
        if self.fail_geocode:
            raise KakaoUnavailable("쿼터")
        return (127.0, 37.0) if addr else None

    def transit_minutes(self, src, dst):
        return self.minutes.get(dst)


class CountingDetails:
    def __init__(self, coords: dict[str, tuple[float, float]] | None = None):
        self.calls: list[str] = []
        self.coords = coords or {}

    def __call__(self, job_id, today):
        self.calls.append(job_id)
        return Detail(address=f"주소{job_id}", coords=self.coords.get(job_id, (1.0, float(job_id))))


class CollectTest(unittest.TestCase):
    def test_marks_failed_site(self):
        def boom(*a):
            raise RuntimeError("잡코리아 응답 403")

        c = collect(config(), TODAY, {"saramin": lambda *a: [job("1")], "jobkorea": boom}, NO_SLEEP)
        self.assertEqual(c.failed_sites, ["jobkorea"])
        self.assertEqual([j.key for j in c.jobs], ["saramin:1"])
        self.assertEqual(c.jobs[0].track, "설계")

    def test_retries_flaky_search(self):
        # 2026-12-01: GitHub 서버에서 사람인 검색어 하나가 한 번 실패해 그 검색어 결과(80건)를 통째로 잃음
        calls = []

        def flaky(*a):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("사람인 응답 302 (page 2)")
            return [job("1")]

        slept = []
        c = collect(config(), TODAY, {"saramin": flaky, "jobkorea": lambda *a: [job("2", "jobkorea")]},
                    slept.append)
        self.assertEqual(c.failed_sites, [])
        self.assertEqual(c.counts["saramin"], 1)
        self.assertEqual(c.errors, [])
        self.assertIn(30.0, slept)  # 다시 하기 전 넉넉히 쉰다

    def test_gives_up_after_retries_and_keeps_reason(self):
        calls = []

        def down(*a):
            calls.append(1)
            raise RuntimeError("사람인 응답 403 (page 1)")

        c = collect(config(), TODAY, {"saramin": down, "jobkorea": lambda *a: [job("2", "jobkorea")]},
                    NO_SLEEP)
        self.assertEqual(len(calls), 3)
        self.assertEqual(c.failed_sites, ["saramin"])
        self.assertEqual(c.errors, ["사람인 응답 403 (page 1)"])

    def test_blocked_site_not_retried_again(self):
        # 사이트가 통째로 막힌 날 검색어마다 90초씩 쉬면 45분 제한을 넘길 수 있다
        calls = []
        cfg = config()
        cfg.tracks[0].keywords = ["a", "b", "c"]

        def down(*a):
            calls.append(1)
            raise RuntimeError("사람인 응답 403 (page 1)")

        collect(cfg, TODAY, {"saramin": down, "jobkorea": lambda *a: [job("2", "jobkorea")]}, NO_SLEEP)
        self.assertEqual(len(calls), 3 + 1 + 1)

    def test_error_reason_hides_url(self):
        # requests 오류 메시지에는 검색어가 든 주소가 들어 있어 공개 로그에 남기면 안 된다
        def down(*a):
            raise ConnectionError("https://example.com/?searchword=비밀키워드")

        c = collect(config(), TODAY, {"saramin": down, "jobkorea": lambda *a: [job("2", "jobkorea")]},
                    NO_SLEEP)
        self.assertEqual(c.errors, ["ConnectionError"])

    def test_zero_is_failure(self):
        c = collect(config(), TODAY, {"saramin": lambda *a: [job("1")], "jobkorea": lambda *a: []}, NO_SLEEP)
        self.assertIn("jobkorea", c.failed_sites)
        self.assertNotIn("saramin", c.failed_sites)

    def test_dedupes_across_tracks(self):
        cfg = config()
        cfg.tracks[1].sites = ["saramin"]
        c = collect(cfg, TODAY, {"saramin": lambda *a: [job("1")]}, NO_SLEEP)
        self.assertEqual(len(c.jobs), 1)
        self.assertEqual(c.jobs[0].track, "설계")

    def test_sleeps_between_calls(self):
        slept = []
        cfg = config()
        cfg.tracks[0].keywords = ["a", "b"]
        collect(cfg, TODAY, {"saramin": lambda *a: [], "jobkorea": lambda *a: []}, slept.append)
        self.assertEqual(slept, [2.0, 2.0])  # 호출 3번 → 사이 2번


class BuildTest(unittest.TestCase):
    def test_new_vs_seen(self):
        entries = {"saramin:1": Entry("t", "c", "u", "saramin", "설계", None, TODAY)}
        d, new = build(collected(job("1"), job("2")), config(), entries, TODAY)
        self.assertEqual([j.key for j in new], ["saramin:2"])
        self.assertEqual([j.job_id for j in d.new_by_track["설계"]], ["2"])
        self.assertEqual(list(d.new_by_track), ["설계", "개발"])

    def test_reminders_only_near_deadline_and_worth_it(self):
        def e(title, left, age=5, **kw):
            return Entry(title, "c", "u", "saramin", "설계", TODAY + timedelta(days=left),
                         TODAY - timedelta(days=age), **kw)

        entries = {str(i): x for i, x in enumerate([
            e("상 D-3", 3, fit="상"), e("상 D-1", 1, fit="상"), e("미판정 D-1", 1),
            e("상 D-2", 2, fit="상"), e("상 D-7", 7, fit="상"), e("상 D-day", 0, fit="상"),
            e("중 D-3", 3, fit="중"), e("하 D-3", 3, fit="하"), e("어제 보냄", 3, age=1, fit="상"),
        ])}
        d, _ = build(collected(), config(), entries, TODAY)
        self.assertEqual([c.title for c in d.reminders], ["상 D-1", "상 D-2", "상 D-3", "상 D-7", "미판정 D-1"])
        self.assertEqual(d.closing, [])

    def test_reminders_capped(self):
        entries = {str(i): Entry(f"t{i}", "c", "u", "saramin", "설계", TODAY + timedelta(days=1),
                                 TODAY - timedelta(days=9)) for i in range(13)}
        d, _ = build(collected(), config(), entries, TODAY)
        self.assertEqual((len(d.reminders), d.reminders_more), (10, 3))

    def test_duplicate_posting_dropped(self):
        a = job("1", title="[신입] AI 품질 평가")
        b = job("2", title="AI 품질평가")
        c = job("3", title="품질 평가 AI (신입)")
        other_place = job("4", title="[신입] AI 품질 평가", location="서울 금천구")
        d, new = build(collected(a, b, c, other_place), config(), {}, TODAY)
        self.assertEqual([j.job_id for j in new], ["1", "2", "4"])
        self.assertEqual(d.duplicates, 1)

    def test_duplicate_of_sent_posting(self):
        def entry(**kw):
            return {"saramin:9": Entry("설계 공고1(예시)", "가나(예시)", "u", "saramin", "설계", kw.pop("deadline", None),
                                       TODAY - timedelta(days=9), location="경기 성남시 분당구", **kw)}

        self.assertEqual(build(collected(job("1")), config(), entry(), TODAY)[1], [])
        # 마감 뒤 다시 올라온 공고, 제외 기록과만 같은 공고는 새 공고
        past = entry(deadline=TODAY - timedelta(days=1))
        self.assertEqual(len(build(collected(job("1")), config(), past, TODAY)[1]), 1)
        self.assertEqual(len(build(collected(job("1")), config(), entry(excluded=True), TODAY)[1]), 1)

    def test_closing_not_duplicated(self):
        d, new = build(collected(job("1", deadline=TODAY + timedelta(days=2))), config(), {}, TODAY)
        self.assertEqual([c.url for c in d.closing], ["u1"])
        self.assertEqual(d.new_by_track["설계"], [])
        self.assertEqual(d.new_total, 1)
        self.assertEqual(len(new), 1)

    def test_cap(self):
        cfg = config()
        cfg.max_cards_per_track = 2
        d, new = build(collected(*[job(str(i)) for i in range(5)]), cfg, {}, TODAY)
        self.assertEqual((len(d.new_by_track["설계"]), d.max_cards), (5, 2))  # 넘친 3건은 메일에서 한 줄
        self.assertEqual(len(new), 5)

    def test_held_merged_with_new(self):
        held = [job("1", track="설계", fit="상"), job("2", track="설계", fit="하"),
                job("3", track="설계", deadline=TODAY - timedelta(days=1)), job("4", track="없어진 갈래")]
        again, repost, fresh = job("1"), job("9", title="설계 공고1(예시)"), job("5")
        d, waiting = build(collected(again, repost, fresh), config(), {}, TODAY, held=held)
        self.assertEqual([j.job_id for j in d.new_by_track["설계"]], ["1", "5"])
        self.assertEqual((d.duplicates, d.dropped_low, d.missed, d.fresh_total), (1, 1, 1, 1))
        self.assertEqual([j.job_id for j in waiting], ["1", "2", "5"])

    def test_collect_only_skips_reminders_and_jobs_closing_before_mail(self):
        mail_day = TODAY + timedelta(days=4)
        entries = {"saramin:8": Entry("t", "c", "u", "saramin", "설계", TODAY + timedelta(days=3),
                                      TODAY - timedelta(days=9), fit="상")}
        jobs = [job("1", deadline=mail_day - timedelta(days=1)), job("2", deadline=mail_day)]
        d, waiting = build(collected(*jobs), config(), entries, TODAY, mail_day=mail_day)
        self.assertEqual(d.reminders, [])
        self.assertEqual([j.job_id for j in waiting], ["2"])
        self.assertEqual((d.missed, [j.job_id for j in d.excluded_after_lookup]), (1, ["1"]))

    def test_excluded_and_flagged(self):
        d, new = build(collected(job("1", location="부산 중구"), job("2", location="서울")), config(), {}, TODAY)
        self.assertEqual([j.job_id for j in new], ["2"])
        self.assertEqual(new[0].flags, ["지역 확인"])

    def test_failed_sites_passed_through(self):
        d, _ = build(collected(failed=["jobkorea"]), config(), {}, TODAY)
        self.assertEqual(d.failed_sites, ["jobkorea"])


class CommuteTest(unittest.TestCase):
    def cfg(self, **kw):
        return config(home_address="서울 중구 세종대로 110", **kw)

    def test_commute_overrides_region(self):
        near = job("1", location="경기 안산시 단원구")   # 지역 목록 밖
        far = job("2", location="경기 성남시 수정구")     # 지역 목록 안
        kakao = FakeKakao({(1.0, 1.0): 50, (1.0, 2.0): 90})
        d, new = build(collected(near, far), self.cfg(), {}, TODAY,
                       details={"saramin": CountingDetails()}, kakao=kakao, sleep=NO_SLEEP)
        self.assertEqual([j.job_id for j in new], ["1"])
        self.assertEqual(new[0].commute_min, 50)
        self.assertFalse(d.commute_failed)

    def test_group_sorted_by_commute(self):
        kakao = FakeKakao({(1.0, 1.0): 50, (1.0, 2.0): 30})
        jobs = [job("1"), job("2"), job("3", location="서울 금천구")]
        details = {"saramin": lambda i, t: Detail(address=f"주소{i}", coords=(1.0, float(i)))}
        d, _ = build(collected(*jobs), self.cfg(), {}, TODAY, details=details, kakao=kakao, sleep=NO_SLEEP)
        self.assertEqual([j.job_id for j in d.new_by_track["설계"]], ["2", "1", "3"])  # 30분, 50분, 모름

    def test_commute_soft_limit_flags(self):
        kakao = FakeKakao({(1.0, 1.0): 70})
        _, new = build(collected(job("1")), self.cfg(), {}, TODAY,
                       details={"saramin": CountingDetails()}, kakao=kakao, sleep=NO_SLEEP)
        self.assertEqual(new[0].flags, ["통근 확인"])

    def test_province_prefilter(self):
        details = CountingDetails()
        _, new = build(collected(job("1", location="부산 중구")), self.cfg(), {}, TODAY,
                       details={"saramin": details}, kakao=FakeKakao(), sleep=NO_SLEEP)
        self.assertEqual(new, [])
        self.assertEqual(details.calls, [])

    def test_lookup_cap_defers(self):
        details = CountingDetails()
        d, new = build(collected(job("1"), job("2"), job("3")), self.cfg(max_detail_lookups=1), {}, TODAY,
                       details={"saramin": details}, kakao=FakeKakao({(1.0, 1.0): 30}), sleep=NO_SLEEP)
        self.assertEqual(details.calls, ["1"])
        self.assertEqual([j.job_id for j in new], ["1"])
        self.assertEqual(d.deferred, 2)

    def test_capped_closing_still_sent(self):
        a = job("1", deadline=TODAY + timedelta(days=3))
        b = job("2", deadline=TODAY + timedelta(days=4))
        d, new = build(collected(a, b), self.cfg(max_detail_lookups=1), {}, TODAY,
                       details={"saramin": CountingDetails()}, kakao=FakeKakao({(1.0, 1.0): 30}), sleep=NO_SLEEP)
        self.assertEqual([(j.job_id, j.commute_min) for j in new], [("1", 30), ("2", None)])  # 2 는 지역 판정
        self.assertEqual(d.deferred, 0)

    def test_closing_first_then_defer(self):
        soon = job("2", deadline=TODAY + timedelta(days=3))
        d, new = build(collected(job("1"), soon), self.cfg(max_detail_lookups=1), {}, TODAY,
                       details={"saramin": CountingDetails()}, kakao=FakeKakao({(1.0, 2.0): 30}), sleep=NO_SLEEP)
        self.assertEqual([j.job_id for j in new], ["2"])
        self.assertEqual(d.deferred, 1)

    def test_closing_looked_up_first(self):
        details = CountingDetails()
        soon = job("9", deadline=TODAY + timedelta(days=2))
        build(collected(job("1"), job("2"), soon), self.cfg(max_detail_lookups=1), {}, TODAY,
              details={"saramin": details}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertEqual(details.calls, ["9"])

    def test_unknown_deadline_capped_is_deferred(self):
        a = job("1", source="jobkorea", track="개발")
        b = job("2", source="jobkorea", track="개발")
        d, new = build(collected(a, b), self.cfg(max_detail_lookups=1), {}, TODAY,
                       details={"jobkorea": CountingDetails()}, kakao=FakeKakao({(1.0, 1.0): 30}),
                       sleep=NO_SLEEP)
        self.assertEqual([j.job_id for j in new], ["1"])
        self.assertEqual(d.deferred, 1)

    def test_tracks_take_turns(self):
        details = CountingDetails()
        jobs = [job("1"), job("2"), job("3"), job("4", track="개발"), job("5", track="개발")]
        build(collected(*jobs), self.cfg(max_detail_lookups=2), {}, TODAY,
              details={"saramin": details}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertEqual(details.calls, ["1", "4"])

    def test_tracks_take_turns_among_real_candidates(self):
        seen = {f"saramin:{i}": Entry("t", "c", "u", "saramin", "설계", None, TODAY - timedelta(days=1))
                for i in range(1, 21)}
        jobs = [job(str(i)) for i in range(1, 26)] + [job(str(i), track="개발") for i in range(101, 126)]
        details = CountingDetails()
        build(collected(*jobs), self.cfg(max_detail_lookups=4), seen, TODAY,
              details={"saramin": details}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertEqual(details.calls, ["21", "101", "22", "102"])

    def test_analysis_counts(self):
        bodies = {"1": "주요업무\n- 지그 설계(예시)\n자격요건\n- Creo 3년 이상", "2": "이미지 공고", "3": ""}

        def details(job_id, today):
            return Detail(address="a", body=bodies[job_id])

        d, _ = build(collected(job("1"), job("2"), job("3")), self.cfg(), {}, TODAY,
                     details={"saramin": details}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertEqual((d.detail_read, d.with_body, d.with_summary, d.with_required), (3, 2, 1, 1))

    def test_time_guard_defers(self):
        details = CountingDetails()
        d, new = build(collected(job("1"), job("2")), self.cfg(), {}, TODAY,
                       details={"saramin": details}, kakao=FakeKakao({(1.0, 1.0): 30}), sleep=NO_SLEEP,
                       clock=lambda: 901 if details.calls else 0)
        self.assertEqual(details.calls, ["1"])
        self.assertEqual(d.deferred, 1)

    def test_reminder_card_filled_and_commute_recomputed(self):
        e = Entry("t", "c", "u", "saramin", "설계", TODAY + timedelta(days=3), TODAY - timedelta(days=5),
                  address="서울 중구 세종대로 110", location="서울 중구", summary="지그 설계",
                  required="Creo 3년", tags=["Creo"], flags=["학력 확인"])
        kakao = FakeKakao({(127.0, 37.0): 45})
        d, _ = build(collected(), self.cfg(), {"saramin:1": e}, TODAY, details={}, kakao=kakao, sleep=NO_SLEEP)
        c = d.reminders[0]
        self.assertEqual((c.address, c.location, c.summary, c.required, c.tags, c.flags, c.commute_min),
                         ("서울 중구 세종대로 110", "서울 중구", "지그 설계", "Creo 3년", ["Creo"], ["학력 확인"], 45))

    def test_reminder_without_address_has_no_commute(self):
        e = Entry("t", "c", "u", "saramin", "설계", TODAY + timedelta(days=3), TODAY - timedelta(days=5),
                  location="서울 중구")
        d, _ = build(collected(), self.cfg(), {"saramin:1": e}, TODAY, details={},
                     kakao=FakeKakao({(127.0, 37.0): 45}), sleep=NO_SLEEP)
        self.assertIsNone(d.reminders[0].commute_min)

    def test_detail_failures_warned(self):
        def boom(job_id, today):
            raise RuntimeError("403")

        d, new = build(collected(job("1"), job("2"), job("3")), self.cfg(), {}, TODAY,
                       details={"saramin": boom}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertEqual(len(new), 3)  # 실패해도 지역 목록으로 실림
        self.assertEqual(d.detail_failed, 3)
        self.assertEqual(d.detail_failed_sites, ["saramin"])

    def test_few_failures_not_warned(self):
        def flaky(job_id, today):
            if job_id == "1":
                raise RuntimeError("timeout")
            return Detail(address="a", coords=(1.0, 1.0))

        d, _ = build(collected(job("1"), job("2"), job("3")), self.cfg(), {}, TODAY,
                     details={"saramin": flaky}, kakao=FakeKakao({(1.0, 1.0): 30}), sleep=NO_SLEEP)
        self.assertEqual((d.detail_read, d.detail_failed, d.detail_failed_sites), (2, 1, []))

    def test_empty_detail_counts_as_failure(self):
        d, _ = build(collected(job("1"), job("2"), job("3")), self.cfg(), {}, TODAY,
                     details={"saramin": lambda i, t: Detail()}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertEqual((d.detail_read, d.detail_failed, d.detail_failed_sites), (0, 3, ["saramin"]))

    def test_no_kakao_cap_defers(self):
        d, new = build(collected(job("1"), job("2")), config(max_detail_lookups=1), {}, TODAY,
                       details={"saramin": CountingDetails()}, kakao=None, sleep=NO_SLEEP)
        self.assertEqual([j.job_id for j in new], ["1"])
        self.assertEqual(d.deferred, 1)

    def test_no_route_falls_back_to_region(self):
        _, new = build(collected(job("1", location="경기 안산시")), self.cfg(), {}, TODAY,
                       details={"saramin": CountingDetails()}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertEqual(new, [])  # 경로 없음 → 지역 목록 → 안산은 목록 밖

    def test_kakao_unavailable_falls_back(self):
        d, new = build(collected(job("1")), self.cfg(), {}, TODAY,
                       details={"saramin": CountingDetails()}, kakao=FakeKakao(fail_geocode=True),
                       sleep=NO_SLEEP)
        self.assertTrue(d.commute_failed)
        self.assertEqual([j.job_id for j in new], ["1"])

    def test_kakao_key_without_home_warns(self):
        # 키는 있는데 집 주소가 비면 통근 계산이 조용히 꺼지지 않게 표시
        d, _ = build(collected(job("1")), config(), {}, TODAY,
                     details={"saramin": CountingDetails()}, kakao=FakeKakao(), sleep=NO_SLEEP)
        self.assertTrue(d.commute_no_home)
        self.assertFalse(d.commute_failed)

    def test_blank_home_counts_as_missing(self):
        d, _ = build(collected(job("1")), config(home_address="   "), {}, TODAY,
                     details={"saramin": CountingDetails()}, kakao=FakeKakao(), sleep=NO_SLEEP)
        self.assertTrue(d.commute_no_home)

    def test_no_kakao_no_home_is_quiet(self):
        d, _ = build(collected(job("1")), config(), {}, TODAY,
                     details={"saramin": CountingDetails()}, kakao=None, sleep=NO_SLEEP)
        self.assertFalse(d.commute_no_home)

    def test_home_set_no_warning(self):
        d, _ = build(collected(job("1")), self.cfg(), {}, TODAY,
                     details={"saramin": CountingDetails()}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertFalse(d.commute_no_home)

    def test_detail_fills_jobkorea_fields(self):
        def details(job_id, today):
            return Detail(address="a", deadline=TODAY + timedelta(days=20), education="대졸이상",
                          coords=(1.0, 1.0))

        j = job("1", source="jobkorea", education="", track="개발")
        _, new = build(collected(j), self.cfg(), {}, TODAY, details={"jobkorea": details},
                       kakao=FakeKakao({(1.0, 1.0): 40}), sleep=NO_SLEEP)
        self.assertEqual(new, [])  # 상세에서 '대졸이상' → 초대졸은 제외

    def test_detail_without_kakao_fills_education(self):
        calls = []

        def details(job_id, today):
            calls.append(job_id)
            return Detail(address="a", education="대졸이상" if job_id == "1" else "초대졸이상")

        a = job("1", source="jobkorea", education="", track="개발")
        b = job("2", source="jobkorea", education="", track="개발")
        far = job("3", source="jobkorea", education="", track="개발", location="부산 중구")
        _, new = build(collected(a, b, far), config(), {}, TODAY, details={"jobkorea": details},
                       kakao=None, sleep=NO_SLEEP)
        self.assertEqual([j.job_id for j in new], ["2"])
        self.assertEqual(new[0].flags, [])
        self.assertEqual(calls, ["1", "2"])  # 지역 목록으로 빠지는 공고는 조회 안 함

    def test_excluded_after_lookup_reported(self):
        kakao = FakeKakao({(1.0, 1.0): 30, (1.0, 2.0): 90})
        d, new = build(collected(job("1"), job("2")), self.cfg(), {}, TODAY,
                       details={"saramin": CountingDetails()}, kakao=kakao, sleep=NO_SLEEP)
        self.assertEqual([j.job_id for j in new], ["1"])
        self.assertEqual([j.job_id for j in d.excluded_after_lookup], ["2"])

    def test_excluded_entry_skipped_and_not_closing(self):
        entries = {"saramin:2": Entry("제외", "c", "u", "saramin", "설계", TODAY + timedelta(days=2), TODAY,
                                      excluded=True)}
        details = CountingDetails()
        d, new = build(collected(job("2")), self.cfg(), entries, TODAY, details={"saramin": details},
                       kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertEqual(details.calls, [])
        self.assertEqual(new, [])
        self.assertEqual(d.closing, [])

    def test_routes_never_found_is_failure(self):
        d, _ = build(collected(job("1"), job("2"), job("3")), self.cfg(), {}, TODAY,
                     details={"saramin": CountingDetails()}, kakao=FakeKakao({}), sleep=NO_SLEEP)
        self.assertTrue(d.commute_failed)

    def test_no_kakao_still_reads_detail_for_summary(self):
        details = CountingDetails()
        _, new = build(collected(job("1")), self.cfg(), {}, TODAY, details={"saramin": details},
                       kakao=None, sleep=NO_SLEEP)
        self.assertEqual(details.calls, ["1"])
        self.assertEqual(len(new), 1)
        self.assertIsNone(new[0].commute_min)


class SummaryGroupTest(unittest.TestCase):
    def test_detail_fills_address_summary_tags(self):
        def details(job_id, today):
            return Detail(address="서울 중구 세종대로 110",
                          body="📋 주요업무\n▣ 컨베이어 설계\n📋 자격요건\n• Creo 사용")

        cfg = config(extra_tags=["설계검증"])
        _, new = build(collected(job("1")), cfg, {}, TODAY, details={"saramin": details}, sleep=NO_SLEEP)
        self.assertEqual(new[0].address, "서울 중구 세종대로 110")
        self.assertEqual(new[0].summary, "컨베이어 설계")
        self.assertEqual(new[0].tags, ["Creo", "컨베이어"])

    def test_lookup_keeps_body_and_images_on_job(self):
        def details(job_id, today):
            return Detail(address="a", body="본문", images=["https://pds.saramin.co.kr/a.jpg"])

        _, new = build(collected(job("1")), config(), {}, TODAY, details={"saramin": details}, sleep=NO_SLEEP)
        self.assertEqual(new[0].body, "본문")
        self.assertEqual(new[0].images, ["https://pds.saramin.co.kr/a.jpg"])

    def test_image_only_detail_keeps_images(self):
        def details(job_id, today):
            return Detail(address="a", images=["https://pds.saramin.co.kr/a.jpg"])

        _, new = build(collected(job("1")), config(), {}, TODAY, details={"saramin": details}, sleep=NO_SLEEP)
        self.assertEqual(new[0].images, ["https://pds.saramin.co.kr/a.jpg"])

    def test_detail_fills_required(self):
        def details(job_id, today):
            return Detail(address="a", body="주요업무\n- 컨베이어 설계\n자격요건\n- Creo 3년 이상\n우대사항\n- 영어")

        _, new = build(collected(job("1")), config(), {}, TODAY, details={"saramin": details}, sleep=NO_SLEEP)
        self.assertEqual(new[0].required, "Creo 3년 이상")

    def test_groups_order_and_other(self):
        cfg = config()
        cfg.tracks[0].groups = {"기구설계": ["기구"], "장비설계": ["장비"]}
        jobs = [job("1", title="GEO 컨설턴트(예시)"), job("2", title="장비 설계(예시)"),
                job("3", title="반도체 장비 기구설계(예시)")]
        d, _ = build(collected(*jobs), cfg, {}, TODAY)
        got = [(j.job_id, j.group) for j in d.new_by_track["설계"]]
        self.assertEqual(got, [("3", "기구설계"), ("2", "장비설계"), ("1", "기타")])

    def test_no_groups_means_empty_group(self):
        d, _ = build(collected(job("1")), config(), {}, TODAY)
        self.assertEqual(d.new_by_track["설계"][0].group, "")


class RecordingAi:
    """본문 글자로 어느 공고를 불렀는지 기록하고, 본문에 따라 정한 결과를 준다."""

    def __init__(self):
        self.bodies: list[str] = []

    def analyze(self, body, images, fit_rule, time_left=None):
        body = body.split("\n\n", 1)[-1]  # 앞의 "공고 제목: …" 줄은 떼고 본문으로 비교
        self.bodies.append(body)
        return AiResult(f"AI {body}", "AI 필수", "상", "이유")


def body_details(job_id, today):
    return Detail(address="a", body=f"본문{job_id}")


class AiStageTest(unittest.TestCase):
    def test_ai_called_only_for_cards(self):
        cfg = config()
        cfg.max_cards_per_track = 1
        ai = RecordingAi()
        d, new = build(collected(job("1"), job("2"), job("3", location="부산 중구")), cfg, {}, TODAY,
                       details={"saramin": body_details}, sleep=NO_SLEEP, ai=ai)
        self.assertEqual(len(ai.bodies), 1)
        self.assertEqual(d.ai.targets, 1)
        card = d.new_by_track["설계"][0]
        self.assertEqual(card.summary, f"AI 본문{card.job_id}")
        self.assertEqual(card.fit, "상")

    def test_ai_order_closing_first(self):
        ai = RecordingAi()
        jobs = [job("1"), job("2", deadline=TODAY + timedelta(days=3))]
        build(collected(*jobs), config(), {}, TODAY, details={"saramin": body_details}, sleep=NO_SLEEP, ai=ai)
        self.assertEqual(ai.bodies, ["본문2", "본문1"])

    def test_cards_sorted_by_fit(self):
        fits = {"본문1": "중", "본문2": "", "본문3": "상"}

        class Ai(RecordingAi):
            def analyze(self, body, *a, **kw):
                r = super().analyze(body, *a, **kw)
                return AiResult(r.duty, r.required, fits[self.bodies[-1]], "")

        d, _ = build(collected(job("1"), job("2"), job("3")), config(), {}, TODAY,
                     details={"saramin": body_details}, sleep=NO_SLEEP, ai=Ai())
        self.assertEqual([j.job_id for j in d.new_by_track["설계"]], ["3", "1", "2"])

    def test_ai_order_follows_track_order(self):
        ai = RecordingAi()
        cfg = config()
        jobs = [job("1", source="jobkorea", track="개발"), job("2")]
        build(collected(*jobs), cfg, {}, TODAY,
              details={"saramin": body_details, "jobkorea": body_details}, sleep=NO_SLEEP, ai=ai)
        self.assertEqual(ai.bodies, ["본문2", "본문1"])

    def test_closing_card_has_ai_fields(self):
        d, _ = build(collected(job("1", deadline=TODAY + timedelta(days=2))), config(), {}, TODAY,
                     details={"saramin": body_details}, sleep=NO_SLEEP, ai=RecordingAi())
        self.assertEqual((d.closing[0].summary, d.closing[0].required), ("AI 본문1", "AI 필수"))
        self.assertEqual((d.closing[0].fit, d.closing[0].fit_reason), ("상", "이유"))

    def test_realert_uses_history_fit_without_call(self):
        entries = {"saramin:9": Entry("옛 공고", "c", "u", "saramin", "설계", TODAY + timedelta(days=3), TODAY - timedelta(days=5),
                                      summary="옛 요약", fit="상", fit_reason="옛 이유")}
        ai = RecordingAi()
        d, _ = build(collected(), config(), entries, TODAY, ai=ai)
        self.assertEqual((d.reminders[0].fit, d.reminders[0].fit_reason), ("상", "옛 이유"))
        self.assertEqual(ai.bodies, [])

    def test_no_ai_digest_ai_none(self):
        def details(job_id, today):
            return Detail(address="a", body="주요업무\n- 컨베이어 설계")

        d, new = build(collected(job("1")), config(), {}, TODAY, details={"saramin": details}, sleep=NO_SLEEP)
        self.assertIsNone(d.ai)
        self.assertEqual(new[0].summary, "컨베이어 설계")
        self.assertEqual(new[0].fit, "")


if __name__ == "__main__":
    unittest.main()
