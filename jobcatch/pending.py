"""다음 메일을 기다리는 공고 (data/pending.json).

메일은 일주일에 한 번이지만 수집은 날마다 한다: 검색은 앞쪽 2페이지만 보고 상세 · AI 는 하루 한도가 있어
월요일에 몰아서 하면 한 주치를 놓친다. 메일이 나가면 비우고 보낸 기록(history)으로 옮긴다.
통근 시간은 넣지 않고(집 위치 단서) 메일을 만들 때 주소로 다시 계산한다. 본문 글자 · 이미지 주소도 넣지 않는다.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from pathlib import Path

from .models import Company, Job

SKIP = ("commute_min", "body", "images")


@dataclass
class Pending:
    jobs: list[Job] = field(default_factory=list)
    collected: date | None = None  # 마지막으로 모든 사이트 수집에 성공한 날 (그날은 다시 수집하지 않음)
    missed: int = 0  # 다음 메일 전에 마감이라 싣지 못하는 공고 수
    failed_days: dict[str, list[str]] = field(default_factory=dict)  # 실패한 날짜: 사이트 이름 · ai · commute · detail


def _job_to_json(j: Job) -> dict:
    d = {k: v for k, v in asdict(j).items() if k not in SKIP}
    d["deadline"] = j.deadline.isoformat() if j.deadline else None
    return d


def _job_from_json(d: dict) -> Job:
    known = {f.name for f in fields(Job)} - set(SKIP)
    d = {k: v for k, v in d.items() if k in known}
    d["deadline"] = date.fromisoformat(d["deadline"]) if d.get("deadline") else None
    if d.get("company_info"):
        d["company_info"] = Company(**d["company_info"])
    return Job(**d)


def load(path: Path) -> Pending:
    """파일이 없거나 깨졌으면 빈 값. 메일 전에는 보낸 기록에 없으므로 다음 수집 때 다시 찾는다."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        out = Pending(
            collected=date.fromisoformat(raw["collected"]) if raw.get("collected") else None,
            missed=int(raw.get("missed", 0)),
            failed_days={str(k): [str(x) for x in v] for k, v in raw.get("failed_days", {}).items()},
        )
        items = list(raw.get("jobs", []))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return Pending()
    for d in items:
        try:
            out.jobs.append(_job_from_json(d))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return out


def save(path: Path, p: Pending) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "collected": p.collected.isoformat() if p.collected else None,
        "missed": p.missed,
        "failed_days": p.failed_days,
        "jobs": [_job_to_json(j) for j in p.jobs],
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
