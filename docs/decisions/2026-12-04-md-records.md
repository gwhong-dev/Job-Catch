# 기록은 저장소 MD 파일로 (2026-12-04)

## 결정
- claude.ai 통합문서(아티팩트 트리)와 project-artifact-tree 스킬을 더 쓰지 않는다.
- 진행 상태 · 작업 기록 · 결정 · 설계는 저장소 MD 파일에 종류별로 나눠, 생길 때마다 바로 적는다.

## 이유
- 통합문서를 열고 고치는 데 매번 토큰이 많이 들었다 (사용자 요청: 토큰 낭비 줄이기).
- 저장소 파일은 PR 에 같이 들어가 따로 옮길 필요가 없다.

## 분류
| 파일 | 내용 |
|---|---|
| `docs/progress.md` | 진행 중 · 해야 할 일 · 검토할 일 · 완료 |
| `PROGRESS-LOG.md` | 작업 한 건에 한 줄 |
| `docs/decisions/` | 결정 · 규칙과 이유 |
| `docs/superpowers/specs/` · `plans/` | 기능 설계 · 구현 계획 |

## 바뀐 곳
- `CLAUDE.md` 의 '통합문서 트리 등록' 절 → '기록은 MD 파일로'
- 저장소 사본 `.claude/skills/project-artifact-tree/` 삭제
