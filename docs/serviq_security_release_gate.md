# Day 33 보안 게이트와 스테이징 준비

> Day 33 검증 기록입니다. 이후 격리 이미지의 Python 의존성 감사 증거를 제출하는 절차는 [Day 34 가이드](serviq_python_release_evidence.md)를 참고합니다.

기준 main은 `69480eb5c27a34bdf5943b8477685a9a60a30b73`이다. [ServIQ v0.6 통합설계](https://drive.google.com/drive/folders/1TAnAUCbbw7YNlMn2R2iPicijIl_b86iT)의 ADR, 배포 완료 기준, Production Readiness, OIDC, Platform Engineering, Test Engineering, Data Governance, AI Runtime Release 본문을 사용했다. 이전 버전으로 대체하지 않았다. [작업 이슈 #66](https://github.com/chaehun0i/fnb-voc-intelligence/issues/66)

## 변경 범위

| 기존 상태 | 이번 변경 |
| --- | --- |
| 집계된 로컬 보안 결과 | 필수 개별 검사 PASS/FAIL/NOT_RUN/NOT_APPLICABLE과 차단 근거 |
| 잠금 파일과 별도로 해석된 Python 이미지 의존성 | Backend 잠금 파일을 사용한 컨테이너 설치 |
| 로컬 리허설과 Production 분리 | Remote Staging 설정도 명시적으로 거부하고 Production은 NO_GO 유지 |
| 기존 관리자 Evidence 화면 | 실제 보안 결과, 증거 출처, 미실행 상태와 차단 사유 표시 |

## 의존성

npm 잠금 파일의 최초 감사 결과는 critical 1, high 2, moderate 9로 Day 32 기록과 일치했다. 재감사에서는 0건을 보고했다. 직접 영향 패키지는 Vite, ESLint, typescript-eslint다. 주요 전이 의존성은 cross-spawn, undici, minimatch다. 빌드·개발 도구 및 테스트 경로와 브라우저에 배포되는 정적 파일은 영향 범위가 다르다. 감사 인벤토리 명령은 설치 버전, 권고 ID, 잠금 경로, 직접/전이 및 수정 가능성을 출력한다. 배포 이미지 영향 범위와 실제 사용 여부는 별도 판정이 필요하다.

Backend 잠금 환경의 pip-audit는 처음에 8개 패키지에서 권고 58건을 보고했다. certifi, dnspython, langgraph-checkpoint-postgres, langgraph-sdk, opentelemetry-api, pyasn1과 관련 잠금 의존성을 호환 범위에서 갱신했다. 재감사 결과 orjson 3.12.0의 4건과 Pillow 12.3.0의 42건이 남았다. 감사 도구는 orjson의 수정 버전을 제시하지 않았고 Pillow는 13.0.0 메이저 전환이 필요하다. 잔여 권고의 배포 영향과 완화책을 검증하기 전까지 운영 승격을 차단한다. 이 집계는 PyPI 권고 건수이며 npm 보안 등급 건수에 합산하지 않는다.

## 인증과 설정

격리 스테이징은 PostgreSQL 전용 DB, 명시적 로컬 Principal, loopback 포트 및 합성 데이터 경계를 사용한다. 관리 API는 등록된 Principal, 합성 테넌트, Store Scope와 관리자 권한을 확인한다. 격리 환경에서 API 스키마 UI를 노출하지 않는다. 공개 원격 스테이징 및 운영 인증에는 기존 IdentityProvider 경계 뒤에서 실제 OIDC가 필요하다. 로컬 정적 토큰의 만료 세션 기능과 실제 IdP 연동은 미구현이다.

## 판정과 증거

Security Gate는 필수 검사의 미실행, 비적용, 실패를 차단한다. 비적용 결과는 명시적 근거를 요구한다. npm과 Python 감사 근거가 모두 있어야 의존성 상태를 통과로 계산한다. 기존 로컬 리허설 PASS 및 CI 결과는 원격 스테이징 완료로 승격되지 않는다.

기존 write-once JSON Manifest를 확장했다. Release와 다른 Git SHA 또는 중복된 스캔 형식은 거부한다. CI는 npm 감사의 정규화된 인벤토리를 별도 산출물로 기록한다. 관리자 API는 집계·체크섬·고정 파일명과 서버 판정을 제공한다. 원시 감사 오류, 인증 설정, 토큰, 고객 데이터는 응답에 포함하지 않는다. Python 감사 결과의 자동 Manifest 게시와 원격 검증 수집은 후속 범위다.

## 검증

- 전체 Python 847건 통과. 보안 Gate·Evidence·Staging 집중 검증은 신규 산출물 체크섬 검증을 포함해 24건 통과했다.
- Ruff 통과. npm 클린 설치는 npm 11.21.3에서 재검증했고, 로컬 Node 24.12.0은 기존 jsdom 도구 체인의 권장 패치 버전보다 낮아 엔진 경고가 있었다.
- 신규 관리자 계약 집중 테스트 7건 통과. 병합 직전 리비전 `8390cc3`에서 Python, 프론트엔드, PostgreSQL smoke, Image/Compose, 격리 Staging과 Release Evidence의 5개 작업이 모두 통과했다. [최종 CI](https://github.com/chaehun0i/fnb-voc-intelligence/actions/runs/48717449245)
- 실제 사용자나 원격 환경을 사용하는 검증은 수행하지 않았다.

## 운영 판정

- Remote Staging: NOT DEPLOYED
- Remote URL: NOT AVAILABLE
- Real User Validation: NOT YET PERFORMED
- Production Readiness: NO-GO
- 후속 순서: 잔여 Python 권고의 배포 영향 검증 → OIDC 연결과 격리된 원격 검증 → 실제 사용자 검증
