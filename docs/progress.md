# Job-Catch 진행 문서

새 세션은 이 문서 상단(진행 중 · 해야 할 일)만 읽고 이어서 한다.

## 진행 중

- 메일 중요도 · 제외 기준 + 주 1회 메일 PR (브랜치 `claude/notification-improvements-23bd5f`,
  기준: `docs/decisions/2026-12-30-mail-importance.md`, `docs/decisions/2026-12-30-weekly-mail.md`)
- ⏸ 메일 알림 멈춤 (12-30 사용자 요청, `daily.yml` 비활성화). **2027-03-01(월) 18시부터 주 1회로 다시 시작** (사용자 결정)
  PR 이 main 에 들어간 뒤에만 켠다 (먼저 켜면 옛 코드가 매일 메일을 보냄): `gh workflow enable daily.yml --repo gwhong-dev/Job-Catch`

## 해야 할 일

- PR 머지 승인 → `daily.yml` 켜기. 켜도 2/22 전에는 아무것도 안 하고, 첫 메일은 3/1 18시 (사용자)
- 갈래별 제외 단어(`exclude_title`)를 `config.toml` 에 넣고 Secret 다시 올리기 (사용자 확인 뒤)
- PR #15 처리: 다시 알림이 한 줄이 되어 이미지 글자 · 회사 표를 기록에 둘 필요가 없어짐. 닫을지 결정 (사용자)
- Gemini 2차 프로젝트 · 키 만들기 (사용자) → Secret `GEMINI_API_KEY_2` 로 올리기 (`docs/decisions/2026-12-04-gemini-free-two-projects.md`)
- ② 메일 버튼 [지원함] · [빼기] → mailto → IMAP 으로 읽어 영구 제외 (공개 GitHub 이슈 금지)
- ③ "이 회사 정보줘" → 홈페이지에서 인재상 · 회사소개 · 사업분야 · 사업제품 파싱 (2차 키 사용), 처리 상태(접수 답장 · Gmail 라벨 · 매일 메일 한 줄)

## 검토할 일

- 3/1 첫 메일 로그: `다시 알림` 10건 이하, `메일 크기` 100KB 이하, AI `실패` 가 줄었는지
- 3/1 전: 2/22 아침 `C:\ProgramData\JobCatch\trigger.log` 에 `started`, 실행 로그에 `수집만 함 · 쌓인 공고 N건` 이 찍히는지
- PC 예약 (`JobCatchDaily`): 매일 06:30 (2/22 부터) · 월요일 18:00 (3/1 부터).
  배터리에서는 Windows 가 절전 깨우기 타이머를 꺼 둠(전원 옵션 '절전 모드 해제 타이머 허용' DC=사용 안 함): 충전기 꽂아 두거나, 놓치면 켜질 때 바로 실행

- 로컬 `config.toml` ↔ Secret `JOBCATCH_CONFIG` 동기화. 고치면:
  `cmd /c "gh secret set JOBCATCH_CONFIG --repo gwhong-dev/Job-Catch < C:\dev\Job-Catch\config.toml"`
  (`Get-Content` 파이프는 한글이 깨져 11/24~ 메일이 멈췄음, 쓰지 말 것)
- 사람인 검색 실패: 다시 하기(3번) 뒤에도 로그에 `실패 이유:` 가 남으면 그 응답 코드로 원인 판단
- gemini-3.8-flash 가 자주 붐비는지: 로그에 `붐벼서 gemini-3.5-flash-lite 로 바꿔 요약함` 이 매일 뜨면 기본 모델을 되돌릴지 검토 (12-04 브랜치 시험: 1차 503 로 요약 0건, 2차 lite 로 17/18건 · 이미지 글자 7 · 회사 정리 13 · 66KB · 8분)
- `max_detail_lookups` 60 vs 예시 150
- PR #6 검증의 남은 작은 문제: temperature 0, 이미지 stream 없이 받기, data-src 지연 로딩 이미지, 기록 fit null→"None"

## 완료

