import { readFile } from "node:fs/promises";

export function inventory(audit, lock) {
  if (audit.error || !audit.metadata?.vulnerabilities || !audit.vulnerabilities) {
    throw new Error("INVALID_NPM_AUDIT");
  }
  return Object.entries(audit.vulnerabilities).flatMap(([name, result]) =>
    result.nodes.map((path) => ({
      package: name,
      installed_version: lock.packages[path]?.version ?? null,
      affected_range: result.range,
      severity: result.severity,
      advisory_id: result.via.flatMap((entry) => {
        if (typeof entry === "string") return [];
        const advisory = entry.url?.match(/GHSA-[a-z0-9-]+/i)?.[0];
        return advisory ? [advisory] : [String(entry.source)];
      }),
      dependency_path: path,
      direct_or_transitive: result.isDirect ? "direct" : "transitive",
      fix_available: Boolean(result.fixAvailable),
      breaking_change_risk: result.fixAvailable
        ? Boolean(result.fixAvailable.isSemVerMajor) : null,
    })),
  );
}

try {
  const [auditPath, lockPath] = process.argv.slice(2);
  if (!auditPath || !lockPath) throw new Error("MISSING_AUDIT_INPUT");
  const [audit, lock] = await Promise.all([auditPath, lockPath].map(async (path) =>
    JSON.parse(await readFile(path, "utf8")),
  ));
  console.log(JSON.stringify({
    status: "COMPLETED",
    counts: audit.metadata.vulnerabilities,
    findings: inventory(audit, lock),
  }));
} catch {
  console.log(JSON.stringify({ status: "ERROR", counts: null, findings: [] }));
  process.exitCode = 2;
}
