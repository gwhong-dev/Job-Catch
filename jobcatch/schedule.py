"""언제 메일을 보내는지: 매주 월요일 18:00(KST) 에 한 통, 2027-03-01 부터.

GitHub 예약은 늦거나 빠지므로 '월요일 18시가 지났는데 그 주 메일이 아직이면 보낸다' 로 판단한다.
그 밖의 실행은 수집만 해서 쌓아 둔다. 실패 알림(jobcatch.alert)도 쓰므로 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
START = date(2027, 3, 1)  # 첫 메일 (월요일)
COLLECT_FROM = START - timedelta(days=7)  # 첫 메일에도 한 주치가 실리도록 수집은 일주일 먼저
SEND_WEEKDAY = 0  # 월요일
SEND_HOUR = 18


def mark_day(now: datetime) -> date:
    """발송 기록에 남길 날. 18시에 날이 바뀌는 것으로 쳐서, 월요일 낮에 손으로 보내도 그날 저녁 메일은 나간다."""
    return (now - timedelta(hours=SEND_HOUR)).date()


def slot(now: datetime) -> date:
    """가장 최근에 지난 발송 시각(월요일 18시)의 날짜."""
    day = mark_day(now)
    return day - timedelta(days=(day.weekday() - SEND_WEEKDAY) % 7)


def due(now: datetime, last_sent: date | None) -> bool:
    """지금 메일을 보내야 하는지.

    기록이 없으면(첫 메일 또는 캐시를 못 읽음) 월요일 18시부터 하루 동안만 보낸다:
    주중에 캐시를 한 번 못 읽었다고 그 주 메일이 또 나가지 않게.
    """
    s = slot(now)
    if s < START:
        return False
    return mark_day(now) == s if last_sent is None else last_sent < s


def next_send(now: datetime) -> date:
    """다음 발송 날짜 (지금 보낼 것이 없을 때)."""
    return max(START, slot(now) + timedelta(days=7))
