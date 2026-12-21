import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ReleaseEvidence, releaseEvidencePreview } from "./ReleaseEvidence";

it.each([
  ["loading", "배포 증거 조회 중"],
  ["empty", "기록된 배포 증거가 없습니다"],
  ["error", "배포 증거를 조회하지 못했습니다"],
] as const)("renders the %s state", (status, message) => {
  render(<ReleaseEvidence state={{ status }} />);
  expect(screen.getByText(message)).toBeInTheDocument();
});

it("labels mock evidence without promoting release state", () => {
  render(<ReleaseEvidence state={releaseEvidencePreview} preview />);
  expect(screen.getByText("화면 예시 · 실제 배포 기록 없음")).toBeInTheDocument();
  expect(screen.getByText("일부 증거 미확인")).toBeInTheDocument();
  expect(screen.getByText("NOT_DEPLOYED")).toBeInTheDocument();
  expect(screen.getByText("DRAFT")).toBeInTheDocument();
});

it("shows blocked evidence", () => {
  if (!("evidence" in releaseEvidencePreview)) throw new Error("Missing preview evidence");
  render(<ReleaseEvidence state={{ status: "blocked", evidence: releaseEvidencePreview.evidence }} />);
  expect(screen.getByText("필수 검증 차단")).toBeInTheDocument();
});

it("retries the real lookup from the error state", () => {
  const retry = vi.fn();
  render(<ReleaseEvidence state={{ status: "error" }} onRetry={retry} />);
  fireEvent.click(screen.getByRole("button"));
  expect(retry).toHaveBeenCalledOnce();
});

it("does not infer a security pass from legacy evidence", () => {
  if (!("evidence" in releaseEvidencePreview)) throw new Error("Missing preview evidence");
  const evidence = { ...releaseEvidencePreview.evidence, security_result: "PASS" as const };
  delete evidence.security_readiness;
  render(<ReleaseEvidence state={{ status: "partial", evidence }} />);
  expect(screen.getByText("상세 검증 증거 없음")).toBeInTheDocument();
  expect(screen.getAllByText("NOT_RUN")).toHaveLength(5);
  expect(screen.queryByText("GO")).not.toBeInTheDocument();
});

it.each([[null, "미확인"], [0, "0"], [4, "4"]] as const)(
  "shows Python audit coverage independently of npm severity (%s)",
  (python_advisory_count, label) => {
    if (!("evidence" in releaseEvidencePreview) || !releaseEvidencePreview.evidence.security_readiness) {
      throw new Error("Missing preview security evidence");
    }
    const evidence = {
      ...releaseEvidencePreview.evidence,
      security_readiness: {
        ...releaseEvidencePreview.evidence.security_readiness,
        verification_source: "RELEASE_EVIDENCE" as const,
        critical_count: 0,
        python_advisory_count,
      },
    };
    render(<ReleaseEvidence state={{ status: "blocked", evidence }} />);
    const field = screen.getByText("Python 권고").parentElement!;
    expect(within(field).getByText(label)).toBeInTheDocument();
    expect(within(screen.getByText("npm Critical").parentElement!).getByText("0")).toBeInTheDocument();
  },
);
