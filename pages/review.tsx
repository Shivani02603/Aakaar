// pages/review.tsx
// Screen 2: Human reviews extracted requirements
// Confirms scope, resolves ambiguities, triggers build

import { useState, useEffect } from "react";
import { useRouter } from "next/router";
import { getRequirements, approveGate, startPipeline, getBuildStatus, RTMResponse, RequirementItem } from "../lib";

const COMPLEXITY_LABEL: Record<string, string> = {
  S: "Simple", M: "Medium", L: "Large", XL: "Extra Large",
};

const PRIORITY_COLOR: Record<string, string> = {
  MUST:   "#4ade80",
  SHOULD: "#fbbf24",
  COULD:  "#60a5fa",
};

export default function ReviewPage() {
  const router = useRouter();
  const { project_id, name } = router.query as { project_id: string; name: string };

  const [rtm,          setRTM]          = useState<RTMResponse | null>(null);
  const [selected,     setSelected]     = useState<Set<string>>(new Set());
  const [overrides,    setOverrides]    = useState<Record<string, string>>({});
  const [loading,      setLoading]      = useState(true);
  const [polling,      setPolling]      = useState(false);
  const [building,     setBuilding]     = useState(false);
  const [error,        setError]        = useState("");
  const [filterScope,  setFilterScope]  = useState<"ALL" | "IN_SCOPE" | "PENDING">("ALL");

  // ── Auto-start pipeline and poll until extraction complete ──────────
  useEffect(() => {
    if (!project_id) return;

    const poll = async () => {
      setPolling(true);
      const deadline = Date.now() + 600_000;  // 10 min timeout (4 LLM calls)

      // First, start the pipeline if needed
      try {
        await startPipeline(project_id);
      } catch (e) {
        // Pipeline might already be running, continue polling
      }

      while (Date.now() < deadline) {
        try {
          // Check project status for failure
          const projectStatus = await getBuildStatus(project_id);
          if (projectStatus.status === "failed") {
            setError(projectStatus.error || "Pipeline failed — please try again.");
            setLoading(false);
            setPolling(false);
            return;
          }

          const data = await getRequirements(project_id);

          // Still extracting — requirements not ready yet
          if (!data.requirements || data.requirements.length === 0) {
            await sleep(3000);
            continue;
          }

          setRTM(data);
          setSelected(new Set(
            data.requirements
              .filter((r: RequirementItem) => r.scope === "IN_SCOPE")
              .map((r: RequirementItem) => r.req_id)
          ));
          setLoading(false);
          setPolling(false);
          return;

        } catch (e: any) {
          // Don't fail immediately on transient errors — keep retrying
          await sleep(3000);
        }
      }

      setError("Extraction timed out. Please try again.");
      setLoading(false);
      setPolling(false);
    };

    poll();
  }, [project_id]);

  // ── Toggle requirement selection ─────────────────────────────
  const toggle = (reqId: string) => {
    setSelected(prev => {
      const next = new Set(prev);
      next.has(reqId) ? next.delete(reqId) : next.add(reqId);
      return next;
    });
  };

  const selectAll   = () => setSelected(new Set(filtered.map(r => r.req_id)));
  const deselectAll = () => setSelected(new Set());

  // ── Resolve ambiguous requirement ────────────────────────────
  const resolveAmbiguity = (reqId: string, scope: string) => {
    setOverrides(prev => ({ ...prev, [reqId]: scope }));
    if (scope === "IN_SCOPE") {
      setSelected(prev => new Set(Array.from(prev).concat(reqId)));
    }
  };

  // ── Approve Gate 1 and continue pipeline ─────────────────────
  const handleBuild = async () => {
    if (selected.size === 0) {
      setError("Select at least one requirement to build.");
      return;
    }

    setBuilding(true);
    setError("");

    try {
      // Gate 1 approval: tell the backend the user has reviewed and confirmed requirements.
      // Feedback includes the confirmed requirement IDs so the pipeline knows what is in scope.
      const feedback = `Confirmed requirement IDs: ${Array.from(selected).join(", ")}`;
      await approveGate(project_id, true, feedback);
      router.push(`/build?project_id=${project_id}&name=${encodeURIComponent(name || "")}`);
    } catch (e: any) {
      setError(e.message || "Failed to approve — please try again");
      setBuilding(false);
    }
  };

  // ── Filter ────────────────────────────────────────────────────
  const filtered = (rtm?.requirements || []).filter(r => {
    if (filterScope === "ALL")      return true;
    if (filterScope === "IN_SCOPE") return r.scope === "IN_SCOPE";
    if (filterScope === "PENDING")  return r.scope === "PENDING" || r.ambiguous;
    return true;
  });

  const inScopeCount = rtm?.requirements.filter(r => r.scope === "IN_SCOPE").length || 0;
  const pendingCount = rtm?.requirements.filter(r => r.scope === "PENDING" || r.ambiguous).length || 0;

  // ── Render: Loading ───────────────────────────────────────────
  if (loading) {
    return (
      <div style={styles.page}>
        <div style={styles.loadingCard}>
          <div style={styles.loadingSpinner} />
          <p style={styles.loadingTitle}>Extracting requirements</p>
          <p style={styles.loadingSubtitle}>
            Reading your document and identifying requirements...
          </p>
          <div style={styles.loadingDots}>
            {[0,1,2].map(i => (
              <span key={i} style={{ ...styles.dot, animationDelay: `${i * 0.3}s` }} />
            ))}
          </div>
        </div>
      </div>
    );
  }

  // ── Render: Error ─────────────────────────────────────────────
  if (error && !rtm) {
    return (
      <div style={styles.page}>
        <div style={styles.errorCard}>
          <p style={styles.errorIcon}>⚠</p>
          <p style={styles.errorTitle}>Extraction failed</p>
          <p style={styles.errorMsg}>{error}</p>
          <button style={styles.retryBtn} onClick={() => router.push("/")}>
            Try again
          </button>
        </div>
      </div>
    );
  }

  return (
    <div style={styles.page}>
      {/* Header */}
      <header style={styles.header}>
        <div style={styles.headerLeft}>
          <button style={styles.backBtn} onClick={() => router.push("/")}>← Back</button>
          <div>
            <h1 style={styles.pageTitle}>Review Requirements</h1>
            <p style={styles.projectName}>{decodeURIComponent(name || "")}</p>
          </div>
        </div>
        <div style={styles.headerStats}>
          <Stat label="Total"    value={rtm?.total    || 0} />
          <Stat label="In scope" value={inScopeCount}        color="#4ade80" />
          <Stat label="Pending"  value={pendingCount}        color="#fbbf24" />
          <Stat label="Selected" value={selected.size}       color="#60a5fa" />
        </div>
      </header>

      {/* Warnings */}
      {rtm?.warnings && rtm.warnings.length > 0 && (
        <div style={styles.warnings}>
          {rtm.warnings.map((w, i) => (
            <p key={i} style={styles.warning}>⚠ {w}</p>
          ))}
        </div>
      )}

      {/* Filter bar */}
      <div style={styles.filterBar}>
        <div style={styles.filterGroup}>
          {(["ALL", "IN_SCOPE", "PENDING"] as const).map(f => (
            <button
              key={f}
              style={{
                ...styles.filterBtn,
                ...(filterScope === f ? styles.filterBtnActive : {}),
              }}
              onClick={() => setFilterScope(f)}
            >
              {f === "ALL" ? "All" : f === "IN_SCOPE" ? "In scope" : "Needs review"}
            </button>
          ))}
        </div>
        <div style={styles.selectActions}>
          <button style={styles.selectBtn} onClick={selectAll}>Select all</button>
          <button style={styles.selectBtn} onClick={deselectAll}>Deselect all</button>
        </div>
      </div>

      {/* Requirements list */}
      <div style={styles.reqList}>
        {filtered.length === 0 ? (
          <p style={styles.empty}>No requirements in this filter.</p>
        ) : (
          filtered.map(req => (
            <ReqCard
              key={req.req_id}
              req={req}
              selected={selected.has(req.req_id)}
              onToggle={() => toggle(req.req_id)}
              onResolve={(scope) => resolveAmbiguity(req.req_id, scope)}
            />
          ))
        )}
      </div>

      {/* Error bar */}
      {error && <p style={styles.errorBar}>{error}</p>}

      {/* Build button */}
      <div style={styles.buildBar}>
        <p style={styles.buildInfo}>
          {selected.size} requirement{selected.size !== 1 ? "s" : ""} selected for build
        </p>
        <button
          style={{
            ...styles.buildBtn,
            ...(building || selected.size === 0 ? styles.buildBtnDisabled : {}),
          }}
          onClick={handleBuild}
          disabled={building || selected.size === 0}
        >
          {building ? "Starting build..." : `Build ${selected.size} requirements →`}
        </button>
      </div>
    </div>
  );
}

