"""사이트와 상관없이 쓰는 공고 모양."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Job:
    source: str
    job_id: str
    title: str
    company: str
    url: str
    deadline_text: str
    deadline: date | None
    location: str
    career: str
    education: str
    employment: str
    salary: str
    sectors: list[str] = field(default_factory=list)
    posted_text: str = ""
    track: str = ""
    flags: list[str] = field(default_factory=list)
    commute_min: int | None = None
    # 상세 페이지에서 채우는 값 (모르면 빈 값)
    address: str = ""
    summary: str = ""
    required: str = ""  # 필수조건 (자격요건 구역)
    tags: list[str] = field(default_factory=list)
    group: str = ""  # 갈래 안 세부 묶음
    fit: str = ""  # AI 적합도: 상 · 중 · 하 (모르면 빈 값)
    fit_reason: str = ""
    # AI 가 채우는 값 (보낸 기록에도 저장해 다시 알림 카드가 그대로 씀): 이미지 공고의 글자, 회사 정보, 회사 홈페이지
    image_text: str = ""
    company_info: "Company | None" = None
    homepage: str = ""
    company_url: str = ""  # 사이트의 기업정보 페이지 (잡코리아: 상세 페이지에서 읽음)
    # 메모리 전용 (보낸 기록에 저장하지 않음): AI 요약에 보낼 본문 글자와 공고 이미지 주소
    body: str = ""
    images: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.source}:{self.job_id}"


@dataclass
class Company:
    """회사 홈페이지 · 기업정보 페이지를 AI 가 정리한 값. 모르면 빈 값."""

    intro: str = ""  # 뭐 하는 회사인지
    business: str = ""  # 주요 사업 · 분야
    products: str = ""  # 주요 제품 · 서비스
    talent: str = ""  # 인재상 · 핵심가치

    def rows(self) -> list[tuple[str, str]]:
        return [(k, v) for k, v in (("회사소개", self.intro), ("사업", self.business),
                                    ("제품", self.products), ("인재상", self.talent)) if v]


@dataclass
class Detail:
    """공고 상세 페이지에서 읽은 값. 모르면 빈 값."""

    address: str = ""
    deadline: date | None = None
    education: str = ""
    coords: tuple[float, float] | None = None  # (경도 x, 위도 y). 페이지에 있으면 주소 변환을 건너뛴다
    body: str = ""  # 상세요강 본문 글자 (요약용)
    images: list[str] = field(default_factory=list)  # 본문의 공고 이미지 주소 (절대 https)
    company_url: str = ""  # 사이트의 기업정보 페이지 주소 (있으면)
