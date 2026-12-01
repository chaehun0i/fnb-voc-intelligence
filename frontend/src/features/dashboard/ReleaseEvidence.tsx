import { StateMessage } from "../../components/ui";

export type CheckResult = "PASS" | "FAIL" | "NOT_VERIFIED";

export interface ReleaseEvidenceView {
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
    environment: "LOCAL",
    git_sha: null,
    release_state: "LOCAL_DEV",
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
    {evidence.known_limitations.length > 0 && <ul>
      {evidence.known_limitations.map((limit) => <li key={limit}>{limit}</li>)}
    </ul>}
  </>;
}
