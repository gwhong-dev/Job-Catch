import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "daily.yml"


class WorkflowTest(unittest.TestCase):
    def test_config_passed_as_secret(self):
        # Variable(vars.*) 은 공개 실행 로그의 env 블록에 평문으로 찍힌다. Secret 만 가려진다.
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("JOBCATCH_CONFIG: ${{ secrets.JOBCATCH_CONFIG }}", text)
        self.assertNotIn("vars.", text)

    def test_gemini_key_passed_as_secret(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}", text)

    def test_force_input_passed_as_flag(self):
        # 손 실행에서만 다시 보내기: 예약 실행에는 inputs 가 없어 빈 문자열
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("force:", text)
        self.assertIn("type: boolean", text)
        self.assertIn("python run.py ${{ inputs.force && '--force' || '' }}", text)

    def test_sent_mark_cached_separately(self):
        # seen.json 캐시 경로를 바꾸면 캐시 버전이 달라져 보낸 기록을 잃는다: 따로 둔다
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("path: data/seen.json", text)
        self.assertEqual(text.count("path: data/sent.json"), 2)  # 불러오기 · 저장
        self.assertIn("key: sent-${{ github.run_id }}", text)
        self.assertIn("restore-keys: sent-", text)

    def test_pending_cached(self):
        # 날마다 모은 공고를 월요일까지 들고 간다
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertEqual(text.count("path: data/pending.json"), 2)
        self.assertIn("restore-keys: pending-", text)

    def test_records_restored_before_install(self):
        # 설치가 실패해도 실패 알림이 이번 주 메일이 나갔는지 알아야 한다
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertEqual(text.count("actions/cache/restore@"), 4)
        self.assertLess(text.rindex("actions/cache/restore@"), text.index("actions/setup-python@"))

    def test_monday_18_kst(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('- cron: "0 9 * * 1"', text)  # UTC 09:00 = KST 18:00

    def test_saves_only_on_success(self):
        # 발송이 실패하면 기록 · 날짜를 저장하지 않아야 다음 실행이 다시 보낸다
        text = WORKFLOW.read_text(encoding="utf-8")
        for name in ("보낸 기록 저장", "쌓인 공고 저장", "발송 날짜 저장"):
            step = text.split(f"- name: {name}", 1)[1].split("- name:", 1)[0]
            self.assertIn("if: success()", step)
            self.assertIn("actions/cache/save@", step)

    def test_failure_alert_mail(self):
        # 11/24~11/30 실패를 6일 몰랐다: 실패하면 알림 메일, pipefail 로 tee 가 실패를 삼키지 않게
        text = WORKFLOW.read_text(encoding="utf-8")
        run = text.split("python run.py", 1)[0].rsplit("- name:", 1)[1]
        self.assertIn("shell: bash", run)
        self.assertIn("| tee data/run.log", text)
        step = text.split("- name: 실패 알림 메일", 1)[1].split("- name:", 1)[0]
        self.assertIn("if: failure()", step)
        self.assertIn("python -m jobcatch.alert", step)
        self.assertIn("MAIL_TO: ${{ secrets.MAIL_TO }}", step)
        self.assertNotIn("JOBCATCH_CONFIG", step)
        save = text.split("- name: 실패 알림 날짜 저장", 1)[1]
        self.assertIn("if: failure()", save)
        self.assertEqual(text.count("path: data/alerted.json"), 2)


if __name__ == "__main__":
    unittest.main()