- 공고 분석 강화 PR (브랜치 `claude/job-posting-analysis-upgrade-00e383`)
  - 적합도 '하' 공고는 메일에서 뺌 (사용자 "하로 묶음 된거 다 빼" → 하 등급 전부로 해석). 기록에는 남김, 목차에 뺀 건수
  - 모델 `gemini-3.5-flash-lite` → `gemini-3.8-flash` (무료 등급, 요청 간격 6초)
  - 🖼 이미지 공고 글자 옮겨 적기, 🏢 회사소개 · 사업 · 제품 · 인재상 표 (채용 사이트 기업정보 + 홈페이지 2장까지)
  - AI 단계 한도 16분, 워크플로 제한 45분
- 기록을 통합문서 대신 저장소 MD 파일로 (`docs/decisions/2026-12-04-md-records.md`)

- PC 작업 스케줄러 예약 PR (브랜치 `feat/pc-trigger`)
  - GitHub 예약은 다섯 번 걸어도 다 같이 늦음 (12/2 는 08:08 까지 한 번도 안 돔). 내 PC 가 06:30 에 `gh workflow run daily.yml --ref main` 호출
  - `scripts/register-pc-trigger.ps1` 로 등록 (절전 깨우기 · 놓치면 켜질 때 바로 · 네트워크 안 되면 30초마다 10분). 로그 `C:\ProgramData\JobCatch\trigger.log`
  - 사용자 폴더 경로가 한글이라 작업 스케줄러가 스크립트를 못 찾음(0xFFFD0000) → ProgramData 에 둠
  - 12/2 08:09 손으로 한 번 돌려 워크플로 시작 확인

- 실패 알림 메일 PR (브랜치 `fix/failure-mail`)
  - 실행이 실패하면 그날(KST) 한 번 `[Job-Catch] MM/DD 실행 실패` 메일: 로그 끝 15줄 + 실행 로그 링크. 예약 다섯 번이 다 실패해도 한 통 (`data/alerted.json`, 캐시 `alerted-`)
  - 실행 출력을 `data/run.log` 에 tee (pipefail 로 실패 그대로)

- 예약 누락 · 사람인 수집 실패 PR (브랜치 `fix/schedule-fallback`)
  - 12/1 예약 실행이 통째로 빠짐 (GitHub 예약은 3~8시간 늦거나 빠짐). 예약을 06:30 · 07:17 · 07:47 · 08:23 · 09:53 KST 다섯 번 걸고, 하루 한 번 발송 장치로 중복 막음
  - 12/1 손 실행에서 사람인 검색어 하나가 실패해 240→160건. 검색어마다 30초 · 60초 쉬고 최대 3번 시도, 끝내 실패하면 로그에 `실패 이유:` (응답 코드만, 검색어 · 주소 없음)
- 메일 멈춤 수정 PR #9 (11/24~11/30 매일 `설정 TOML 형식 오류 (줄 9)`)
  - 원인: Secret 을 PowerShell `Get-Content` 파이프로 올려 CP949 로 깨짐. 오류에 Secret 인코딩 안내, 올리는 명령은 `cmd /c "... < config.toml"`
  - Secret 다시 올린 뒤 손 실행 성공 (11/30, 새 공고 38 · AI 요약 38/38 · 메일 발송 완료)
- 운영 안전장치 PR (브랜치 `claude/ops-guards-4e1bf8`)
  - 카카오 키는 있는데 집 주소가 비면 로그 `경고: 통근 계산 꺼짐 (집 주소 없음)` + 메일 맨 위 경고
  - AI 실패를 원인별 건수로 로그 (`실패 10 (HTTP 500: 6 · 시간 초과: 4)`)
  - 메일은 하루(KST) 한 번만: `data/sent.json`(별도 캐시 `sent-`)에 성공 날짜, 같은 날이면 수집 없이 건너뜀.
    Run workflow 의 `force` 로 다시 보냄 (아침 뒤 새 공고만 실림). 손 실행은 main 브랜치에서
- PR #6: Gemini AI 요약 · 필수조건 · 🎯 적합도
