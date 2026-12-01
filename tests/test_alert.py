import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from jobcatch.alert import notify

TODAY = date(2026, 12, 2)
ENV = {"GITHUB_RUN_ID": "42", "GITHUB_REPOSITORY": "o/r", "GITHUB_SERVER_URL": "https://github.com"}


class AlertTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.log, self.mark = d / "run.log", d / "alerted.json"
        self.sent = []

    def tearDown(self):
        self.tmp.cleanup()

    def send(self, subject, body, env):
        self.sent.append((subject, body))

    def test_sends_reason_and_link(self):
        self.log.write_text("설정 TOML 형식 오류 (줄 9)\n", encoding="utf-8")
        self.assertTrue(notify(ENV, TODAY, self.log, self.mark, self.send))
        subject, body = self.sent[0]
        self.assertEqual(subject, "[Job-Catch] 12/02 실행 실패")
        self.assertIn("설정 TOML 형식 오류 (줄 9)", body)
        self.assertIn("https://github.com/o/r/actions/runs/42", body)

    def test_once_a_day(self):
        notify(ENV, TODAY, self.log, self.mark, self.send)
        self.assertFalse(notify(ENV, TODAY, self.log, self.mark, self.send))
        self.assertEqual(len(self.sent), 1)

    def test_next_day_sends_again(self):
        notify(ENV, TODAY, self.log, self.mark, self.send)
        notify(ENV, date(2026, 12, 3), self.log, self.mark, self.send)
        self.assertEqual(len(self.sent), 2)

    def test_missing_log_still_sends(self):
        notify(ENV, TODAY, self.log, self.mark, self.send)
        self.assertIn("실행 로그 없음", self.sent[0][1])

    def test_send_failure_leaves_no_mark(self):
        def boom(*a):
            raise RuntimeError("smtp")

        with self.assertRaises(RuntimeError):
            notify(ENV, TODAY, self.log, self.mark, boom)
        self.assertFalse(self.mark.exists())

    def test_log_is_escaped(self):
        self.log.write_text("<script>x</script>", encoding="utf-8")
        notify(ENV, TODAY, self.log, self.mark, self.send)
        self.assertNotIn("<script>", self.sent[0][1])

    def test_works_without_installed_packages(self):
        # pip install 이 실패한 날에도 알림이 가야 한다: requests · bs4 없이 불러와져야 함
        code = ("import sys; sys.modules['requests'] = None; sys.modules['bs4'] = None; "
                "import jobcatch.alert")
        root = Path(__file__).resolve().parent.parent
        r = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_missing_mail_secret_raises(self):
        from jobcatch.alert import send
        with self.assertRaises(RuntimeError):
            send("s", "b", {})


if __name__ == "__main__":
    unittest.main()
