// pages/report.tsx
// Final report page - shows build summary and download options

import { useState, useEffect } from "react";
import { useRouter } from "next/router";

interface ProjectReport {
  project_id: string;
  project_name: string;
  status: string;
  requirements_count: number;
  files_generated: number;
  tests_passed: number;
  cost_usd: number;
  duration_seconds: number;
  github_url: string;
  audit_trail_url?: string;
  agent_timings?: Record<string, number>;
}

export default function ReportPage() {
  const router = useRouter();
  const { project_id, name } = router.query as { project_id: string; name: string };

  const [report, setReport] = useState<ProjectReport | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!project_id) return;
    fetchReport();
  }, [project_id]);

  const fetchReport = async () => {
    try {
      const res = await fetch(`/api/projects/${project_id}`);
      const data = await res.json();
      setReport({
        project_id: data.project_id,
        project_name: data.project_name,
        status: data.status,
        requirements_count: data.requirements_count || 0,
        files_generated: data.files_count || 0,
        tests_passed: data.tests_passed || 0,
        cost_usd: data.cost_usd || 0,
        duration_seconds: Math.floor((new Date(data.completed_at || Date.now()).getTime() - new Date(data.created_at).getTime()) / 1000),
        github_url: data.github_url || "",
        audit_trail_url: data.audit_trail_path,
      });
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  const formatDuration = (seconds: number): string => {
    const m = Math.floor(seconds / 60);
    const s = seconds % 60;
    return m > 0 ? `${m}m ${s}s` : `${s}s`;
  };

  if (loading) {
    return (
      <div style={styles.page}>
        <div style={styles.loadingCard}>
          <div style={styles.spinner} />
          <p style={styles.loadingTitle}>Loading Report</p>
        </div>
      </div>
    );
  }

  return (
    <div style={styles.page}>
      <header style={styles.header}>
        <div style={styles.headerLeft}>
          <button style={styles.backBtn} onClick={() => router.push("/")}>← Back</button>
          <div>
            <h1 style={styles.pageTitle}>Build Report</h1>
            <p style={styles.projectName}>{report?.project_name || decodeURIComponent(name || "")}</p>
          </div>
        </div>
      </header>

      <div style={styles.body}>
        {/* Success Banner */}
        <div style={styles.successBanner}>
          <span style={styles.successIcon}>✓</span>
          <div>
            <h2 style={styles.successTitle}>Build Complete</h2>
            <p style={styles.successSub}>
              Your application has been generated and is ready for deployment.
            </p>
          </div>
        </div>

        {/* Stats Grid */}
        <div style={styles.statsGrid}>
          <div style={styles.statCard}>
            <span style={styles.statValue}>{report?.requirements_count || 0}</span>
            <span style={styles.statLabel}>Requirements</span>
          </div>
          <div style={styles.statCard}>
            <span style={styles.statValue}>{report?.files_generated || 0}</span>
            <span style={styles.statLabel}>Files Generated</span>
          </div>
          <div style={styles.statCard}>
            <span style={styles.statValue}>{report?.tests_passed || 0}</span>
            <span style={styles.statLabel}>Tests Passed</span>
          </div>
          <div style={styles.statCard}>
            <span style={styles.statValue}>${(report?.cost_usd || 0).toFixed(4)}</span>
            <span style={styles.statLabel}>Total Cost</span>
          </div>
          <div style={styles.statCard}>
            <span style={styles.statValue}>{formatDuration(report?.duration_seconds || 0)}</span>
            <span style={styles.statLabel}>Build Time</span>
          </div>
          <div style={styles.statCard}>
            <span style={styles.statValue}>{report?.status}</span>
            <span style={styles.statLabel}>Status</span>
          </div>
        </div>

        {/* Actions */}
        <div style={styles.actionsCard}>
          <h3 style={styles.actionsTitle}>Download & Access</h3>
          <div style={styles.actionsGrid}>
            {report?.github_url && (
              <a href={report.github_url} target="_blank" rel="noreferrer" style={styles.actionLink}>
                <span style={styles.actionIcon}>📦</span>
                <span style={styles.actionText}>View on GitHub</span>
              </a>
            )}
            {report?.audit_trail_url && (
              <a href={report.audit_trail_url} target="_blank" rel="noreferrer" style={styles.actionLink}>
                <span style={styles.actionIcon}>📋</span>
                <span style={styles.actionText}>Audit Trail</span>
              </a>
            )}
            <button style={styles.actionLink} onClick={() => router.push("/")}>
              <span style={styles.actionIcon}>➕</span>
              <span style={styles.actionText}>New Project</span>
            </button>
          </div>
        </div>

        {/* What's Next */}
        <div style={styles.nextCard}>
          <h3 style={styles.nextTitle}>What's Next?</h3>
          <ul style={styles.nextList}>
            <li>Clone the repository and review the generated code</li>
            <li>Configure your environment variables in .env</li>
            <li>Run <code style={styles.code}>npm install</code> and <code style={styles.code}>npm run dev</code></li>
            <li>Deploy to your preferred hosting platform</li>
            <li>Share feedback to help us improve Aakaar</li>
          </ul>
        </div>
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  page: { minHeight: "100vh", background: "#0a0a0a", color: "#f0f0f0", fontFamily: "'DM Sans', sans-serif" },
  header: { display: "flex", alignItems: "center", padding: "24px 32px", borderBottom: "1px solid #1a1a1a", background: "#0d0d0d" },
  headerLeft: { display: "flex", alignItems: "center", gap: "20px" },
  backBtn: { background: "transparent", border: "1px solid #2a2a2a", color: "#888", padding: "8px 14px", borderRadius: "8px", cursor: "pointer", fontSize: "13px" },
  pageTitle: { fontSize: "20px", fontWeight: "600", margin: "0 0 2px", color: "#fff" },
  projectName: { fontSize: "13px", color: "#555", margin: 0 },
  body: { maxWidth: "800px", margin: "0 auto", padding: "32px 24px", display: "flex", flexDirection: "column", gap: "24px" },
  successBanner: { display: "flex", alignItems: "flex-start", gap: "16px", padding: "24px", background: "#0c1a0f", border: "1px solid #1e3a24", borderRadius: "14px" },
  successIcon: { fontSize: "32px", color: "#4ade80", lineHeight: 1 },
  successTitle: { fontSize: "20px", fontWeight: "600", color: "#4ade80", margin: "0 0 4px" },
  successSub: { fontSize: "14px", color: "#557a5f", margin: 0 },
  statsGrid: { display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: "16px" },
  statCard: { background: "#111", border: "1px solid #1e1e1e", borderRadius: "12px", padding: "20px", textAlign: "center" },
  statValue: { display: "block", fontSize: "28px", fontWeight: "700", color: "#fff", marginBottom: "4px" },
  statLabel: { fontSize: "12px", color: "#666", textTransform: "uppercase", letterSpacing: "0.05em" },
  actionsCard: { background: "#111", border: "1px solid #1e1e1e", borderRadius: "14px", padding: "24px" },
  actionsTitle: { fontSize: "16px", fontWeight: "600", margin: "0 0 16px", color: "#e0e0e0" },
  actionsGrid: { display: "flex", gap: "12px", flexWrap: "wrap" },
  actionLink: { display: "flex", alignItems: "center", gap: "10px", padding: "14px 20px", background: "#0d0d0d", border: "1px solid #1a1a1a", borderRadius: "10px", textDecoration: "none", color: "#e0e0e0", cursor: "pointer", fontSize: "14px" },
  actionIcon: { fontSize: "20px" },
  actionText: { color: "#888" },
  nextCard: { background: "#111", border: "1px solid #1e1e1e", borderRadius: "14px", padding: "24px" },
  nextTitle: { fontSize: "16px", fontWeight: "600", margin: "0 0 16px", color: "#e0e0e0" },
  nextList: { margin: 0, padding: "0 0 0 20px", display: "flex", flexDirection: "column", gap: "8px" },
  code: { background: "#1a1a1a", padding: "2px 6px", borderRadius: "4px", fontSize: "13px", fontFamily: "monospace" },
  loadingCard: { maxWidth: "420px", margin: "120px auto", textAlign: "center", padding: "48px 32px", background: "#111", border: "1px solid #1e1e1e", borderRadius: "16px" },
  spinner: { width: "40px", height: "40px", border: "2px solid #1e1e1e", borderTop: "2px solid #4ade80", borderRadius: "50%", animation: "spin 1s linear infinite", margin: "0 auto 24px" },
  loadingTitle: { fontSize: "18px", fontWeight: "600", color: "#e0e0e0", margin: 0 },
};
