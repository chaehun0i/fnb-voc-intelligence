# Day 32 — Staging Validation과 Release Evidence

Day 31의 합성 사용자 검증과 Golden 회귀를 격리된 Compose 리허설에 연결합니다. 기준 main은 `1ccb790f1b8b79863fbd42e727287dee65aca866`이며 Drive v0.6의 운영배포, Production Readiness, 인증, Runtime Reproducibility 계약을 참조합니다. fallback 없음.

Day 33의 보안 게이트와 의존성 증거가 이 절차에 추가됐습니다. 개별 검사의 결과와 승격 차단 기준은 [보안 게이트](serviq_security_release_gate.md)를 참고하세요.

## 실행 환경과 접근

`compose.staging.yaml`은 `serviq-staging` 프로젝트와 전용 PostgreSQL 볼륨을 사용합니다. DB, API, Worker는 호스트 포트를 게시하지 않습니다. frontend는 기본 `127.0.0.1:28082`에서 접근합니다. 개발자의 기존 Compose 프로젝트와 데이터 볼륨은 분리됩니다.

LOCAL과 TEST 동작을 유지합니다. STAGING은 `serviq_staging_validation` DB, 명시적 bearer 계정, 동일 출처 frontend, fake 임베딩·생성과 외부 쓰기·자동 Demo seed 비활성화를 요구합니다. `SERVIQ_ENV=remote_staging`과 `production`은 각각 Identity Provider 미연결 오류로 시작을 거부합니다. STAGING용 토큰은 브라우저 메모리에만 보관합니다.

## 로컬 리허설

신뢰할 수 있는 깨끗한 checkout에서 다음 명령을 실행합니다. `STAGING_DB_PASSWORD`에는 DSN에서 안전한 전용 비밀번호를, `STAGING_IDENTITIES`에는 별도 발급한 토큰을 키로 사용하는 Principal JSON을 주입합니다. Evidence 조회 계정은 tenant `staging-synthetic`, 역할 `HQ_ADMIN`, store `synthetic-validation`에 대한 권한이 필요합니다. 토큰은 소스, 빌드 인자, 로그에 저장하지 않습니다.

모든 Compose 실행·정리 명령에 `--project-name serviq-staging`을 지정합니다. 저장소의 기존 `COMPOSE_PROJECT_NAME` 환경 변수 또는 `.env` 값이 YAML의 프로젝트 이름보다 우선할 수 있습니다.

```bash
export STAGING_CODE_SHA=$(git rev-parse HEAD)
mkdir -p .staging-evidence
docker compose --project-name serviq-staging -f compose.staging.yaml config --quiet
docker compose --project-name serviq-staging -f compose.staging.yaml up --build --detach --wait
uv run --extra dev python -m scripts.serviq_staging_evidence \
  --code-sha "$STAGING_CODE_SHA" --output .staging-evidence/latest.json
```

`/api/v1/health`는 liveness를, `/api/v1/readiness`는 PostgreSQL 연결과 패키지 migration 체크섬이 일치하는지를 보여줍니다. 프로젝트 Gate는 DB/API/frontend health, init 정상 종료, Worker 실행 상태를 검사합니다. Worker의 실제 업무 실행은 PostgreSQL 기반 Golden 및 Queue suite로 검증합니다.

Bootstrap은 고정 합성 tenant/store와 DataIntake의 멱등 키를 사용합니다. 같은 초기화 요청으로 같은 sample receipt를 확인합니다. 각 Golden 실행에는 독립 fixture가 생성됩니다. 전체 재실행을 깨끗한 상태에서 시작하려면 자신의 리허설 전용 프로젝트와 볼륨을 정리합니다. Evidence는 쓰기 한 번만 허용하며 다시 실행할 때는 별도 출력 이름을 사용하거나 기존 Evidence를 보관한 뒤 새 `latest.json`을 생성합니다.

리허설은 기존 AX RC, LLM Gateway, Queue, User Validation, Security smoke를 재사용합니다. 자동화 증거는 Synthetic으로 분류됩니다. 실행은 INTERNAL_RECORD_ONLY, 검증은 SIMULATED입니다.

## Release Evidence

Manifest는 Git SHA, 이미지 reference와 실행 중인 로컬 image ID, migration 버전, Golden 및 task 버전, readiness와 suite 결과를 기록합니다. 확인되지 않은 값을 null 또는 NOT_VERIFIED로 표현합니다. CLI는 로컬 운영자가 신뢰한 checkout과 이미지 레이블을 비교합니다. 서명된 공급망 attestation은 별도 작업입니다.

Evidence 파일은 API에 읽기 전용으로 연결합니다. 고정 scope의 관리자만 최신 레코드를 조회할 수 있습니다. API는 원본 로그나 artifact의 다운로드를 제공하지 않습니다. UI는 로컬 리허설, 원격 배포 상태와 검증 결과를 표시하고 실패 시 서버 오류를 보여줍니다.

위 명령은 로컬 리허설 증거를 수집합니다. CI는 npm 감사 인벤토리를 같은 Git SHA에 연결해 게시합니다. 필수 npm/Python 감사 증거가 함께 제출되지 않으면 의존성 검사는 `NOT_RUN`으로 남을 수 있습니다. 리허설과 보안 게이트의 결과는 관리자 화면에서 각각 확인합니다.

실행 이미지의 Python 의존성 감사 결과를 추가할 때는 [Day 34 감사 증거 가이드](serviq_python_release_evidence.md)의 패키지 목록 내보내기와 보고서 입력 절차를 사용합니다.

로컬 Evidence가 통과해도 릴리스 상태는 DRAFT입니다. 상위 상태의 운영 전제는 Drive Release Gate 문서를 따릅니다.

## 검증 범위와 운영 상태

- 원격 Staging 배포 **NOT DEPLOYED**, URL **NOT AVAILABLE**.
- 실제 사용자 검증 **NOT YET PERFORMED**.
- Production Readiness **NO-GO**. 원격 배포, 운영 Identity Provider, 승인, 백업 복원, 관측 및 보안 증거가 남아 있습니다.
- 재발 Golden과 실제 외부 Provider 일시 장애는 별도 검증 항목입니다. 기존 대체 Provider 계약과 Queue 재시도 검증의 범위를 넘는 결과는 추정하지 않습니다.
- 로컬 빌드 과정의 의존성 감사 결과는 PR에 기록합니다. Stage 증거 API의 권한 검사와 의존성 감사를 별개의 검사로 취급합니다.

Day 32 최종 CI는 Python 843개, 프론트엔드 211개 및 PostgreSQL·Compose·Staging 검증을 통과했습니다. 당시 npm 감사에서 보고된 12건은 Day 33에서 다시 점검했습니다. 이후 결과는 [보안 게이트 검증 기록](serviq_security_release_gate.md#검증)을 참고하세요. [Day 32 CI](https://github.com/chaehun0i/fnb-voc-intelligence/actions/runs/46672979769)

## 다음 검증

승인된 원격 환경과 인증이 마련되면 격리된 합성 조직에 실제 사용자 3~5명을 초대합니다. [Day 31 가이드](serviq_user_validation.md)의 동의 기반 과업을 진행하고 관측 결과와 참가자 표본을 Synthetic 결과와 분리합니다.
