import { StateMessage } from "../../components/ui";

export type CheckResult = "PASS" | "FAIL" | "NOT_VERIFIED";

export type SecurityCheck = "PASS" | "FAIL" | "NOT_RUN" | "NOT_APPLICABLE";

export interface SecurityReadinessView {
  dependency_status: SecurityCheck;
  critical_count: number | null;
  high_count: number | null;
  moderate_count: number | null;
  python_advisory_count?: number | null;
  scan_timestamp: string | null;
  authentication_status: SecurityCheck;
  tenant_isolation_status: SecurityCheck;
  secret_exposure_status: SecurityCheck;
  staging_access_status: SecurityCheck;
  release_blockers: string[];
  verification_source: "RELEASE_EVIDENCE" | "PREVIEW";
  production_readiness: "GO" | "NO_GO";
}

export interface ReleaseEvidenceView {
  security_readiness?: SecurityReadinessView;
  environment: "LOCAL" | "TEST" | "STAGING" | "PRODUCTION";
  git_sha: string | null;
  release_state: string;
  local_rehearsal_status: CheckResult;
  remote_deployment_status: "NOT_DEPLOYED" | "DEPLOYED";
  readiness: "READY" | "NOT_READY" | "DEGRADED";
  migration_version: number | null;
  golden_result: CheckResult;
  security_result: CheckResult;
  user_validation_result: CheckResult;
  known_limitations: string[];
  verified_at: string | null;
}

export type EvidenceState =
  | { status: "loading" | "empty" | "error" }
  | { status: "ready" | "partial" | "blocked"; evidence: ReleaseEvidenceView };

export const releaseEvidencePreview: EvidenceState = {
  status: "partial",
  evidence: {
    security_readiness: {
      dependency_status: "NOT_RUN",
      critical_count: null,
      high_count: null,
      moderate_count: null,
      scan_timestamp: null,
      authentication_status: "NOT_RUN",
      tenant_isolation_status: "NOT_RUN",
      secret_exposure_status: "NOT_RUN",
      staging_access_status: "NOT_RUN",
      release_blockers: [],
      verification_source: "PREVIEW",
      production_readiness: "NO_GO",
    },
    environment: "LOCAL",
    git_sha: null,
    release_state: "DRAFT",
    local_rehearsal_status: "NOT_VERIFIED",
    remote_deployment_status: "NOT_DEPLOYED",
    readiness: "NOT_READY",
    migration_version: null,
    golden_result: "NOT_VERIFIED",
    security_result: "NOT_VERIFIED",
    user_validation_result: "NOT_VERIFIED",
    known_limitations: [],
    verified_at: null,
  },
};

export function ReleaseEvidence({ state, preview = false, onRetry }: {
  state: EvidenceState;
  preview?: boolean;
  onRetry?: () => void;
}) {
  return <article className="panel !min-h-0" aria-label="배포 검증 증거">
    <h2>배포 검증 증거</h2>
    {preview && <p className="preview-notice">화면 예시 · 실제 배포 기록 없음</p>}
    {state.status === "loading" && <StateMessage kind="loading" title="배포 증거 조회 중" />}
    {state.status === "empty" && <StateMessage title="기록된 배포 증거가 없습니다" />}
    {state.status === "error" && <StateMessage kind="error" title="배포 증거를 조회하지 못했습니다" onRetry={onRetry} />}
    {state.status === "blocked" && <p role="status">필수 검증 차단</p>}
    {state.status === "partial" && <p role="status">일부 증거 미확인</p>}
    {"evidence" in state && <EvidenceDetails evidence={state.evidence} />}
  </article>;
}

function EvidenceDetails({ evidence }: { evidence: ReleaseEvidenceView }) {
  const fields = [
    ["환경", evidence.environment],
    ["Git SHA", evidence.git_sha],
    ["릴리스 상태", evidence.release_state],
    ["로컬 리허설", evidence.local_rehearsal_status],
    ["원격 배포", evidence.remote_deployment_status],
    ["서비스 준비 상태", evidence.readiness],
    ["마이그레이션", evidence.migration_version],
    ["Golden 검증", evidence.golden_result],
    ["보안 검증", evidence.security_result],
    ["사용자 과업 검증", evidence.user_validation_result],
    ["검증 시각", evidence.verified_at],
  ];
  return <>
    <dl className="grid gap-3 sm:grid-cols-2">{fields.map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd className="break-all">{value ?? "미확인"}</dd></div>,
    )}</dl>
    <SecurityReadiness evidence={evidence.security_readiness} />
    {evidence.known_limitations.length > 0 && <ul>
      {evidence.known_limitations.map((limit) => <li key={limit}>{limit}</li>)}
    </ul>}
  </>;
}
function SecurityReadiness({ evidence }: { evidence?: SecurityReadinessView }) {
  const fields = [
    ["의존성 감사", evidence?.dependency_status ?? "NOT_RUN"],
    ["npm Critical", evidence?.critical_count],
    ["npm High", evidence?.high_count],
    ["npm Moderate", evidence?.moderate_count],
    ["Python 권고", evidence?.python_advisory_count],
    ["감사 시각", evidence?.scan_timestamp],
    ["인증", evidence?.authentication_status ?? "NOT_RUN"],
    ["테넌트 격리", evidence?.tenant_isolation_status ?? "NOT_RUN"],
    ["민감정보 노출", evidence?.secret_exposure_status ?? "NOT_RUN"],
    ["스테이징 접근", evidence?.staging_access_status ?? "NOT_RUN"],
    ["운영 배포 판정", evidence?.verification_source === "RELEASE_EVIDENCE" ? evidence.production_readiness : undefined],
  ];
  return <section aria-label="보안 준비 상태">
    <h3>보안 준비 상태</h3>
    <p>{evidence?.verification_source === "PREVIEW" ? "예시 증거" : evidence ? "서버 검증 증거" : "상세 검증 증거 없음"}</p>
    <dl className="grid gap-3 sm:grid-cols-2">{fields.map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd>{value ?? "미확인"}</dd></div>
    )}</dl>
    {Boolean(evidence?.release_blockers.length) && <ul aria-label="릴리스 차단 사유">
      {evidence?.release_blockers.map((blocker) => <li key={blocker}>{blocker}</li>)}
    </ul>}
  </section>;
}
