# Job-Catch 진행 문서

새 세션은 이 문서 상단(진행 중 · 해야 할 일)만 읽고 이어서 한다.

## 진행 중

- 없음

## 해야 할 일

- 외부 예약 (사용자 결정 대기): GitHub 예약은 다섯 번 걸어도 다 같이 늦는다 (12/1 은 12.5시간 늦음). 외부에서 06:30 KST 에 `workflow_dispatch` 호출 필요
  - 가) 내 PC 작업 스케줄러: `gh workflow run daily.yml --ref main`, '절전 깨우기 · 놓치면 바로 실행'. 토큰 새로 안 만듦, PC 가 꺼져 있으면 안 됨
  - 나) cron-job.org + fine-grained 토큰 (이 저장소 Actions 쓰기만): PC 상관없음, 토큰 만료 관리 필요

## 검토할 일

- 로컬 `config.toml` ↔ Secret `JOBCATCH_CONFIG` 동기화. 고치면:
  `cmd /c "gh secret set JOBCATCH_CONFIG --repo gwhong-dev/Job-Catch < C:\dev\Job-Catch\config.toml"`
  (`Get-Content` 파이프는 한글이 깨져 11/24~ 메일이 멈췄음, 쓰지 말 것)
- 사람인 검색 실패: 다시 하기(3번) 뒤에도 로그에 `실패 이유:` 가 남으면 그 응답 코드로 원인 판단
- 적합도 '하' 공고 거르기 · 아래로 내리기: 며칠 메일 보고 결정
- `max_detail_lookups` 60 vs 예시 150
- PR #6 검증의 남은 작은 문제: temperature 0, 이미지 stream 없이 받기, data-src 지연 로딩 이미지, 기록 fit null→"None"

## 완료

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
