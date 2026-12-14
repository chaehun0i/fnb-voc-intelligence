# ServIQ 현재 상태와 문서 안내

구현 기준은 Day 33이 병합된 `main`의 `7440bee1c8ee64b504fa791ad6df13d2aaba340a`입니다. 설계 기준은 [ServIQ v0.6 통합설계](https://drive.google.com/drive/folders/1TAnAUCbbw7YNlMn2R2iPicijIl_b86iT)입니다. Drive의 구현 현황 및 로드맵에는 이전 Day의 스냅샷이 있으므로, 구현 여부는 저장소와 병합 증거에서 확인합니다. [Day 33 PR #67](https://github.com/chaehun0i/fnb-voc-intelligence/pull/67)

## 실행 목적별 시작점

| 목적 | 실행 경계 | 문서 |
| --- | --- | --- |
| VOC 수집·검색·분석 | Python CLI, Product/Review·pgvector, Streamlit | [데이터 파이프라인](real_data_pipeline.md), [RAG](rag.md), [VOC 대시보드](dashboard.md) |
| 화면만 확인 | Vite의 명시적 Mock 모드, 세션 내 예시 자료 | [프론트엔드 README](../frontend/README.md) |
| 로컬 운영 흐름 확인 | 개발용 Principal, React/nginx, FastAPI, PostgreSQL, Worker | [실행과 CI/CD](serviq_delivery.md), [데이터 입력과 첫 조사](serviq_onboarding_import.md) |
| 릴리스 리허설 | 별도 `serviq-staging` 프로젝트와 전용 DB, loopback frontend, 합성 자료, 로컬 bearer 계정 | [격리 스테이징 실행](serviq_staging_release.md), [보안 게이트](serviq_security_release_gate.md) |

## 최신 코드의 업무 경계

- 서버가 Tenant/Store/RBAC, 상태 전이, 승인, Audit 및 멱등성을 검증합니다. 실제 Review, 독립 Queue/Worker, Dashboard 집계와 버전형 Settings를 HTTP에서 사용합니다. Integrations 화면은 예시이며 실제 POS/ERP 연결은 없습니다.
- Jev는 규칙으로 조사 경로를 판단합니다. 허용된 Workflow는 LangGraph로 실행하며, 등록된 최소 조사 Agent와 읽기 전용 MCP 도구를 Harness 정책으로 제한합니다. 선택적 모델 호출은 공통 LLM Gateway와 Data Policy를 통과합니다. 로컬 리허설과 회귀 검증은 외부 Provider 호출 없이 실행합니다.
- 승인과 실행은 별개 단계입니다. 자동 흐름의 조치는 `INTERNAL_RECORD_ONLY`이며, 합성 후속 근거를 사용한 Verification은 `SIMULATED`입니다. 확인된 조건으로 Resolve/Reopen을 구분합니다.
- AX는 조사 진행, 근거, 다음 행동과 사람 제어를 표시합니다. 사용자 과업 세션, 관찰 흐름, RAW 피드백과 표본 수가 있는 지표를 지원합니다. 합성 검증과 사용자 관찰은 별도로 집계합니다.

구현 위치는 [프로젝트 구조](serviq_structure.md), 경로별 모델 선택은 [LLM Gateway](serviq_llm_gateway.md), 조사와 승인 전체 흐름은 [AX/AI RC](serviq_ax_mvp_rc.md), 과업 진행 방법은 [User Validation](serviq_user_validation.md)를 참고하세요.

## 배포와 검증 상태

| 증거 | Day 33 병합 기준 |
| --- | --- |
| GitHub Actions | Python, Frontend, PostgreSQL, Image/Compose, Staging 5개 작업 성공 |
| 로컬 격리 스테이징 | 마이그레이션·readiness, 기존 Golden, 보안 및 Synthetic 과업 리허설 경로 |
| 원격 Staging와 URL | NOT DEPLOYED / NOT AVAILABLE |
| 실제 사용자 검증 | NOT YET PERFORMED |
| 운영 준비 판정 | NO-GO |

필수 보안 검사가 실행되지 않았거나 실패하면 승격을 차단합니다. Day 33에서 보고한 실제 의존성 권고와 증거의 한계는 해당 기록에서 확인합니다. 운영 승인에는 실제 IdP, 배포 환경, 백업 복원과 관측 등 별도의 증거가 필요합니다. [Day 33 검증 실행](https://github.com/chaehun0i/fnb-voc-intelligence/actions/runs/48717449245) · [보안 게이트의 운영 판정](serviq_security_release_gate.md#운영-판정)

Day 문서의 설계 버전, 테스트 개수 및 “다음 단계”는 당시 이력을 보존합니다. 현재 실행 절차는 위 가이드와 해당 Git 리비전의 코드 및 CI를 기준으로 확인합니다.
