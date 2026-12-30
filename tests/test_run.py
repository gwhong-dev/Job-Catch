import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta
from pathlib import Path

import run
from jobcatch import history, pending
from jobcatch.models import Job

NOW = datetime(2027, 3, 8, 18, 5)  # 월요일 발송 시각 직후
CONFIG = """
[common]
education = "초대졸"
allow_locations = ["경기 성남시"]

[[track]]
name = "설계"
sites = ["saramin"]
keywords = ["비밀키워드"]
career = ["신입"]
"""


def fake_saramin(keyword, career, max_pages, delay, today):
    return [Job(source="saramin", job_id="1", title="비밀제목(예시)", company="가나(예시)", url="u",
                deadline_text="", deadline=None, location="경기 성남시 분당구", career="신입",
                education="학력무관", employment="정규직", salary="")]


class Sender:
    def __init__(self, fail=False):
        self.fail = fail
        self.subjects: list[str] = []

    def __call__(self, subject, html, env):
        if self.fail:
            raise OSError("smtp down")
        self.subjects.append(subject)


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = {"JOBCATCH_CONFIG": CONFIG}
        self.seen = self.root / "data" / "seen.json"

    def tearDown(self):
        self.tmp.cleanup()

    def main(self, argv, sender=None, env=None, now=NOW, fetch=fake_saramin):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run.main(argv, env or self.env, self.root, fetchers={"saramin": fetch},
                            sender=sender or Sender(), now=now, sleep=lambda s: None)
        return code, out.getvalue() + err.getvalue()

    def test_dry_run_writes_html_no_history(self):
        code, _ = self.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "output" / "mail_2027-03-08.html").exists())
        self.assertFalse(self.seen.exists())

    def test_send_failure_keeps_history(self):
        code, log = self.main([], sender=Sender(fail=True))
        self.assertEqual(code, 1)
        self.assertFalse(self.seen.exists())
        self.assertIn("메일 발송 실패", log)

    def test_success_records(self):
        s = Sender()
        self.assertEqual(self.main([], sender=s)[0], 0)
        self.assertTrue(self.seen.exists())
        self.assertEqual(self.main(["--force"], sender=s)[0], 0)
        self.assertIn("새 공고 1건", s.subjects[0])
        self.assertIn("새 공고 없음", s.subjects[1])

    def test_second_run_same_day_skips_without_fetching(self):
        s = Sender()
        calls = []

        def counting(*a):
            calls.append(a)
            return fake_saramin(*a)

        self.assertEqual(self.main([], sender=s)[0], 0)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run.main([], self.env, self.root, fetchers={"saramin": counting}, sender=s,
                            now=NOW, sleep=lambda s: None)
        self.assertEqual(code, 0)
        self.assertEqual(len(s.subjects), 1)  # 두 번째는 보내지 않음
        self.assertEqual(calls, [])  # 사이트 요청도 하지 않음
        self.assertIn("다음 메일 2027-03-15 — 건너뜀", out.getvalue())

    def test_skip_leaves_history_and_calls_no_ai(self):
        self.assertEqual(self.main([], sender=Sender())[0], 0)
        before = self.seen.read_text(encoding="utf-8")
        made = []
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = run.main([], dict(self.env, GEMINI_API_KEY="k"), self.root,
                            fetchers={"saramin": fake_saramin}, sender=Sender(), now=NOW,
                            sleep=lambda s: None, ai_factory=lambda key, model: made.append(key))
        self.assertEqual(code, 0)
        self.assertEqual(made, [])
        self.assertEqual(self.seen.read_text(encoding="utf-8"), before)

    def test_unexpected_send_error_not_marked(self):
        class Broken:
            def __call__(self, subject, html, env):
                raise RuntimeError("x")

        self.assertEqual(self.main([], sender=Broken())[0], 1)
        self.assertFalse((self.root / "data" / "sent.json").exists())

    def test_next_week_sends_again(self):
        s = Sender()
        self.assertEqual(self.main([], sender=s)[0], 0)
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            run.main([], self.env, self.root, fetchers={"saramin": fake_saramin}, sender=s,
                     now=NOW + timedelta(days=7), sleep=lambda s: None)
        self.assertEqual(len(s.subjects), 2)
        self.assertNotIn("건너뜀", out.getvalue())

    def test_failed_send_retried_same_day(self):
        self.assertEqual(self.main([], sender=Sender(fail=True))[0], 1)
        self.assertFalse((self.root / "data" / "sent.json").exists())
        s = Sender()
        self.assertEqual(self.main([], sender=s)[0], 0)
        self.assertEqual(len(s.subjects), 1)

    def test_force_sends_again(self):
        s = Sender()
        self.main([], sender=s)
        code, log = self.main(["--force"], sender=s)
        self.assertEqual(code, 0)
        self.assertEqual(len(s.subjects), 2)
        self.assertNotIn("건너뜀", log)

    def test_dry_run_ignores_and_keeps_sent_mark(self):
        s = Sender()
        self.main([], sender=s)
        mark = (self.root / "data" / "sent.json").read_text(encoding="utf-8")
        code, log = self.main(["--dry-run"], sender=s)
        self.assertEqual(code, 0)
        self.assertNotIn("건너뜀", log)  # 미리보기는 언제든
        self.assertEqual(len(s.subjects), 1)
        self.assertEqual((self.root / "data" / "sent.json").read_text(encoding="utf-8"), mark)

    def test_dry_run_does_not_mark_sent(self):
        self.main(["--dry-run"])
        self.assertFalse((self.root / "data" / "sent.json").exists())

    def test_excluded_after_lookup_recorded(self):
        from jobcatch.models import Detail

        def no_edu(*a):
            j = fake_saramin(*a)[0]
            j.education = ""
            return [j]

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run.main([], self.env, self.root, fetchers={"saramin": no_edu}, sender=Sender(),
                            now=NOW, sleep=lambda s: None,
                            details={"saramin": lambda job_id, today: Detail(education="대졸(4년)↑")})
        self.assertEqual(code, 0)
        self.assertTrue(history.load(self.seen)["saramin:1"].excluded)

    def test_logs_analysis_counts_only(self):
        from jobcatch.models import Detail

        body = "주요업무\n- 지그 설계(예시)\n자격요건\n- Creo 3년 이상"
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            run.main(["--dry-run"], self.env, self.root, fetchers={"saramin": fake_saramin}, sender=Sender(),
                     now=NOW, sleep=lambda s: None,
                     details={"saramin": lambda job_id, today: Detail(address="a", body=body)})
        log = out.getvalue() + err.getvalue()
        self.assertIn("상세 읽음 1 · 상세 실패 0 · 본문 1건 중 요약 1 · 필수조건 1 · 내일 다시 0", log)
        self.assertNotIn("지그 설계", log)
        self.assertNotIn("비밀제목", log)

    def run_ai(self, ai_factory, env, body="주요업무\n- 지그 설계(예시)"):
        from jobcatch.models import Detail

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run.main(["--dry-run"], env, self.root, fetchers={"saramin": fake_saramin},
                            sender=Sender(), now=NOW, sleep=lambda s: None,
                            details={"saramin": lambda job_id, today: Detail(address="a", body=body)},
                            ai_factory=ai_factory, gather=lambda job: ("", ""))
        return code, out.getvalue(), err.getvalue()

    def test_ai_off_without_key(self):
        calls = []
        code, out, _ = self.run_ai(lambda key, model: calls.append(key), self.env)
        self.assertEqual(code, 0)
        self.assertIn("AI 요약 꺼짐", out)
        self.assertEqual(calls, [])

    def test_ai_counts_logged_without_text(self):
        from jobcatch.ai import AiResult

        made = []

        class FakeAi:
            def analyze(self, body, images, fit_rule, time_left=None):
                return AiResult("업무비밀문구", "필수비밀문구", "상", "이유비밀문구")

        def factory(key, model):
            made.append((key, model))
            return FakeAi()

        env = {"JOBCATCH_CONFIG": CONFIG + 'fit = "기준비밀문구"\n', "GEMINI_API_KEY": "키비밀문구"}
        code, out, err = self.run_ai(factory, env)
        log = out + err
        self.assertEqual(code, 0)
        self.assertEqual(made, [("키비밀문구", "gemini-3.8-flash")])
        self.assertIn("AI 요약 1건 / 대상 1건 · 실패 0 · 건너뜀 0 · 빠진 이미지 0 · 적합도 상 1 중 0 하 0", log)
        for secret in ("업무비밀문구", "필수비밀문구", "이유비밀문구", "키비밀문구", "기준비밀문구", "지그 설계"):
            self.assertNotIn(secret, log)
        html = (self.root / "output" / "mail_2027-03-08.html").read_text(encoding="utf-8")
        self.assertIn("업무비밀문구", html)
        self.assertIn("🎯", html)

    def test_ai_stop_logs_status(self):
        from jobcatch.ai import AiStopped

        class StoppedAi:
            def analyze(self, body, images, fit_rule, time_left=None):
                raise AiStopped(429)

        env = dict(self.env, GEMINI_API_KEY="k")
        _, _, err = self.run_ai(lambda key, model: StoppedAi(), env)
        self.assertIn("경고: AI 요약 중단 (HTTP 429)", err)

    def test_ai_all_failed_logged(self):
        from jobcatch.ai import AiError

        class FailingAi:
            def analyze(self, body, images, fit_rule, time_left=None):
                raise AiError("Gemini HTTP 500")

        env = dict(self.env, GEMINI_API_KEY="k")
        code, out, err = self.run_ai(lambda key, model: FailingAi(), env)
        self.assertEqual(code, 0)
        self.assertIn("경고: AI 요약 전부 실패", err)
        self.assertIn("실패 1 (기타: 1)", out)

    def test_ai_failure_reasons_logged(self):
        from jobcatch.ai import AiError

        class FailingAi:
            def analyze(self, body, images, fit_rule, time_left=None):
                raise AiError("Gemini HTTP 500 본문비밀", "HTTP 500")

        code, out, err = self.run_ai(lambda key, model: FailingAi(), dict(self.env, GEMINI_API_KEY="k"))
        self.assertIn("실패 1 (HTTP 500: 1) · 건너뜀 0", out)
        self.assertNotIn("본문비밀", out + err)

    def test_no_failure_reasons_when_none_failed(self):
        from jobcatch.ai import AiResult

        class OkAi:
            def analyze(self, body, images, fit_rule, time_left=None):
                return AiResult("요약", "", "", "")

        _, out, _ = self.run_ai(lambda key, model: OkAi(), dict(self.env, GEMINI_API_KEY="k"))
        self.assertIn("실패 0 · 건너뜀 0", out)

    def test_unexpected_ai_error_still_mails(self):
        class BrokenAi:
            def analyze(self, body, images, fit_rule, time_left=None):
                raise UnicodeEncodeError("latin-1", "키비밀", 0, 1, "bad")

        sender = Sender()
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run.main([], dict(self.env, GEMINI_API_KEY="k"), self.root,
                            fetchers={"saramin": fake_saramin}, sender=sender, now=NOW,
                            sleep=lambda s: None, ai_factory=lambda key, model: BrokenAi(),
                            details={"saramin": lambda job_id, today: __import__("jobcatch.models").models.Detail(
                                address="a", body="본문")})
        self.assertEqual(code, 0)
        self.assertEqual(len(sender.subjects), 1)
        self.assertNotIn("키비밀", out.getvalue() + err.getvalue())

    def test_kakao_without_home_warns(self):
        code, log = self.main(["--dry-run"], env=dict(self.env, KAKAO_REST_KEY="k"))
        self.assertEqual(code, 0)
        self.assertIn("경고: 통근 계산 꺼짐 (집 주소 없음)", log)

    def test_no_kakao_key_no_home_warning(self):
        _, log = self.main(["--dry-run"])
        self.assertNotIn("통근 계산 꺼짐", log)

    def test_bad_config_exit_2(self):
        code, log = self.main([], env={"JOBCATCH_CONFIG": "["})
        self.assertEqual(code, 2)
        self.assertIn("설정", log)

    def test_logs_no_titles(self):
        _, log = self.main([])
        self.assertNotIn("비밀제목", log)
        self.assertNotIn("비밀키워드", log)
        self.assertIn("사람인 1건", log)

    # ---- 매주 월요일 18시에 한 통 ----
    def pending(self):
        return pending.load(self.root / "data" / "pending.json")

    def sent_last_monday(self):
        history.mark_sent(self.root / "data" / "sent.json", date(2027, 3, 1))

    def test_rests_before_start(self):
        def never(*a):
            raise AssertionError("사이트 요청하면 안 됨")

        s = Sender()
        for now in (datetime(2027, 1, 4, 18, 5), datetime(2027, 2, 21, 23, 59)):
            code, log = self.main([], sender=s, now=now, fetch=never)
            self.assertEqual(code, 0)
            self.assertIn("쉬는 중", log)
        self.assertEqual(s.subjects, [])

    def test_first_mail_is_march_first_18(self):
        s = Sender()
        for now in (datetime(2027, 2, 22, 18, 5), datetime(2027, 2, 26, 6, 30), datetime(2027, 3, 1, 17, 59)):
            self.assertEqual(self.main([], sender=s, now=now)[0], 0)
        self.assertEqual(s.subjects, [])
        self.assertFalse(history.load(self.seen))  # 메일이 나가기 전에는 보낸 기록에 없다
        self.assertEqual(len(self.pending().jobs), 1)

        self.main([], sender=s, now=datetime(2027, 3, 1, 18, 0), fetch=lambda *a: [])
        self.assertEqual(len(s.subjects), 1)
        self.assertIn("3/1(월) 새 공고 1건", s.subjects[0])
        self.assertEqual(self.pending().jobs, [])
        self.assertEqual(history.load(self.seen)["saramin:1"].first_sent, date(2027, 3, 1))

    def test_one_mail_a_week_over_three_weeks(self):
        s, n = Sender(), 0

        def new_each_day(*a):
            job = fake_saramin(*a)[0]
            job.job_id, job.title = str(n), f"공고{n}(예시)"
            return [job]

        now = datetime(2027, 2, 22, 6, 30)
        while now < datetime(2027, 3, 16):
            n += now.hour == 6
            self.main([], sender=s, now=now, fetch=new_each_day)
            now += timedelta(hours=12)  # 06:30 · 18:30
        self.assertEqual([x.split()[1] for x in s.subjects], ["3/1(월)", "3/8(월)", "3/15(월)"])
        self.assertIn("새 공고 8건", s.subjects[0])
        self.assertIn("새 공고 7건", s.subjects[1])

    def test_missed_monday_sent_on_tuesday(self):
        s = Sender()
        self.main([], sender=s, now=datetime(2027, 3, 9, 6, 30))
        self.main([], sender=s, now=datetime(2027, 3, 9, 8, 23))
        self.assertEqual(len(s.subjects), 1)
        self.main([], sender=s, now=datetime(2027, 3, 15, 18, 5))
        self.assertEqual(len(s.subjects), 2)

    def test_force_on_monday_noon_keeps_evening_mail(self):
        s = Sender()
        self.main(["--force"], sender=s, now=datetime(2027, 3, 8, 12, 0))
        self.main([], sender=s, now=NOW)
        self.assertEqual(len(s.subjects), 2)

    def test_collects_once_a_day_unless_site_failed(self):
        self.sent_last_monday()
        calls = []

        def flaky(*a):
            calls.append(a)
            if len(calls) == 1:
                return []  # 0건 = 수집 실패
            return fake_saramin(*a)

        for hour in (6, 8, 10):
            _, log = self.main([], now=datetime(2027, 3, 3, hour, 30), fetch=flaky)
        self.assertEqual(len(calls), 2)
        self.assertIn("오늘 수집 끝", log)
        self.assertEqual(self.pending().failed_days, {})

    def test_failed_day_warned_in_weekly_mail(self):
        self.sent_last_monday()
        self.main([], now=datetime(2027, 3, 3, 6, 30), fetch=lambda *a: [])
        self.assertEqual(self.pending().failed_days, {"saramin": ["2027-03-03"]})
        self.main(["--dry-run"])
        html = (self.root / "output" / "mail_2027-03-08.html").read_text(encoding="utf-8")
        self.assertIn("사람인 수집 실패 1일", html)

    def test_closing_before_mail_counted_once(self):
        self.sent_last_monday()
        def soon(*a):
            job = fake_saramin(*a)[0]
            job.deadline = date(2027, 3, 5)
            return [job]

        for day in (3, 4):
            self.main([], now=datetime(2027, 3, day, 6, 30), fetch=soon)
        self.assertEqual((self.pending().missed, self.pending().jobs), (1, []))
        self.main(["--dry-run"], fetch=lambda *a: [])
        html = (self.root / "output" / "mail_2027-03-08.html").read_text(encoding="utf-8")
        self.assertIn("마감된 1건은 싣지 못했습니다", html)

    def test_failed_send_keeps_pending(self):
        self.sent_last_monday()
        self.main([], now=datetime(2027, 3, 3, 6, 30))
        self.assertEqual(self.main([], sender=Sender(fail=True), fetch=lambda *a: [])[0], 1)
        self.assertEqual(len(self.pending().jobs), 1)


if __name__ == "__main__":
    unittest.main()
