# Day 34 Python 의존성 감사 증거

Day 33의 [보안 게이트](serviq_security_release_gate.md)는 npm과 Python 감사 근거를 모두 요구한다. Day 34는 실행 중인 격리 스테이징 API 이미지에서 Python 패키지 목록을 읽고, 전체 목록과 일치하는 `pip-audit` JSON을 기존 Release Evidence에 연결한다. 기준은 문서 PR #69가 병합된 `282baee`와 기존 ServIQ v0.6 보안·운영 계약이다.

## 로컬 증거 수집

[격리 스테이징 가이드](serviq_staging_release.md)에 따라 같은 Git SHA의 이미지를 빌드하고 시작한다. 감사는 해당 프로젝트에서 승인된 도구로 실행한다. 아래 내보내기와 수집기는 저장소의 기존 도구를 사용하고, 감사 서비스에는 연결하지 않는다.

1. 스테이징 API 이미지에서 정확한 버전 목록을 내보낸다. 두 저장소 자체 패키지인 `fnb-voc-intelligence`와 `serviq-backend`를 제외한 이미지의 Python 제3자 패키지가 대상이다.

   ```powershell
   $day34Sha = git rev-parse HEAD
   $auditScratch = (New-Item -ItemType Directory (Join-Path $env:TEMP ("serviq-audit-" + [guid]::NewGuid()))).FullName
   $pins = Join-Path $auditScratch "python-runtime-pins.txt"
   $report = Join-Path $auditScratch "python-audit-raw.json"
   uv run --extra dev python -m scripts.serviq_staging_evidence --code-sha $day34Sha --export-python-pins $pins
   ```

2. 별도로 승인받은 환경에서 이미 설치된 `pip-audit`로 목록을 감사한다. 스캐너가 조회하는 서비스에 패키지 이름과 버전이 전송될 수 있다. 보고서는 버전 목록과 같은 비공개 작업 경로에 저장한다. `--dry-run`, 권고 무시, 자동 수정 옵션을 사용한 보고서는 증거로 사용하지 않는다. 종료 코드 1은 알려진 권고가 있음을 뜻할 수 있으므로 완전한 JSON이 생성됐는지 확인한다. [pip-audit 사용법 및 종료 코드](https://github.com/pypa/pip-audit#usage)

   ```powershell
   pip-audit --strict --no-deps --disable-pip --desc off --aliases off -r $pins -f json -o $report
   pip-audit --version
   ```

3. 같은 Git SHA와 API 이미지에서 보고서를 수집한다. `<scanner-version>`은 위 명령에서 확인한 버전으로 바꾼다. npm 증거가 있다면 기존 `--npm-audit`와 `--npm-version`도 함께 전달한다. 출력 디렉터리는 이미 존재해야 하며 기존 결과를 덮어쓰지 않는다.

   ```powershell
   uv run --extra dev python -m scripts.serviq_staging_evidence --code-sha $day34Sha --output .staging-evidence/latest.json --python-audit $report --python-version '<scanner-version>'
   ```

명령은 실행 이미지에서 확인한 패키지/버전과 보고서의 집합이 정확히 일치하는지 확인한다. 누락, 다른 버전, 중복, 스캐너가 건너뛴 항목은 수집 실패로 처리한다. `python-audit.json`에는 Git SHA, 이미지 ID, 스캐너 버전, 시각과 패키지·권고 건수만 남기고 체크섬을 Release Evidence에 연결한다. 관리자 API에 감사 보고서 원문이나 패키지 목록을 제공하지 않는다. Git SHA와 이미지 ID는 로컬 수집기가 관찰한 값이며 보고서 작성자나 스캐너 실행의 서명을 검증하지 않는다.

## 판정과 검증 범위

- Python 권고가 하나라도 있으면 의존성 감사는 `FAIL`이다. npm의 Critical/High/Moderate 집계는 별도 유지한다.
- 양쪽 감사가 완료되고 모두 통과하면 의존성 검사는 `PASS`다. 한쪽만 있고 실패 항목도 없으면 `NOT_RUN`이다. 관리자 화면은 미확인과 권고 0건을 구분한다.
- 기존 CI 리허설과 npm 감사 경로는 그대로 사용할 수 있다. Python 감사 자료 없이 실행한 기존 CI는 Python 증거를 생성하지 않는다.
- 검증은 합성 보고서의 일치·누락·중복·스킵, 이미지 불일치, 원문 제거 및 관리자 표시를 포함한다. 이번 변경에서 새 외부 스캔을 실행하거나 Day 33의 잔여 패키지를 업그레이드하지 않았다. OS 패키지, 실제 배포 영향, 원격 스테이징과 운영 OIDC는 별도 검증 대상이다. **Production Readiness는 NO-GO**다.

로컬 검증에서 Ruff와 전체 Python 테스트 858개, 프론트엔드 린트·빌드와 Release Evidence 화면 테스트 10개가 통과했다. 감사 CLI의 증거 파일 저장 경로는 합성 보고서로 검증했다.
