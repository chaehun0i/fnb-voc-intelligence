# Day 35 — OIDC Access Token 인증 경계

## 현재 기준

기준 main은 Day 34 PR #71의 병합 커밋 `26c2ea3cbe7e607863beccc3470d04d65d656a68`이다. Day 34 CI는 5개 작업을 통과했다. [Day 34 CI](https://github.com/chaehun0i/fnb-voc-intelligence/actions/runs/50886593229)

Day 34에서 격리 스테이징 이미지의 Python 감사 보고서를 Release Evidence에 연결했다. Day 35는 기존 `IdentityProvider` 포트에 외부 신원 검증을 추가하고, API에서 기존 권한 규칙을 그대로 적용하는지 합성 데이터로 검증한다. 원격 스테이징과 운영 환경의 시작 차단은 유지한다.

설계 근거는 ServIQ v0.6의 `30_Identity_OIDC_SSO_Principal_인증계약`과 `27_ProductionReadiness_최종체크리스트`다.

## 인증과 권한

1. [RFC 9068](https://www.rfc-editor.org/rfc/rfc9068.html) 기반의 제한된 프로파일만 사용한다. [PyJWT](https://pyjwt.readthedocs.io/en/stable/api.html)로 고정 공개키의 RS256 서명, 발급자, API 대상, 만료와 발급 시간을 검증한다. `nbf`가 있다면 해당 시간도 검증한다. 허용한 `client_id`, `jti`, `sub`, Access Token 유형(`at+jwt` 또는 `application/at+jwt`)이 필요하다. ID Token으로 API를 인증하지 않는다.
2. 설정된 발급자에서 검증된 subject만 서버의 활성 멤버십에 매핑한다. 조직, 역할, 매장 범위는 토큰이나 요청 헤더가 아닌 멤버십에서 가져온다. 외부 신원 하나는 조직 하나에 연결된다. 기존 테넌트·매장·역할·멱등성 검사와 API 경로는 그대로다.
3. 누락되거나 유효하지 않은 자격 증명은 401, 활성 멤버십이 없는 유효 외부 신원은 403이다. API가 토큰, 원본 클레임, 설정 값 또는 라이브러리 예외를 오류 본문에 복사하지 않는다.
4. 키는 서버에 고정된 스냅샷에서만 조회한다. 요청이 제공한 키나 URL을 사용하지 않으며 검증 중 IdP로 요청하지 않는다. 설정이 잘못되거나 일치하는 키가 없어도 기존 로컬 계정으로 돌아가지 않는다.

## 로컬·테스트 설정

`SERVIQ_ENV=local` 또는 `test`에서만 `SERVIQ_IDENTITY_PROVIDER=oidc`를 선택할 수 있다. 기본 공급자는 바뀌지 않았다. `SERVIQ_OIDC_CONFIGURATION`은 API 프로세스가 읽는 JSON 객체다. 실제 키·토큰·멤버십 값을 저장소에 넣지 않는다.

| 필드 | 의미 |
| --- | --- |
| `issuer`, `audience`, `client_id` | 허용할 단일 HTTPS 발급자, API 대상, 클라이언트 |
| `keys` | 발급자에서 신뢰된 경로로 확보한 RSA 서명 검증용 공개 JWK 1~8개. `kid`, `kty`, `n`, `e` 필수. `alg`, `use`, `key_ops`는 각각 `RS256`, `sig`, `["verify"]`만 허용 |
| `memberships` | 서버가 설정한 `subject`, `principal_id`, `tenant_id`, `roles`, `store_scope`, `active` 배열. `store_scope: []`는 기존 역할 규칙을 따른다. 매장 제한이 필요한 계정에는 허용 매장을 명시한다. |

검증에 사용하는 RSA 공개키 길이는 2048~4096비트다. 로컬 설정의 키와 멤버십 변경은 API 재시작 후 반영된다. 설정 없이 오프라인 검증을 재현하려면 저장소 루트에서 `uv run --extra dev pytest backend/tests/test_oidc_identity.py`를 실행한다. 테스트가 만든 임시 키와 합성 멤버십만 사용한다.

## 검증 범위

- 서명과 토큰 프로파일, 발급자·대상·클라이언트 불일치, 만료·발급·사용 가능 시간, 활성 멤버십과 테넌트·매장·역할 경계를 확인한다.
- 실제 FastAPI 진입 경로에서 기본 계정으로의 fallback이 없고, 쓰기 요청의 멱등성 요구와 원격·운영 배포 차단이 유지되는지 검증한다.
- 신뢰된 발급자의 Discovery/JWKS 갱신과 키 순환, Authorization Code + PKCE, 브라우저 만료 UX 및 실제 IdP 로그인은 공급자와 격리 검증 환경이 정해진 뒤 검증한다.

로컬 검증: OIDC 계약 테스트 26개 및 전체 Python 테스트 884개 통과, Ruff와 루트·백엔드 lockfile 일치 확인. 원격 CI, Compose, 실제 IdP 통합 테스트는 이 검증에 포함하지 않았다.

## 상태

이 범위는 API의 로컬·테스트용 서명 검증과 고정 멤버십 연결이다. 운영 IdP, 실시간 권한 회수, 원격 스테이징 배포 및 실제 사용자 검증은 완료되지 않았다. Python 의존성 승격 차단은 독립된 게이트로 유지한다. 운영 준비 판정은 **NO-GO**다.