// ── Sub-components ────────────────────────────────────────────

function Stat({ label, value, color = "#888" }: { label: string; value: number; color?: string }) {
  return (
    <div style={styles.stat}>
      <span style={{ ...styles.statValue, color }}>{value}</span>
      <span style={styles.statLabel}>{label}</span>
    </div>
  );
}

function ReqCard({
  req, selected, onToggle, onResolve,
}: {
  req:      RequirementItem;
  selected: boolean;
  onToggle: () => void;
  onResolve: (scope: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div style={{
      ...styles.reqCard,
      ...(selected    ? styles.reqCardSelected : {}),
      ...(req.ambiguous ? styles.reqCardAmbiguous : {}),
    }}>
      {/* Top row */}
      <div style={styles.reqTop}>
        <input
          type="checkbox"
          checked={selected}
          onChange={onToggle}
          style={styles.checkbox}
        />
        <span style={styles.reqId}>{req.req_id}</span>
        <span style={{
          ...styles.priorityBadge,
          background: `${PRIORITY_COLOR[req.priority] || "#888"}22`,
          color:      PRIORITY_COLOR[req.priority] || "#888",
          border:     `1px solid ${PRIORITY_COLOR[req.priority] || "#888"}44`,
        }}>
          {req.priority}
        </span>
        <span style={styles.complexityBadge}>{COMPLEXITY_LABEL[req.complexity]}</span>
        {req.ambiguous && (
          <span style={styles.ambiguousBadge}>Needs clarification</span>
        )}
        <button
          style={styles.expandBtn}
          onClick={() => setExpanded(v => !v)}
        >
          {expanded ? "▲" : "▼"}
        </button>
      </div>

      {/* Requirement text */}
      <p style={styles.reqText}>{req.text}</p>

      {/* Expanded: criteria + ambiguity resolution */}
      {expanded && (
        <div style={styles.reqExpanded}>
          {req.criteria.length > 0 && (
            <div style={styles.criteriaSection}>
              <p style={styles.criteriaLabel}>Acceptance criteria</p>
              <ul style={styles.criteriaList}>
                {req.criteria.map((c, i) => (
                  <li key={i} style={styles.criteriaItem}>
                    <span style={styles.criteriaCheck}>✓</span> {c}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {req.ambiguous && (
            <div style={styles.ambiguityBox}>
              <p style={styles.ambiguityTitle}>⚠ This requirement needs clarification</p>
              <p style={styles.ambiguityText}>
                The system could not determine if this is in scope.
                How would you like to handle it?
              </p>
              <div style={styles.ambiguityBtns}>
                <button
                  style={styles.includeBtn}
                  onClick={() => onResolve("IN_SCOPE")}
                >
                  Include in build
                </button>
                <button
                  style={styles.excludeBtn}
                  onClick={() => onResolve("DEFERRED")}
                >
                  Defer for later
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function sleep(ms: number) {
  return new Promise(r => setTimeout(r, ms));
}

const styles: Record<string, React.CSSProperties> = {
  page: {
    minHeight:     "100vh",
    background:    "#0a0a0a",
    color:         "#f0f0f0",
    fontFamily:    "'DM Sans', 'Inter', sans-serif",
    paddingBottom: "120px",
  },
  header: {
    display:        "flex",
    alignItems:     "center",
    justifyContent: "space-between",
    padding:        "24px 32px",
    borderBottom:   "1px solid #1a1a1a",
    background:     "#0d0d0d",
    flexWrap:       "wrap",
    gap:            "16px",
  },
  headerLeft: {
    display:    "flex",
    alignItems: "center",
    gap:        "20px",
  },
  backBtn: {
    background:   "transparent",
    border:       "1px solid #2a2a2a",
    color:        "#888",
    padding:      "8px 14px",
    borderRadius: "8px",
    cursor:       "pointer",
    fontSize:     "13px",
  },
  pageTitle: {
    fontSize:   "20px",
    fontWeight: "600",
    margin:     "0 0 2px",
    color:      "#fff",
  },
  projectName: {
    fontSize: "13px",
    color:    "#555",
    margin:   0,
  },
  headerStats: {
    display: "flex",
    gap:     "24px",
  },
  stat: {
    display:       "flex",
    flexDirection: "column",
    alignItems:    "center",
    gap:           "2px",
  },
  statValue: {
    fontSize:   "22px",
    fontWeight: "700",
    lineHeight: "1",
  },
  statLabel: {
    fontSize: "11px",
    color:    "#555",
  },
  warnings: {
    padding:    "0 32px",
    marginTop:  "16px",
  },
  warning: {
    background:   "rgba(251,191,36,0.08)",
    border:       "1px solid rgba(251,191,36,0.2)",
    borderRadius: "8px",
    padding:      "10px 14px",
    fontSize:     "13px",
    color:        "#fbbf24",
    margin:       "0 0 8px",
  },
  filterBar: {
    display:        "flex",
    alignItems:     "center",
    justifyContent: "space-between",
    padding:        "16px 32px",
    borderBottom:   "1px solid #1a1a1a",
    flexWrap:       "wrap",
    gap:            "12px",
  },
  filterGroup: {
    display: "flex",
    gap:     "8px",
  },
  filterBtn: {
    background:   "transparent",
    border:       "1px solid #2a2a2a",
    color:        "#666",
    padding:      "6px 14px",
    borderRadius: "20px",
    cursor:       "pointer",
    fontSize:     "13px",
    transition:   "all 0.15s",
  },
  filterBtnActive: {
    background:  "#1a1a1a",
    borderColor: "#444",
    color:       "#e0e0e0",
  },
  selectActions: {
    display: "flex",
    gap:     "8px",
  },
  selectBtn: {
    background:   "transparent",
    border:       "none",
    color:        "#4ade80",
    fontSize:     "13px",
    cursor:       "pointer",
    padding:      "6px 8px",
    textDecoration: "underline",
  },
  reqList: {
    padding: "16px 32px",
    display: "flex",
    flexDirection: "column",
    gap: "10px",
  },
  reqCard: {
    background:   "#111",
    border:       "1px solid #1e1e1e",
    borderRadius: "12px",
    padding:      "16px 20px",
    transition:   "border-color 0.15s",
    cursor:       "pointer",
  },
  reqCardSelected: {
    borderColor: "#2d4a35",
    background:  "#0f1a12",
  },
  reqCardAmbiguous: {
    borderColor: "#4a3a10",
    background:  "#111008",
  },
  reqTop: {
    display:     "flex",
    alignItems:  "center",
    gap:         "10px",
    marginBottom: "8px",
    flexWrap:    "wrap",
  },
  checkbox: {
    width:     "16px",
    height:    "16px",
    cursor:    "pointer",
    accentColor: "#4ade80",
    flexShrink: 0,
  },
  reqId: {
    fontSize:    "11px",
    fontWeight:  "600",
    color:       "#555",
    fontFamily:  "monospace",
    letterSpacing: "0.05em",
  },
  priorityBadge: {
    fontSize:     "10px",
    fontWeight:   "600",
    padding:      "2px 8px",
    borderRadius: "4px",
    letterSpacing: "0.05em",
  },
  complexityBadge: {
    fontSize:     "10px",
    color:        "#555",
    padding:      "2px 8px",
    borderRadius: "4px",
    background:   "#1a1a1a",
    border:       "1px solid #2a2a2a",
  },
  ambiguousBadge: {
    fontSize:     "10px",
    color:        "#fbbf24",
    padding:      "2px 8px",
    borderRadius: "4px",
    background:   "rgba(251,191,36,0.1)",
    border:       "1px solid rgba(251,191,36,0.2)",
  },
  expandBtn: {
    marginLeft:  "auto",
    background:  "transparent",
    border:      "none",
    color:       "#444",
    cursor:      "pointer",
    fontSize:    "12px",
    padding:     "2px 6px",
  },
  reqText: {
    fontSize:   "14px",
    color:      "#c0c0c0",
    margin:     0,
    lineHeight: "1.5",
  },
  reqExpanded: {
    marginTop:  "16px",
    paddingTop: "16px",
    borderTop:  "1px solid #1e1e1e",
  },
  criteriaSection: {
    marginBottom: "16px",
  },
  criteriaLabel: {
    fontSize:     "11px",
    fontWeight:   "600",
    color:        "#555",
    letterSpacing: "0.08em",
    textTransform: "uppercase",
    margin:       "0 0 8px",
  },
  criteriaList: {
    margin:      0,
    padding:     0,
    listStyle:   "none",
    display:     "flex",
    flexDirection: "column",
    gap:         "6px",
  },
  criteriaItem: {
    fontSize:   "13px",
    color:      "#888",
    display:    "flex",
    gap:        "8px",
    lineHeight: "1.4",
  },
  criteriaCheck: {
    color:      "#4ade80",
    flexShrink: 0,
    fontSize:   "12px",
  },
  ambiguityBox: {
    background:   "rgba(251,191,36,0.06)",
    border:       "1px solid rgba(251,191,36,0.15)",
    borderRadius: "8px",
    padding:      "14px 16px",
  },
  ambiguityTitle: {
    fontSize:   "13px",
    fontWeight: "600",
    color:      "#fbbf24",
    margin:     "0 0 6px",
  },
  ambiguityText: {
    fontSize:   "13px",
    color:      "#888",
    margin:     "0 0 12px",
  },
  ambiguityBtns: {
    display: "flex",
    gap:     "10px",
  },
  includeBtn: {
    background:   "#1f4030",
    border:       "1px solid #2d5c40",
    color:        "#4ade80",
    padding:      "7px 14px",
    borderRadius: "6px",
    cursor:       "pointer",
    fontSize:     "13px",
  },
  excludeBtn: {
    background:   "transparent",
    border:       "1px solid #2a2a2a",
    color:        "#666",
    padding:      "7px 14px",
    borderRadius: "6px",
    cursor:       "pointer",
    fontSize:     "13px",
  },
  empty: {
    textAlign: "center",
    color:     "#444",
    padding:   "48px 0",
    fontSize:  "14px",
  },
  errorBar: {
    color:        "#f87171",
    background:   "rgba(248,113,113,0.08)",
    border:       "1px solid rgba(248,113,113,0.2)",
    borderRadius: "8px",
    padding:      "12px 20px",
    margin:       "0 32px 16px",
    fontSize:     "13px",
  },
  buildBar: {
    position:       "fixed",
    bottom:         0,
    left:           0,
    right:          0,
    background:     "#0d0d0d",
    borderTop:      "1px solid #1a1a1a",
    padding:        "16px 32px",
    display:        "flex",
    alignItems:     "center",
    justifyContent: "space-between",
    gap:            "16px",
    zIndex:         100,
  },
  buildInfo: {
    fontSize: "14px",
    color:    "#666",
    margin:   0,
  },
  buildBtn: {
    background:   "#4ade80",
    border:       "none",
    borderRadius: "10px",
    padding:      "12px 28px",
    fontSize:     "15px",
    fontWeight:   "600",
    color:        "#0a0a0a",
    cursor:       "pointer",
    transition:   "all 0.2s",
  },
  buildBtnDisabled: {
    background: "#1a2a1f",
    color:      "#3a6b48",
    cursor:     "not-allowed",
  },
  // Loading state
  loadingCard: {
    maxWidth:      "420px",
    margin:        "120px auto",
    textAlign:     "center",
    padding:       "48px 32px",
    background:    "#111",
    border:        "1px solid #1e1e1e",
    borderRadius:  "16px",
  },
  loadingSpinner: {
    width:        "40px",
    height:       "40px",
    border:       "2px solid #1e1e1e",
    borderTop:    "2px solid #4ade80",
    borderRadius: "50%",
    animation:    "spin 1s linear infinite",
    margin:       "0 auto 24px",
  },
  loadingTitle: {
    fontSize:   "18px",
    fontWeight: "600",
    color:      "#e0e0e0",
    margin:     "0 0 8px",
  },
  loadingSubtitle: {
    fontSize: "14px",
    color:    "#555",
    margin:   "0 0 24px",
  },
  loadingDots: {
    display: "flex",
    gap:     "6px",
    justifyContent: "center",
  },
  dot: {
    width:        "6px",
    height:       "6px",
    background:   "#4ade80",
    borderRadius: "50%",
    animation:    "pulse 1.2s ease-in-out infinite",
  },
  errorCard: {
    maxWidth:     "400px",
    margin:       "120px auto",
    textAlign:    "center",
    padding:      "48px 32px",
    background:   "#111",
    border:       "1px solid #2a1a1a",
    borderRadius: "16px",
  },
  errorIcon: {
    fontSize:     "32px",
    margin:       "0 0 16px",
    color:        "#f87171",
  },
  errorTitle: {
    fontSize:   "18px",
    fontWeight: "600",
    color:      "#e0e0e0",
    margin:     "0 0 8px",
  },
  errorMsg: {
    fontSize:   "14px",
    color:      "#666",
    margin:     "0 0 24px",
    lineHeight: "1.5",
  },
  retryBtn: {
    background:   "#1e1e1e",
    border:       "1px solid #333",
    color:        "#e0e0e0",
    padding:      "10px 24px",
    borderRadius: "8px",
    cursor:       "pointer",
    fontSize:     "14px",
  },
};
