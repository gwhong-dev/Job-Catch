import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from jobcatch import pending, schedule
from jobcatch.models import Company, Job


class PendingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "data" / "pending.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip_without_commute(self):
        job = Job(source="saramin", job_id="1", title="t", company="c", url="u", deadline_text="~03/09",
                  deadline=date(2027, 3, 9), location="경기 성남시", career="신입", education="", employment="",
                  salary="", track="설계", fit="상", tags=["Creo"], company_info=Company("소개", "", "", ""))
        job.commute_min = 41
        pending.save(self.path, pending.Pending([job], date(2027, 3, 3), 2, {"saramin": ["2027-03-02"]}))
        self.assertNotIn("41", self.path.read_text(encoding="utf-8"))  # 집 위치 단서는 저장하지 않는다
        got = pending.load(self.path)
        job.commute_min = None
        self.assertEqual(got, pending.Pending([job], date(2027, 3, 3), 2, {"saramin": ["2027-03-02"]}))

    def test_missing_or_broken_is_empty(self):
        self.assertEqual(pending.load(self.path), pending.Pending())
        self.path.parent.mkdir()
        for text in ("{", "[]", '{"jobs": [{"title": "x"}, 3]}'):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(pending.load(self.path), pending.Pending())


class ScheduleTest(unittest.TestCase):
    def test_due(self):
        for now, last, want in [
            (datetime(2027, 2, 22, 18, 0), None, False),
            (datetime(2027, 3, 1, 17, 59), None, False),
            (datetime(2027, 3, 1, 18, 0), None, True),
            (datetime(2027, 3, 2, 6, 30), None, True),  # 월요일을 놓치면 화요일 아침
            (datetime(2027, 3, 3, 6, 30), None, False),  # 주중에 기록을 못 읽어도 또 보내지 않는다
            (datetime(2027, 3, 11, 6, 30), date(2027, 3, 1), True),
            (datetime(2027, 3, 1, 21, 0), date(2027, 3, 1), False),
            (datetime(2027, 3, 8, 6, 30), date(2027, 3, 1), False),
            (datetime(2027, 3, 8, 18, 0), date(2027, 3, 2), True),
        ]:
            with self.subTest(now=now):
                self.assertEqual(schedule.due(now, last), want)

    def test_start_is_monday(self):
        self.assertEqual(schedule.START.weekday(), schedule.SEND_WEEKDAY)
        self.assertEqual(schedule.next_send(datetime(2027, 1, 5)), schedule.START)
        self.assertEqual(schedule.next_send(datetime(2027, 3, 3)), date(2027, 3, 8))


if __name__ == "__main__":
    unittest.main()
