import { useState } from "react";
import { Button } from "../../components/ui";
import { apiBaseUrl, authHeaders } from "../../shared/api";
import { ReleaseEvidence, type EvidenceState, type ReleaseEvidenceView } from "./ReleaseEvidence";

export function ReleaseEvidencePanel() {
  const [state, setState] = useState<EvidenceState | null>(null);
  async function load() {
    setState({ status: "loading" });
    try {
      const response = await fetch(apiBaseUrl + "/release-evidence", {
        headers: authHeaders(), cache: "no-store",
      });
      if (!response.ok) throw new Error("RELEASE_EVIDENCE_UNAVAILABLE");
      const evidence: ReleaseEvidenceView | null = await response.json();
      if (evidence === null) {
        setState({ status: "empty" });
        return;
      }
      if (evidence.environment !== "STAGING" || evidence.release_state !== "DRAFT"
          || evidence.remote_deployment_status !== "NOT_DEPLOYED" || !Array.isArray(evidence.known_limitations)) {
        throw new Error("INVALID_RELEASE_EVIDENCE");
      }
      const status = (evidence.local_rehearsal_status === "FAIL" || evidence.security_readiness?.production_readiness === "NO_GO") ? "blocked"
        : evidence.local_rehearsal_status === "PASS" ? "ready" : "partial";
      setState({ status, evidence });
    } catch {
      setState({ status: "error" });
    }
  }

  return state
    ? <ReleaseEvidence state={state} onRetry={load} />
    : <Button onClick={load}>배포 검증 증거 조회</Button>;
}
