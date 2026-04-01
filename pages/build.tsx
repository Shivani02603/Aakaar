// pages/build.tsx
// Screen 3: Live build progress — polls API every 2 seconds
// Handles gates 2 and 3 (architecture + delivery approval)

import { useState, useEffect, useRef } from "react";
import { useRouter } from "next/router";
import { getBuildStatus, approveGate } from "../lib";

export default function BuildPage() {
  const router = useRouter();
  const { project_id, name } = router.query as { project_id: string; name: string };

  const [status,   setStatus]   = useState<any>(null);
  const [logs,     setLogs]     = useState<string[]>([]);
  const [elapsed,  setElapsed]  = useState(0);
  const [done,     setDone]     = useState(false);
  const [approving, setApproving] = useState(false);
  const logsRef  = useRef<HTMLDivElement>(null);
  const startRef = useRef(Date.now());

  useEffect(() => {
    const t = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startRef.current) / 1000));
    }, 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    if (!project_id) return;
    let cancelled = false;

    const poll = async () => {
      while (!cancelled) {
        try {
          const s = await getBuildStatus(project_id);
          if (cancelled) return;
          setStatus(s);
          appendLog(s);

          if (["completed", "failed"].includes(s.status)) {
            setDone(true);
            return;
          }
          // Gate 3 (code review) — redirect to dedicated delivery review page
          if (s.status === "waiting_approval" && s.gate?.type === "gate_3") {
            router.push(`/delivery?project_id=${project_id}&name=${encodeURIComponent(name || "")}`);
            return;
          }
          // Keep polling even during waiting_approval so the page stays fresh
          await sleep(3000);
        } catch (e: any) {
          if (cancelled) return;
          appendLog({ status: "error", error: e.message });
          await sleep(4000);
        }
      }
    };

    poll();
    return () => { cancelled = true; };
  }, [project_id]);

  useEffect(() => {
    if (logsRef.current) {
      logsRef.current.scrollTop = logsRef.current.scrollHeight;
    }
  }, [logs]);

  const appendLog = (s: any) => {
    const time = new Date().toLocaleTimeString("en-US", { hour12: false });
    const msgs: string[] = [];

    if (s.status === "running") {
      const agent = s.current_agent?.name || s.current_agent?.id || "pipeline";
      msgs.push(`[${time}] Running: ${agent}`);
      if (s.progress) msgs.push(`[${time}] Progress: ${s.progress}%`);
    }
    if (s.status === "waiting_approval") {
      const gateLabel = s.gate?.type === "gate_2" ? "Architecture" : "Delivery";
      msgs.push(`[${time}] ⏸ Waiting for ${gateLabel} approval`);
    }
    if (s.status === "completed") {
      msgs.push(`[${time}] ✓ Pipeline completed`);
      if (s.github_url) msgs.push(`[${time}] ✓ Code pushed to GitHub`);
    }
    if (s.status === "failed" && s.error) {
      msgs.push(`[${time}] ✗ ${s.error}`);
    }
    if (msgs.length) setLogs(prev => [...prev.slice(-100), ...msgs]);
  };

  const handleApproveGate = async () => {
    if (!project_id || approving) return;
    setApproving(true);
    try {
      await approveGate(project_id, true, "Approved from build page");
      appendLog({ status: "running", current_agent: { name: "Resuming pipeline..." } });
    } catch (e: any) {
      appendLog({ status: "error", error: e.message });
    } finally {
      setApproving(false);
    }
  };

  const isComplete  = status?.status === "completed";
  const isFailed    = status?.status === "failed";
  const isWaiting   = status?.status === "waiting_approval";
  const progress    = isComplete ? 100 : isFailed ? 0 : status?.progress || 5;
  const gateLabel   = status?.gate?.type === "gate_2" ? "Architecture" : "Delivery";

  const reqCount    = Array.isArray(status?.requirements?.functional_requirements)
    ? status.requirements.functional_requirements.length
    : 0;
  const filesCount  = status?.implementation
    ? Object.values(status.implementation as Record<string, any>)
        .reduce((n: number, v: any) => n + (v?.files_count || 0), 0)
    : 0;
  const elapsed_str = formatElapsed(elapsed);

  const agentName = typeof status?.current_agent === "object"
    ? status.current_agent?.name || status.current_agent?.id || ""
    : status?.current_agent || "";

  const statusLabel = isComplete
    ? "Pipeline complete"
    : isFailed
    ? "Pipeline failed"
    : isWaiting
    ? `Awaiting ${gateLabel} approval`
    : agentName
    ? `Running: ${agentName}`
    : "Running pipeline...";

  const dotColor = isComplete ? "#4ade80" : isFailed ? "#f87171" : isWaiting ? "#fbbf24" : "#60a5fa";

  return (
    <div style={styles.page}>
      <header style={styles.header}>
        <div style={styles.headerLeft}>
          <span style={styles.logoMark}>▲</span>
          <div>
            <h1 style={styles.pageTitle}>
              {isComplete ? "Build Complete" : isFailed ? "Build Failed" : "Building..."}
            </h1>
            <p style={styles.projectName}>
              {decodeURIComponent(name || "")} &middot; {project_id}
            </p>
          </div>
        </div>
        <p style={styles.elapsed}>{elapsed_str}</p>
      </header>

      <div style={styles.body}>
        {/* Progress card */}
        <div style={styles.progressCard}>
          <div style={styles.statusRow}>
            <span style={{
              ...styles.statusDot,
              background: dotColor,
              boxShadow: !done && !isWaiting ? `0 0 8px ${dotColor}` : "none",
              animation: !done && !isWaiting ? "pulse-dot 1.5s ease-in-out infinite" : "none",
            }} />
            <span style={styles.statusLabel}>{statusLabel}</span>
          </div>

          <div style={styles.progressTrack}>
            <div style={{
              ...styles.progressFill,
              width: `${progress}%`,
              background: isFailed ? "#f87171" : "#4ade80",
              transition: "width 0.8s ease",
            }} />
          </div>
          <div style={styles.progressPct}>{progress}%</div>

          <div style={styles.statsGrid}>
            <StatBox label="Requirements" value={reqCount} icon="📋" />
            <StatBox label="Files generated" value={filesCount} icon="📄" highlight={isComplete} />
            <StatBox label="Progress" value={`${progress}%`} icon="⚡" highlight={isComplete} />
            <StatBox
              label="Cost"
              value={`$${(status?.cost_usd || 0).toFixed(4)}`}
              icon="💰"
            />
          </div>
        </div>

        {/* Gate approval card */}
        {isWaiting && (
          <div style={styles.gateCard}>
            <p style={styles.gateTitle}>⏸ {gateLabel} Review Required</p>
            <p style={styles.gateSub}>
              The pipeline has paused for your review before proceeding.
            </p>
            <button
              style={{ ...styles.approveBtn, opacity: approving ? 0.6 : 1 }}
              onClick={handleApproveGate}
              disabled={approving}
            >
              {approving ? "Approving..." : `Approve ${gateLabel} & Continue →`}
            </button>
          </div>
        )}

        {/* Log output */}
        <div style={styles.logCard}>
          <p style={styles.logTitle}>Pipeline log</p>
          <div style={styles.logBody} ref={logsRef}>
            {logs.length === 0 ? (
              <p style={styles.logEmpty}>Waiting for pipeline to start...</p>
            ) : (
              logs.map((line, idx) => (
                <p key={idx} style={{
                  ...styles.logLine,
                  color: line.includes("✓") ? "#4ade80"
                       : line.includes("✗") ? "#f87171"
                       : line.includes("⚠") ? "#fbbf24"
                       : line.includes("⏸") ? "#fbbf24"
                       : "#666",
                }}>
                  {line}
                </p>
              ))
            )}
            {!done && !isWaiting && <p style={styles.logCursor}>▋</p>}
          </div>
        </div>

        {/* Warnings */}
        {status?.warnings && status.warnings.length > 0 && (
          <div style={styles.warningsCard}>
            <p style={styles.warningsTitle}>⚠ Warnings</p>
            {status.warnings.map((w: string, i: number) => (
              <p key={i} style={styles.warningLine}>{w}</p>
            ))}
          </div>
        )}

        {/* Complete state */}
        {isComplete && (
          <div style={styles.completeCard}>
            <div style={styles.completeHeader}>
              <span style={styles.completeIcon}>✓</span>
              <div>
                <p style={styles.completeTitle}>Your application is ready</p>
                <p style={styles.completeSub}>
                  {reqCount} requirements processed &middot; {filesCount} files generated
                </p>
              </div>
            </div>
            <div style={styles.completeActions}>
              {status?.github_url ? (
                <a href={status.github_url} target="_blank" rel="noreferrer" style={styles.primaryBtn}>
                  View on GitHub →
                </a>
              ) : (
                <p style={styles.noGithub}>GitHub not configured — documents generated locally</p>
              )}
              <button style={styles.secondaryBtn} onClick={() => router.push("/")}>
                Start new project
              </button>
            </div>
          </div>
        )}

        {/* Failed state */}
        {isFailed && (
          <div style={styles.failedCard}>
            <p style={styles.failedTitle}>✗ Pipeline failed</p>
            <p style={styles.failedMsg}>{status?.error || "An unexpected error occurred"}</p>
            <div style={styles.failedActions}>
              <button style={styles.retryBtn} onClick={() => router.push(`/review?project_id=${project_id}&name=${name}`)}>
                Review requirements
              </button>
              <button style={styles.newBtn} onClick={() => router.push("/")}>
                Start over
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function StatBox({ label, value, icon, highlight = false }: {
  label: string; value: string | number; icon: string; highlight?: boolean;
}) {
  return (
    <div style={{ ...styles.statBox, ...(highlight ? styles.statBoxHighlight : {}) }}>
      <span style={styles.statIcon}>{icon}</span>
      <span style={{ ...styles.statValue, color: highlight ? "#4ade80" : "#e0e0e0" }}>{value}</span>
      <span style={styles.statLabel2}>{label}</span>
    </div>
  );
}

function formatElapsed(s: number): string {
  const m = Math.floor(s / 60);
  const sec = s % 60;
  return m > 0 ? `${m}m ${sec.toString().padStart(2, "0")}s` : `${sec}s`;
}

function sleep(ms: number) { return new Promise(r => setTimeout(r, ms)); }

const styles: Record<string, React.CSSProperties> = {
  page:           { minHeight: "100vh", background: "#0a0a0a", color: "#f0f0f0", fontFamily: "'DM Sans', 'Inter', sans-serif" },
  header:         { display: "flex", alignItems: "center", justifyContent: "space-between", padding: "20px 32px", borderBottom: "1px solid #1a1a1a", background: "#0d0d0d" },
  headerLeft:     { display: "flex", alignItems: "center", gap: "16px" },
  logoMark:       { fontSize: "22px", color: "#4ade80" },
  pageTitle:      { fontSize: "18px", fontWeight: "600", margin: "0 0 2px", color: "#fff" },
  projectName:    { fontSize: "12px", color: "#444", margin: 0, fontFamily: "monospace" },
  elapsed:        { fontSize: "14px", color: "#555", fontFamily: "monospace", margin: 0 },
  body:           { maxWidth: "720px", margin: "0 auto", padding: "32px 24px", display: "flex", flexDirection: "column", gap: "20px" },
  progressCard:   { background: "#111", border: "1px solid #1e1e1e", borderRadius: "14px", padding: "28px" },
  statusRow:      { display: "flex", alignItems: "center", gap: "10px", marginBottom: "20px" },
  statusDot:      { width: "10px", height: "10px", borderRadius: "50%", flexShrink: 0 },
  statusLabel:    { fontSize: "15px", fontWeight: "500", color: "#e0e0e0" },
  progressTrack:  { height: "4px", background: "#1e1e1e", borderRadius: "2px", overflow: "hidden", marginBottom: "8px" },
  progressFill:   { height: "100%", borderRadius: "2px" },
  progressPct:    { fontSize: "12px", color: "#444", textAlign: "right", marginBottom: "24px", fontFamily: "monospace" },
  statsGrid:      { display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: "12px" },
  statBox:        { background: "#0d0d0d", borderRadius: "10px", border: "1px solid #1a1a1a", padding: "14px", display: "flex", flexDirection: "column", alignItems: "center", gap: "4px", textAlign: "center", transition: "border-color 0.3s" },
  statBoxHighlight: { borderColor: "#2d4a35", background: "#0d150f" },
  statIcon:       { fontSize: "20px" },
  statValue:      { fontSize: "20px", fontWeight: "700", lineHeight: "1" },
  statLabel2:     { fontSize: "10px", color: "#444", textTransform: "uppercase", letterSpacing: "0.06em" },
  gateCard:       { background: "rgba(251,191,36,0.05)", border: "1px solid rgba(251,191,36,0.3)", borderRadius: "14px", padding: "24px 28px" },
  gateTitle:      { fontSize: "16px", fontWeight: "600", color: "#fbbf24", margin: "0 0 8px" },
  gateSub:        { fontSize: "13px", color: "#a08040", margin: "0 0 20px", lineHeight: "1.5" },
  approveBtn:     { background: "#fbbf24", border: "none", borderRadius: "10px", padding: "12px 24px", fontSize: "14px", fontWeight: "600", color: "#0a0a0a", cursor: "pointer" },
  logCard:        { background: "#080808", border: "1px solid #1a1a1a", borderRadius: "14px", overflow: "hidden" },
  logTitle:       { fontSize: "11px", fontWeight: "600", color: "#333", letterSpacing: "0.1em", textTransform: "uppercase", margin: 0, padding: "12px 16px", borderBottom: "1px solid #111" },
  logBody:        { height: "200px", overflowY: "auto", padding: "12px 16px", display: "flex", flexDirection: "column", gap: "2px" },
  logLine:        { fontSize: "12px", fontFamily: "monospace", margin: 0, lineHeight: "1.5" },
  logEmpty:       { fontSize: "12px", color: "#333", margin: 0, fontFamily: "monospace" },
  logCursor:      { fontSize: "12px", color: "#4ade80", margin: 0, animation: "blink 1s step-end infinite" },
  warningsCard:   { background: "rgba(251,191,36,0.05)", border: "1px solid rgba(251,191,36,0.15)", borderRadius: "12px", padding: "16px 20px" },
  warningsTitle:  { fontSize: "13px", fontWeight: "600", color: "#fbbf24", margin: "0 0 10px" },
  warningLine:    { fontSize: "13px", color: "#a08040", margin: "0 0 4px", lineHeight: "1.4" },
  completeCard:   { background: "#0c1a0f", border: "1px solid #1e3a24", borderRadius: "14px", padding: "28px" },
  completeHeader: { display: "flex", alignItems: "flex-start", gap: "16px", marginBottom: "24px" },
  completeIcon:   { fontSize: "32px", color: "#4ade80", lineHeight: "1", flexShrink: 0 },
  completeTitle:  { fontSize: "18px", fontWeight: "600", color: "#4ade80", margin: "0 0 6px" },
  completeSub:    { fontSize: "13px", color: "#557a5f", margin: 0 },
  completeActions: { display: "flex", gap: "12px", flexWrap: "wrap" },
  primaryBtn:     { background: "#4ade80", border: "none", borderRadius: "10px", padding: "12px 24px", fontSize: "14px", fontWeight: "600", color: "#0a0a0a", cursor: "pointer", textDecoration: "none", display: "inline-block" },
  secondaryBtn:   { background: "transparent", border: "1px solid #1e3a24", borderRadius: "10px", padding: "12px 24px", fontSize: "14px", color: "#557a5f", cursor: "pointer" },
  noGithub:       { fontSize: "13px", color: "#557a5f", padding: "12px 0", margin: 0 },
  failedCard:     { background: "#1a0a0a", border: "1px solid #3a1a1a", borderRadius: "14px", padding: "28px" },
  failedTitle:    { fontSize: "18px", fontWeight: "600", color: "#f87171", margin: "0 0 10px" },
  failedMsg:      { fontSize: "14px", color: "#7a4040", margin: "0 0 24px", lineHeight: "1.5" },
  failedActions:  { display: "flex", gap: "12px" },
  retryBtn:       { background: "#f87171", border: "none", borderRadius: "8px", padding: "10px 20px", fontSize: "14px", fontWeight: "600", color: "#0a0a0a", cursor: "pointer" },
  newBtn:         { background: "transparent", border: "1px solid #3a1a1a", borderRadius: "8px", padding: "10px 20px", fontSize: "14px", color: "#7a4040", cursor: "pointer" },
};
