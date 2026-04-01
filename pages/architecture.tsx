// pages/architecture.tsx
// Screen 2b: Architecture review (Gate 2)
// Human reviews architecture + tech stack before execution begins

import { useState, useEffect } from "react";
import { useRouter } from "next/router";

interface Architecture {
  system_components?: Array<{
    name: string;
    type: string;
    description: string;
    technologies: string[];
  }>;
  tech_stack?: {
    frontend?: string[];
    backend?: string[];
    database?: string[];
    devops?: string[];
  };
  adrs?: Array<{
    id: string;
    title: string;
    decision: string;
    consequences: string;
  }>;
  diagrams?: {
    architecture?: string;
    data_flow?: string;
  };
}

export default function ArchitecturePage() {
  const router = useRouter();
  const { project_id, name } = router.query as { project_id: string; name: string };

  const [architecture, setArchitecture] = useState<Architecture | null>(null);
  const [loading, setLoading] = useState(true);
  const [polling, setPolling] = useState(false);
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!project_id) return;
    fetchArchitecture();
  }, [project_id]);

  const fetchArchitecture = async () => {
    setPolling(true);
    try {
      const res = await fetch(`/api/projects/${project_id}/architecture`);
      if (!res.ok) throw new Error("Failed to fetch architecture");
      const data = await res.json();
      setArchitecture(data);
      setLoading(false);
      setPolling(false);
    } catch (e: any) {
      setError(e.message);
      setLoading(false);
      setPolling(false);
    }
  };

  const handleApprove = async (approved: boolean) => {
    setApproving(true);
    try {
      const res = await fetch(`/api/projects/${project_id}/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          approved,
          feedback: approved ? "Architecture approved" : "Architecture needs revision",
          approved_by: "user",
        }),
      });
      const result = await res.json();
      
      if (approved) {
        router.push(`/build?project_id=${project_id}&name=${encodeURIComponent(name || "")}`);
      }
    } catch (e: any) {
      setError(e.message);
    } finally {
      setApproving(false);
    }
  };

  if (loading) {
    return (
      <div style={styles.page}>
        <div style={styles.loadingCard}>
          <div style={styles.spinner} />
          <p style={styles.loadingTitle}>Loading Architecture</p>
          <p style={styles.loadingSubtitle}>
            Retrieving system design from Agent 5...
          </p>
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
            <h1 style={styles.pageTitle}>Architecture Review</h1>
            <p style={styles.projectName}>{decodeURIComponent(name || "")}</p>
          </div>
        </div>
      </header>

      <div style={styles.body}>
        {/* System Components */}
        <div style={styles.card}>
          <h2 style={styles.cardTitle}>System Components</h2>
          {architecture?.system_components?.length ? (
            <div style={styles.componentList}>
              {architecture.system_components.map((comp, i) => (
                <div key={i} style={styles.componentCard}>
                  <div style={styles.componentHeader}>
                    <span style={styles.componentName}>{comp.name}</span>
                    <span style={styles.componentType}>{comp.type}</span>
                  </div>
                  <p style={styles.componentDesc}>{comp.description}</p>
                  <div style={styles.techTags}>
                    {comp.technologies?.map((tech, j) => (
                      <span key={j} style={styles.techTag}>{tech}</span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p style={styles.empty}>No components defined yet.</p>
          )}
        </div>

        {/* Tech Stack */}
        <div style={styles.card}>
          <h2 style={styles.cardTitle}>Technology Stack</h2>
          <div style={styles.stackGrid}>
            {architecture?.tech_stack?.frontend && (
              <div style={styles.stackSection}>
                <h3 style={styles.stackTitle}>Frontend</h3>
                <div style={styles.stackItems}>
                  {architecture.tech_stack.frontend.map((t, i) => (
                    <span key={i} style={styles.stackItem}>{t}</span>
                  ))}
                </div>
              </div>
            )}
            {architecture?.tech_stack?.backend && (
              <div style={styles.stackSection}>
                <h3 style={styles.stackTitle}>Backend</h3>
                <div style={styles.stackItems}>
                  {architecture.tech_stack.backend.map((t, i) => (
                    <span key={i} style={styles.stackItem}>{t}</span>
                  ))}
                </div>
              </div>
            )}
            {architecture?.tech_stack?.database && (
              <div style={styles.stackSection}>
                <h3 style={styles.stackTitle}>Database</h3>
                <div style={styles.stackItems}>
                  {architecture.tech_stack.database.map((t, i) => (
                    <span key={i} style={styles.stackItem}>{t}</span>
                  ))}
                </div>
              </div>
            )}
            {architecture?.tech_stack?.devops && (
              <div style={styles.stackSection}>
                <h3 style={styles.stackTitle}>DevOps</h3>
                <div style={styles.stackItems}>
                  {architecture.tech_stack.devops.map((t, i) => (
                    <span key={i} style={styles.stackItem}>{t}</span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* ADRs */}
        {architecture?.adrs && architecture.adrs.length > 0 && (
          <div style={styles.card}>
            <h2 style={styles.cardTitle}>Architecture Decision Records</h2>
            <div style={styles.adrList}>
              {architecture.adrs.map((adr, i) => (
                <div key={i} style={styles.adrCard}>
                  <span style={styles.adrId}>{adr.id}</span>
                  <h3 style={styles.adrTitle}>{adr.title}</h3>
                  <p style={styles.adrDecision}><strong>Decision:</strong> {adr.decision}</p>
                  <p style={styles.adrConsequences}><strong>Consequences:</strong> {adr.consequences}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Error */}
        {error && <p style={styles.error}>{error}</p>}

        {/* Actions */}
        <div style={styles.actions}>
          <button
            style={styles.rejectBtn}
            onClick={() => handleApprove(false)}
            disabled={approving}
          >
            Request Changes
          </button>
          <button
            style={styles.approveBtn}
            onClick={() => handleApprove(true)}
            disabled={approving}
          >
            {approving ? "Approving..." : "Approve Architecture →"}
          </button>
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
  body: { maxWidth: "900px", margin: "0 auto", padding: "32px 24px", display: "flex", flexDirection: "column", gap: "24px" },
  card: { background: "#111", border: "1px solid #1e1e1e", borderRadius: "14px", padding: "24px" },
  cardTitle: { fontSize: "16px", fontWeight: "600", margin: "0 0 16px", color: "#e0e0e0" },
  componentList: { display: "flex", flexDirection: "column", gap: "12px" },
  componentCard: { background: "#0d0d0d", borderRadius: "10px", padding: "16px" },
  componentHeader: { display: "flex", alignItems: "center", gap: "12px", marginBottom: "8px" },
  componentName: { fontSize: "15px", fontWeight: "600", color: "#fff" },
  componentType: { fontSize: "11px", color: "#4ade80", padding: "2px 8px", background: "rgba(74,222,128,0.1)", borderRadius: "4px" },
  componentDesc: { fontSize: "13px", color: "#888", margin: "0 0 12px", lineHeight: "1.5" },
  techTags: { display: "flex", gap: "6px", flexWrap: "wrap" },
  techTag: { fontSize: "11px", color: "#666", padding: "2px 8px", background: "#1a1a1a", borderRadius: "4px" },
  empty: { fontSize: "14px", color: "#444", textAlign: "center", padding: "20px" },
  stackGrid: { display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: "16px" },
  stackSection: { background: "#0d0d0d", borderRadius: "10px", padding: "16px" },
  stackTitle: { fontSize: "13px", fontWeight: "600", color: "#888", margin: "0 0 10px", textTransform: "uppercase", letterSpacing: "0.05em" },
  stackItems: { display: "flex", gap: "8px", flexWrap: "wrap" },
  stackItem: { fontSize: "13px", color: "#e0e0e0", padding: "4px 10px", background: "#1a1a1a", borderRadius: "6px" },
  adrList: { display: "flex", flexDirection: "column", gap: "12px" },
  adrCard: { background: "#0d0d0d", borderRadius: "10px", padding: "16px" },
  adrId: { fontSize: "11px", fontWeight: "600", color: "#4ade80", fontFamily: "monospace" },
  adrTitle: { fontSize: "15px", fontWeight: "600", color: "#fff", margin: "4px 0 8px" },
  adrDecision: { fontSize: "13px", color: "#888", margin: "0 0 4px" },
  adrConsequences: { fontSize: "13px", color: "#666", margin: 0 },
  error: { color: "#f87171", fontSize: "14px", padding: "12px", background: "rgba(248,113,113,0.1)", borderRadius: "8px" },
  actions: { display: "flex", gap: "12px", justifyContent: "flex-end", paddingTop: "16px" },
  rejectBtn: { background: "transparent", border: "1px solid #f87171", color: "#f87171", padding: "12px 24px", borderRadius: "10px", cursor: "pointer", fontSize: "14px", fontWeight: "600" },
  approveBtn: { background: "#4ade80", border: "none", color: "#0a0a0a", padding: "12px 24px", borderRadius: "10px", cursor: "pointer", fontSize: "14px", fontWeight: "600" },
  loadingCard: { maxWidth: "420px", margin: "120px auto", textAlign: "center", padding: "48px 32px", background: "#111", border: "1px solid #1e1e1e", borderRadius: "16px" },
  spinner: { width: "40px", height: "40px", border: "2px solid #1e1e1e", borderTop: "2px solid #4ade80", borderRadius: "50%", animation: "spin 1s linear infinite", margin: "0 auto 24px" },
  loadingTitle: { fontSize: "18px", fontWeight: "600", color: "#e0e0e0", margin: "0 0 8px" },
  loadingSubtitle: { fontSize: "14px", color: "#555", margin: 0 },
};
