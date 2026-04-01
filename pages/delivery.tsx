// pages/delivery.tsx
// Gate 3 — Code Review & Delivery Approval
// Shows critic report + full file manifest + file previews.
// User approves → agent12 pushes to GitHub. Reject → pipeline paused.

import { useState, useEffect } from "react";
import { useRouter } from "next/router";
import { getBuildStatus, approveGate } from "../lib";

export default function DeliveryPage() {
  const router = useRouter();
  const { project_id, name } = router.query as { project_id: string; name: string };

  const [status,    setStatus]    = useState<any>(null);
  const [loading,   setLoading]   = useState(true);
  const [approving, setApproving] = useState(false);
  const [feedback,  setFeedback]  = useState("");
  const [preview,   setPreview]   = useState<{ name: string; content: string } | null>(null);
  const [done,      setDone]      = useState<"approved" | "rejected" | null>(null);
  const [error,     setError]     = useState("");

  useEffect(() => {
    if (!project_id) return;
    getBuildStatus(project_id)
      .then(s => { setStatus(s); setLoading(false); })
      .catch(e => { setError(e.message); setLoading(false); });
  }, [project_id]);

  // Collect all generated files from agents 7–11
  const allFiles: Record<string, string> = {};
  const impl = status?.implementation || {};
  for (const key of ["agent7", "agent8", "agent9", "agent10"]) {
    const gf = impl[key]?.generated_files || {};
    Object.assign(allFiles, gf);
  }
  // Agent 11 may have auto-fixed files — override with those
  const criticFiles = status?.critic_review?.generated_files || {};
  Object.assign(allFiles, criticFiles);

  const fileNames = Object.keys(allFiles).sort();
  const totalFiles = fileNames.length;

  // Group by top-level folder
  const groups: Record<string, string[]> = {};
  for (const f of fileNames) {
    const top = f.includes("/") ? f.split("/")[0] : "root";
    if (!groups[top]) groups[top] = [];
    groups[top].push(f);
  }

  // Critic report
  const critic = status?.critic_review || {};
  const overallStatus: string = critic.overall_status || "unknown";
  const dimensions: any[] = critic.dimension_results || [];
  const criticStats = critic.critic_stats || {};

  const statusColor = overallStatus === "pass" ? "#4ade80"
    : overallStatus === "warn" ? "#fbbf24"
    : overallStatus === "fail" ? "#f87171"
    : "#666";

  const statusBg = overallStatus === "pass" ? "rgba(74,222,128,0.06)"
    : overallStatus === "warn" ? "rgba(251,191,36,0.06)"
    : "rgba(248,113,113,0.06)";

  const statusBorder = overallStatus === "pass" ? "rgba(74,222,128,0.2)"
    : overallStatus === "warn" ? "rgba(251,191,36,0.2)"
    : "rgba(248,113,113,0.2)";

  const dimColor = (s: string) =>
    s === "pass" ? "#4ade80" : s === "warn" ? "#fbbf24" : s === "fail" ? "#f87171" : "#555";

  const handleApprove = async () => {
    if (!project_id || approving) return;
    setApproving(true);
    setError("");
    try {
      await approveGate(project_id, true, feedback || "Gate 3 approved — push to GitHub");
      setDone("approved");
      setTimeout(() => {
        router.push(`/build?project_id=${project_id}&name=${encodeURIComponent(name || "")}`);
      }, 1800);
    } catch (e: any) {
      setError(e.message || "Approval failed");
      setApproving(false);
    }
  };

  const handleReject = async () => {
    if (!project_id || approving) return;
    setApproving(true);
    setError("");
    try {
      await approveGate(project_id, false, feedback || "Gate 3 rejected — revisions needed");
      setDone("rejected");
    } catch (e: any) {
      setError(e.message || "Rejection failed");
      setApproving(false);
    }
  };

  if (loading) {
    return (
      <div style={styles.page}>
        <div style={styles.loading}>Loading review data...</div>
      </div>
    );
  }

  if (done === "approved") {
    return (
      <div style={styles.page}>
        <div style={styles.doneCard}>
          <p style={styles.doneIcon}>✓</p>
          <p style={styles.doneTitle}>Approved — pushing to GitHub...</p>
          <p style={styles.doneSub}>Redirecting to build page.</p>
        </div>
      </div>
    );
  }

  if (done === "rejected") {
    return (
      <div style={styles.page}>
        <div style={{ ...styles.doneCard, borderColor: "rgba(248,113,113,0.3)", background: "rgba(248,113,113,0.04)" }}>
          <p style={{ ...styles.doneIcon, color: "#f87171" }}>✗</p>
          <p style={{ ...styles.doneTitle, color: "#f87171" }}>Delivery rejected</p>
          <p style={styles.doneSub}>Pipeline paused. Start a new project to regenerate.</p>
          <button style={styles.newBtn} onClick={() => router.push("/")}>Start new project</button>
        </div>
      </div>
    );
  }

  return (
    <div style={styles.page}>
      {/* Header */}
      <header style={styles.header}>
        <div style={styles.headerLeft}>
          <span style={styles.logoMark}>▲</span>
          <div>
            <h1 style={styles.pageTitle}>Gate 3 — Code Review</h1>
            <p style={styles.projectName}>
              {decodeURIComponent(name || "")} &middot; {project_id}
            </p>
          </div>
        </div>
        <div style={styles.headerRight}>
          <span style={{ ...styles.badge, color: statusColor, borderColor: statusColor + "44", background: statusColor + "11" }}>
            Critic: {overallStatus.toUpperCase()}
          </span>
          <span style={styles.badge2}>{totalFiles} files generated</span>
        </div>
      </header>

      <div style={styles.body}>

        {/* Critic report */}
        <div style={{ ...styles.card, background: statusBg, borderColor: statusBorder }}>
          <div style={styles.cardHeader}>
            <p style={styles.cardTitle}>Adversarial Review</p>
            <span style={{ color: statusColor, fontWeight: 700, fontSize: "13px" }}>
              {criticStats.pass_count || 0} PASS · {criticStats.warn_count || 0} WARN · {criticStats.fail_count || 0} FAIL
            </span>
          </div>

          {dimensions.length > 0 ? (
            <div style={styles.dimGrid}>
              {dimensions.map((d: any) => (
                <div key={d.id} style={{ ...styles.dimBox, borderColor: dimColor(d.status) + "33" }}>
                  <div style={styles.dimHeader}>
                    <span style={styles.dimName}>{d.name}</span>
                    <span style={{ ...styles.dimBadge, color: dimColor(d.status), background: dimColor(d.status) + "15" }}>
                      {d.status.toUpperCase()}
                    </span>
                  </div>
                  {d.findings?.slice(0, 2).map((f: string, i: number) => (
                    <p key={i} style={styles.finding}>· {f.slice(0, 100)}{f.length > 100 ? "…" : ""}</p>
                  ))}
                </div>
              ))}
            </div>
          ) : (
            <p style={styles.noData}>Review data not available</p>
          )}
        </div>

        {/* File manifest */}
        <div style={styles.card}>
          <div style={styles.cardHeader}>
            <p style={styles.cardTitle}>Generated Files ({totalFiles})</p>
            <p style={styles.cardSub}>Click any file to preview</p>
          </div>

          {Object.entries(groups).map(([folder, files]) => (
            <div key={folder} style={styles.folderGroup}>
              <p style={styles.folderLabel}>📁 {folder}/</p>
              <div style={styles.fileList}>
                {files.map(fname => (
                  <button
                    key={fname}
                    style={{
                      ...styles.fileBtn,
                      background: preview?.name === fname ? "#1a2a1a" : "transparent",
                      borderColor: preview?.name === fname ? "#4ade8044" : "#1e1e1e",
                    }}
                    onClick={() => setPreview(
                      preview?.name === fname ? null : { name: fname, content: allFiles[fname] }
                    )}
                  >
                    <span style={styles.fileIcon}>{getFileIcon(fname)}</span>
                    <span style={styles.fileName}>{fname.split("/").pop()}</span>
                    <span style={styles.fileLines}>{countLines(allFiles[fname])} lines</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>

        {/* File preview */}
        {preview && (
          <div style={styles.previewCard}>
            <div style={styles.previewHeader}>
              <p style={styles.previewTitle}>{preview.name}</p>
              <button style={styles.closeBtn} onClick={() => setPreview(null)}>✕</button>
            </div>
            <pre style={styles.previewBody}>{preview.content.slice(0, 4000)}{preview.content.length > 4000 ? "\n\n… (truncated)" : ""}</pre>
          </div>
        )}

        {/* Feedback */}
        <div style={styles.card}>
          <p style={styles.cardTitle}>Feedback (optional)</p>
          <p style={styles.cardSub}>Add notes for the delivery — appears in the audit trail.</p>
          <textarea
            style={styles.textarea}
            placeholder="e.g. Looks good. Minor styling tweaks needed post-deploy."
            value={feedback}
            onChange={e => setFeedback(e.target.value)}
            rows={3}
          />
        </div>

        {/* Error */}
        {error && <p style={styles.errorMsg}>✗ {error}</p>}

        {/* Action buttons */}
        <div style={styles.actions}>
          <div style={styles.actionLeft}>
            <p style={styles.actionTitle}>Ready to push to GitHub?</p>
            <p style={styles.actionSub}>
              Approve to push {totalFiles} files to your GitHub repo.
              Reject to pause the pipeline.
            </p>
          </div>
          <div style={styles.actionBtns}>
            <button
              style={{ ...styles.rejectBtn, opacity: approving ? 0.5 : 1 }}
              onClick={handleReject}
              disabled={approving}
            >
              Reject
            </button>
            <button
              style={{ ...styles.approveBtn, opacity: approving ? 0.6 : 1 }}
              onClick={handleApprove}
              disabled={approving}
            >
              {approving ? "Processing..." : `Approve & Push to GitHub →`}
            </button>
          </div>
        </div>

      </div>
    </div>
  );
}

function getFileIcon(fname: string): string {
  if (fname.endsWith(".py"))   return "🐍";
  if (fname.endsWith(".ts") || fname.endsWith(".tsx")) return "🔷";
  if (fname.endsWith(".js") || fname.endsWith(".jsx")) return "🟨";
  if (fname.endsWith(".sql"))  return "🗄️";
  if (fname.endsWith(".yml") || fname.endsWith(".yaml")) return "⚙️";
  if (fname.endsWith(".json")) return "📋";
  if (fname.endsWith(".md"))   return "📝";
  if (fname.endsWith(".sh"))   return "🔧";
  if (fname.includes("Docker")) return "🐳";
  if (fname.endsWith(".css") || fname.endsWith(".scss")) return "🎨";
  return "📄";
}

function countLines(content: string): number {
  if (!content) return 0;
  return content.split("\n").length;
}

const styles: Record<string, React.CSSProperties> = {
  page:         { minHeight: "100vh", background: "#0a0a0a", color: "#f0f0f0", fontFamily: "'DM Sans', 'Inter', sans-serif" },
  loading:      { display: "flex", alignItems: "center", justifyContent: "center", height: "100vh", color: "#555", fontSize: "14px" },
  header:       { display: "flex", alignItems: "center", justifyContent: "space-between", padding: "20px 32px", borderBottom: "1px solid #1a1a1a", background: "#0d0d0d" },
  headerLeft:   { display: "flex", alignItems: "center", gap: "16px" },
  headerRight:  { display: "flex", alignItems: "center", gap: "10px" },
  logoMark:     { fontSize: "22px", color: "#4ade80" },
  pageTitle:    { fontSize: "18px", fontWeight: "600", margin: "0 0 2px", color: "#fff" },
  projectName:  { fontSize: "12px", color: "#444", margin: 0, fontFamily: "monospace" },
  badge:        { fontSize: "12px", fontWeight: "600", padding: "4px 10px", borderRadius: "6px", border: "1px solid" },
  badge2:       { fontSize: "12px", color: "#555", padding: "4px 10px", borderRadius: "6px", border: "1px solid #1e1e1e", background: "#111" },
  body:         { maxWidth: "860px", margin: "0 auto", padding: "32px 24px", display: "flex", flexDirection: "column", gap: "20px" },
  card:         { background: "#111", border: "1px solid #1e1e1e", borderRadius: "14px", padding: "24px 28px" },
  cardHeader:   { display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "18px" },
  cardTitle:    { fontSize: "15px", fontWeight: "600", color: "#e0e0e0", margin: 0 },
  cardSub:      { fontSize: "12px", color: "#444", margin: "4px 0 0" },
  noData:       { fontSize: "13px", color: "#333", margin: 0 },
  dimGrid:      { display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: "12px" },
  dimBox:       { background: "#0d0d0d", border: "1px solid", borderRadius: "10px", padding: "14px" },
  dimHeader:    { display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "8px" },
  dimName:      { fontSize: "13px", fontWeight: "600", color: "#ccc" },
  dimBadge:     { fontSize: "10px", fontWeight: "700", padding: "2px 7px", borderRadius: "4px", letterSpacing: "0.05em" },
  finding:      { fontSize: "11px", color: "#555", margin: "3px 0 0", lineHeight: "1.4" },
  folderGroup:  { marginBottom: "16px" },
  folderLabel:  { fontSize: "11px", color: "#444", fontFamily: "monospace", marginBottom: "6px", textTransform: "uppercase", letterSpacing: "0.08em" },
  fileList:     { display: "flex", flexDirection: "column", gap: "3px" },
  fileBtn:      { display: "flex", alignItems: "center", gap: "8px", padding: "8px 12px", background: "transparent", border: "1px solid #1e1e1e", borderRadius: "8px", cursor: "pointer", textAlign: "left", transition: "background 0.15s, border-color 0.15s" },
  fileIcon:     { fontSize: "14px", flexShrink: 0 },
  fileName:     { fontSize: "13px", color: "#bbb", fontFamily: "monospace", flex: 1 },
  fileLines:    { fontSize: "11px", color: "#333", fontFamily: "monospace", flexShrink: 0 },
  previewCard:  { background: "#080808", border: "1px solid #1e1e1e", borderRadius: "14px", overflow: "hidden" },
  previewHeader:{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 16px", borderBottom: "1px solid #111" },
  previewTitle: { fontSize: "12px", color: "#555", fontFamily: "monospace", margin: 0 },
  closeBtn:     { background: "none", border: "none", color: "#444", cursor: "pointer", fontSize: "14px", padding: "0 4px" },
  previewBody:  { fontSize: "12px", fontFamily: "monospace", color: "#888", padding: "16px", overflowX: "auto", maxHeight: "400px", overflowY: "auto", margin: 0, lineHeight: "1.5", whiteSpace: "pre" },
  textarea:     { width: "100%", background: "#0d0d0d", border: "1px solid #1e1e1e", borderRadius: "8px", color: "#ccc", fontSize: "13px", padding: "10px 12px", resize: "vertical", marginTop: "10px", fontFamily: "inherit", boxSizing: "border-box" },
  errorMsg:     { fontSize: "13px", color: "#f87171", background: "rgba(248,113,113,0.06)", border: "1px solid rgba(248,113,113,0.2)", borderRadius: "8px", padding: "10px 14px" },
  actions:      { background: "#111", border: "1px solid #1e3a24", borderRadius: "14px", padding: "24px 28px", display: "flex", alignItems: "center", justifyContent: "space-between", gap: "24px" },
  actionLeft:   { flex: 1 },
  actionTitle:  { fontSize: "15px", fontWeight: "600", color: "#e0e0e0", margin: "0 0 4px" },
  actionSub:    { fontSize: "13px", color: "#555", margin: 0, lineHeight: "1.5" },
  actionBtns:   { display: "flex", gap: "12px", flexShrink: 0 },
  rejectBtn:    { background: "transparent", border: "1px solid #333", borderRadius: "10px", padding: "12px 20px", fontSize: "14px", fontWeight: "600", color: "#888", cursor: "pointer" },
  approveBtn:   { background: "#4ade80", border: "none", borderRadius: "10px", padding: "12px 24px", fontSize: "14px", fontWeight: "600", color: "#0a0a0a", cursor: "pointer" },
  doneCard:     { maxWidth: "480px", margin: "120px auto", background: "#0c1a0f", border: "1px solid #1e3a24", borderRadius: "16px", padding: "48px", textAlign: "center" },
  doneIcon:     { fontSize: "48px", color: "#4ade80", margin: "0 0 16px" },
  doneTitle:    { fontSize: "20px", fontWeight: "600", color: "#4ade80", margin: "0 0 8px" },
  doneSub:      { fontSize: "14px", color: "#555", margin: "0 0 24px" },
  newBtn:       { background: "#1a1a1a", border: "1px solid #2a2a2a", borderRadius: "10px", padding: "12px 24px", fontSize: "14px", color: "#888", cursor: "pointer" },
};
