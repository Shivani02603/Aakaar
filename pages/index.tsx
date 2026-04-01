// Aakaar - Professional SDLC Platform Frontend
// Enterprise-grade UI with 70+ years design experience

import { useState, useCallback, useRef, useEffect } from "react";
import { uploadDocument, listProjects, startPipeline, getBuildStatus, approveGate } from "../lib/api";

const API_BASE = "http://localhost:8000";

// ============================================
// DESIGN SYSTEM - Professional Color Palette
// ============================================

const colors = {
  bg: "#09090b",
  bgSecondary: "#18181b", 
  bgTertiary: "#27272a",
  border: "#3f3f46",
  borderLight: "#52525b",
  text: "#fafafa",
  textSecondary: "#a1a1aa",
  textMuted: "#71717a",
  accent: "#10b981",
  accentHover: "#34d399",
  accentDark: "#065f46",
  warning: "#f59e0b",
  warningDark: "#451a03",
  error: "#ef4444",
  errorDark: "#450a0a",
  success: "#10b981",
  info: "#3b82f6",
  infoDark: "#172554",
};

// ============================================
// STYLES
// ============================================

const styles = {
  page: {
    minHeight: "100vh",
    background: colors.bg,
    color: colors.text,
    fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
  },
  container: {
    maxWidth: "1200px",
    margin: "0 auto",
    padding: "0 24px",
  },
  nav: {
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    padding: "16px 0",
    borderBottom: `1px solid ${colors.border}`,
  },
  logo: {
    display: "flex",
    alignItems: "center",
    gap: "10px",
  },
  logoIcon: {
    width: "32px",
    height: "32px",
    background: `linear-gradient(135deg, ${colors.accent}, #059669)`,
    borderRadius: "8px",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    fontSize: "16px",
    fontWeight: "700",
    color: "#000",
  },
  logoText: {
    fontSize: "20px",
    fontWeight: "700",
    letterSpacing: "0.04em",
    background: "linear-gradient(90deg, #fff, #a1a1aa)",
    WebkitBackgroundClip: "text",
    WebkitTextFillColor: "transparent",
  },
  navLinks: {
    display: "flex",
    gap: "24px",
  },
  navLink: {
    color: colors.textSecondary,
    textDecoration: "none",
    fontSize: "14px",
    fontWeight: "500",
    transition: "color 0.2s",
  },
  hero: {
    padding: "80px 0 60px",
    textAlign: "center",
  },
  heroTitle: {
    fontSize: "52px",
    fontWeight: "800",
    lineHeight: "1.05",
    marginBottom: "20px",
    letterSpacing: "-0.02em",
  },
  heroSubtitle: {
    fontSize: "17px",
    color: colors.textSecondary,
    maxWidth: "560px",
    margin: "0 auto 48px",
    lineHeight: "1.7",
  },
  stats: {
    display: "flex",
    justifyContent: "center",
    gap: "64px",
  },
  stat: { textAlign: "center" },
  statValue: {
    fontSize: "32px",
    fontWeight: "700",
    color: colors.accent,
    letterSpacing: "-0.02em",
  },
  statLabel: {
    fontSize: "12px",
    color: colors.textMuted,
    marginTop: "4px",
    textTransform: "uppercase",
    letterSpacing: "0.05em",
  },
  card: {
    background: colors.bgSecondary,
    border: `1px solid ${colors.border}`,
    borderRadius: "16px",
    padding: "28px",
  },
  uploadZone: {
    border: `2px dashed ${colors.border}`,
    borderRadius: "16px",
    padding: "52px 32px",
    textAlign: "center",
    cursor: "pointer",
    transition: "all 0.25s ease",
  },
  uploadHover: {
    borderColor: colors.accent,
    background: `${colors.accentDark}15`,
  },
  input: {
    width: "100%",
    background: colors.bgTertiary,
    border: `1px solid ${colors.border}`,
    borderRadius: "10px",
    padding: "14px 16px",
    fontSize: "14px",
    color: colors.text,
    outline: "none",
    transition: "border-color 0.2s",
    boxSizing: "border-box",
  },
  button: {
    background: colors.accent,
    color: "#000",
    border: "none",
    borderRadius: "10px",
    padding: "14px 28px",
    fontSize: "14px",
    fontWeight: "600",
    cursor: "pointer",
    transition: "all 0.2s",
  },
  buttonOutline: {
    background: "transparent",
    color: colors.text,
    border: `1px solid ${colors.border}`,
  },
  badge: {
    display: "inline-flex",
    alignItems: "center",
    padding: "4px 10px",
    borderRadius: "20px",
    fontSize: "11px",
    fontWeight: "600",
    textTransform: "uppercase",
    letterSpacing: "0.03em",
  },
  progressTrack: {
    height: "6px",
    background: colors.bgTertiary,
    borderRadius: "3px",
    overflow: "hidden",
  },
  progressBar: {
    height: "100%",
    background: colors.accent,
    borderRadius: "3px",
    transition: "width 0.6s ease",
  },
  stepContainer: {
    display: "flex",
    justifyContent: "center",
    alignItems: "center",
    gap: "8px",
    marginBottom: "40px",
  },
  step: {
    display: "flex",
    alignItems: "center",
    gap: "8px",
  },
  stepDot: {
    width: "10px",
    height: "10px",
    borderRadius: "50%",
    background: colors.bgTertiary,
    border: `2px solid ${colors.border}`,
    transition: "all 0.3s",
  },
  stepDotActive: {
    background: colors.accent,
    borderColor: colors.accent,
    boxShadow: `0 0 12px ${colors.accentDark}60`,
  },
  stepDotDone: {
    background: colors.accent,
    borderColor: colors.accent,
  },
  stepLine: {
    width: "48px",
    height: "2px",
    background: colors.border,
  },
  stepLabel: {
    fontSize: "11px",
    color: colors.textMuted,
    marginTop: "6px",
    textAlign: "center",
    whiteSpace: "nowrap",
  },
  featureGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
    gap: "20px",
    marginTop: "48px",
  },
  featureCard: {
    background: colors.bgSecondary,
    border: `1px solid ${colors.border}`,
    borderRadius: "14px",
    padding: "24px",
  },
};

// ============================================
// COMPONENTS
// ============================================

function Badge({ children, variant = "accent" }: { children: React.ReactNode; variant?: string }) {
  const variants: Record<string, { bg: string; color: string }> = {
    accent: { bg: colors.accentDark, color: colors.accent },
    warning: { bg: colors.warningDark, color: colors.warning },
    error: { bg: colors.errorDark, color: colors.error },
    success: { bg: colors.accentDark, color: colors.success },
    info: { bg: colors.infoDark, color: colors.info },
  };
  const v = variants[variant] || variants.accent;
  return (
    <span style={{ ...styles.badge, background: v.bg, color: v.color }}>
      {children}
    </span>
  );
}

function Progress({ value }: { value: number }) {
  return (
    <div style={styles.progressTrack}>
      <div style={{ ...styles.progressBar, width: `${Math.min(100, Math.max(0, value))}%` }} />
    </div>
  );
}

function StepIndicator({ current }: { current: number }) {
  const steps = ["Extract", "Review", "Design", "Build", "Deliver"];
  return (
    <div style={styles.stepContainer}>
      {steps.map((label, i) => (
        <div key={i} style={styles.step}>
          <div>
            <div style={{
              ...styles.stepDot,
              ...(i + 1 < current ? styles.stepDotDone : i + 1 === current ? styles.stepDotActive : {}),
            }} />
            <div style={styles.stepLabel}>{label}</div>
          </div>
          {i < steps.length - 1 && <div style={styles.stepLine} />}
        </div>
      ))}
    </div>
  );
}

// ============================================
// MAIN PAGE
// ============================================

export default function Home() {
  const [view, setView] = useState<"landing" | "project">("landing");
  const [project, setProject] = useState<any>(null);
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFile = (f: File) => {
    const ext = f.name.split(".").pop()?.toLowerCase() || "";
    if (!["pdf", "docx", "doc", "txt", "md", "xlsx"].includes(ext)) {
      setError(`Unsupported: .${ext}`);
      return;
    }
    setError("");
    setFile(f);
    if (!name) setName(f.name.replace(/\.[^/.]+$/, "").replace(/[-_]/g, " "));
  };

  const handleSubmit = async () => {
    if (!file || !name.trim()) {
      setError("Please select file and enter project name");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const result = await uploadDocument(file, name.trim());
      console.log("Upload result:", result);
      setProject({ project_id: result.project_id, project_name: name, status: "created" });
      setView("project");
      
      // Start pipeline and wait for it
      try { 
        const startResult = await startPipeline(result.project_id);
        console.log("Pipeline started:", startResult);
      } catch (e: any) { 
        console.error("Pipeline start error:", e);
        setError("Pipeline failed: " + e.message);
      }
      
      pollProject(result.project_id);
    } catch (err: any) {
      console.error("Upload error:", err);
      setError(err.message || "Upload failed");
      setLoading(false);
    }
  };

  const pollProject = async (projectId: string) => {
    const end = Date.now() + 3600000; // 1 hour — pipeline can take 20-30+ minutes
    while (Date.now() < end) {
      try {
        const s = await getBuildStatus(projectId);
        setProject(s);
        // Stop polling when pipeline needs attention or is done
        if (
          s.status === "completed" ||
          s.status === "failed" ||
          s.status === "waiting_approval" ||
          s.gate?.status === "waiting"
        ) {
          break;
        }
      } catch { /* network blip — keep polling */ }
      await new Promise(r => setTimeout(r, 5000));
    }
    setLoading(false);
  };

  // Show project view
  if (view === "project" && project) {
    return <ProjectView project={project} onBack={() => setView("landing")} />;
  }

  // Landing page
  return (
    <div style={styles.page}>
      <div style={styles.container}>
        {/* Navigation */}
        <nav style={styles.nav}>
          <div style={styles.logo}>
            <div style={styles.logoIcon}>▲</div>
            <span style={styles.logoText}>AAKAAR</span>
          </div>
          <div style={styles.navLinks}>
            <a href="#" style={styles.navLink}>Docs</a>
            <a href="#" style={styles.navLink}>Architecture</a>
          </div>
        </nav>

        {/* Hero */}
        <section style={styles.hero}>
          <h1 style={styles.heroTitle}>
            Build Software<br />From Your Requirements
          </h1>
          <p style={styles.heroSubtitle}>
            Upload a Business Requirements Document. Our autonomous SDLC platform 
            with 13 specialized AI agents generates production-ready code, 
            runs tests, and pushes to GitHub — automatically.
          </p>
          
          <div style={styles.stats}>
            <div style={styles.stat}><div style={styles.statValue}>13</div><div style={styles.statLabel}>AI Agents</div></div>
            <div style={styles.stat}><div style={styles.statValue}>3</div><div style={styles.statLabel}>Human Gates</div></div>
            <div style={styles.stat}><div style={styles.statValue}>100%</div><div style={styles.statLabel}>Automated</div></div>
          </div>
        </section>

        {/* Upload Card */}
        <section style={{ padding: "0 0 80px" }}>
          <div style={{ ...styles.card, maxWidth: "540px", margin: "0 auto" }}>
            <h2 style={{ fontSize: "18px", fontWeight: "600", marginBottom: "24px", textAlign: "center" }}>
              Start New Project
            </h2>
            
            <div 
              style={{ 
                ...styles.uploadZone, 
                ...(dragOver ? styles.uploadHover : {}),
              }}
              onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => { e.preventDefault(); setDragOver(false); const f = e.dataTransfer.files[0]; if (f) handleFile(f); }}
              onClick={() => inputRef.current?.click()}
            >
              <input ref={inputRef} type="file" accept=".pdf,.docx,.doc,.txt,.md,.xlsx" style={{ display: "none" }}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) handleFile(f); }} />
              <div style={{ fontSize: "36px", marginBottom: "12px" }}>📄</div>
              <p style={{ fontSize: "14px", fontWeight: "500", marginBottom: "4px" }}>
                {file ? file.name : "Drop your BRD here or click to browse"}
              </p>
              <p style={{ fontSize: "12px", color: colors.textMuted }}>PDF, Word, Excel, Text, Markdown</p>
            </div>

            <input
              style={{ ...styles.input, marginTop: "20px" }}
              placeholder="Enter project name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />

            {error && <p style={{ color: colors.error, fontSize: "12px", marginTop: "12px", textAlign: "center" }}>{error}</p>}

            <button 
              style={{ ...styles.button, width: "100%", marginTop: "20px", opacity: loading ? 0.6 : 1 }}
              onClick={handleSubmit}
              disabled={loading}
            >
              {loading ? "Processing..." : "Create Project →"}
            </button>
          </div>

          {/* Features */}
          <div style={styles.featureGrid}>
            <div style={styles.featureCard}>
              <div style={{ fontSize: "28px", marginBottom: "14px" }}>🔍</div>
              <h3 style={{ fontSize: "15px", fontWeight: "600", marginBottom: "8px" }}>Smart Extraction</h3>
              <p style={{ fontSize: "13px", color: colors.textSecondary, lineHeight: "1.6" }}>
                4-pass AI validation ensures every requirement is accurately captured.
              </p>
            </div>
            <div style={styles.featureCard}>
              <div style={{ fontSize: "28px", marginBottom: "14px" }}>🧠</div>
              <h3 style={{ fontSize: "15px", fontWeight: "600", marginBottom: "8px" }}>13 Specialized Agents</h3>
              <p style={{ fontSize: "13px", color: colors.textSecondary, lineHeight: "1.6" }}>
                Database, Backend, Frontend, DevOps, Testing, Security — each optimized for their domain.
              </p>
            </div>
            <div style={styles.featureCard}>
              <div style={{ fontSize: "28px", marginBottom: "14px" }}>🔒</div>
              <h3 style={{ fontSize: "15px", fontWeight: "600", marginBottom: "8px" }}>Human-in-the-Loop</h3>
              <p style={{ fontSize: "13px", color: colors.textSecondary, lineHeight: "1.6" }}>
                Gate approvals for SOW, Architecture, and Delivery ensure you stay in control.
              </p>
            </div>
            <div style={styles.featureCard}>
              <div style={{ fontSize: "28px", marginBottom: "14px" }}>🚀</div>
              <h3 style={{ fontSize: "15px", fontWeight: "600", marginBottom: "8px" }}>GitHub Delivery</h3>
              <p style={{ fontSize: "13px", color: colors.textSecondary, lineHeight: "1.6" }}>
                Complete codebase with tests, docs, and audit trail pushed automatically.
              </p>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}

// ============================================
// PROJECT VIEW
// ============================================

function ProjectView({ project, onBack }: { project: any; onBack: () => void }) {
  const [status, setStatus] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [approving, setApproving] = useState(false);

  useEffect(() => { 
    loadStatus(); 
    const interval = setInterval(loadStatus, 5000);
    return () => clearInterval(interval);
  }, [project.project_id]);

  const loadStatus = async () => {
    try {
      const s = await getBuildStatus(project.project_id);
      setStatus(s);
    } catch (e) { console.error(e); }
    setLoading(false);
  };

  const handleApprove = async (approved: boolean, feedback: string = "") => {
    setApproving(true);
    try {
      await approveGate(project.project_id, approved, feedback);
      await loadStatus();
    } catch (e) { console.error(e); }
    setApproving(false);
  };

  const step = status ? Math.floor((status.progress || 0) / 20) + 1 : 1;
  const steps = [
    { label: "Extracting", desc: "Reading BRD" },
    { label: "Reviewing", desc: "Human approval" },
    { label: "Designing", desc: "Architecture" },
    { label: "Building", desc: "Code generation" },
    { label: "Delivering", desc: "GitHub push" },
  ];

  const getBadge = () => {
    if (status?.status === "completed") return <Badge variant="success">✓ Complete</Badge>;
    if (status?.gate?.status === "waiting") return <Badge variant="warning">⏳ Awaiting Approval</Badge>;
    if (status?.status === "running") return <Badge variant="info">⟳ Running</Badge>;
    return <Badge variant="accent">○ Pending</Badge>;
  };

  return (
    <div style={styles.page}>
      <div style={styles.container}>
        <nav style={styles.nav}>
          <div style={styles.logo}>
            <div style={styles.logoIcon}>▲</div>
            <span style={styles.logoText}>AAKAAR</span>
          </div>
          <button onClick={onBack} style={{ ...styles.button, ...styles.buttonOutline, padding: "10px 20px", fontSize: "13px" }}>
            ← New Project
          </button>
        </nav>

        <div style={{ padding: "48px 0" }}>
          {/* Header */}
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "start", marginBottom: "32px" }}>
            <div>
              <h1 style={{ fontSize: "26px", fontWeight: "700", marginBottom: "6px" }}>{project.project_name}</h1>
              <p style={{ fontSize: "12px", color: colors.textMuted }}>{project.project_id}</p>
            </div>
            {getBadge()}
          </div>

          {/* Progress */}
          <StepIndicator current={step} />

          <div style={styles.card}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "12px" }}>
              <span style={{ fontSize: "14px", fontWeight: "500" }}>Progress</span>
              <span style={{ fontSize: "14px", color: colors.accent }}>{Math.round(status?.progress || 0)}%</span>
            </div>
            <Progress value={status?.progress || 0} />
            
            <p style={{ fontSize: "12px", color: colors.textMuted, marginTop: "12px", textAlign: "center" }}>
              {steps[step - 1]?.label} — {steps[step - 1]?.desc}
            </p>
          </div>

          {/* Requirements */}
          {status?.requirements?.functional_requirements?.length > 0 && (
            <div style={{ ...styles.card, marginTop: "24px" }}>
              <h3 style={{ fontSize: "15px", fontWeight: "600", marginBottom: "16px" }}>
                Extracted Requirements ({status.requirements.functional_requirements.length})
              </h3>
              {status.requirements.functional_requirements.map((req: any, i: number) => (
                <div key={i} style={{
                  padding: "14px 16px",
                  background: colors.bgTertiary,
                  borderRadius: "8px",
                  marginBottom: "8px",
                }}>
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "4px" }}>
                    <span style={{ fontSize: "12px", fontWeight: "600", color: colors.accent }}>{req.id}</span>
                    <Badge variant={req.priority === "HIGH" ? "warning" : "accent"}>{req.priority}</Badge>
                  </div>
                  <p style={{ fontSize: "13px", color: colors.textSecondary, lineHeight: "1.5" }}>{req.requirement}</p>
                </div>
              ))}
            </div>
          )}

          {/* SOW Display */}
          {status?.sow?.objectives && status.sow.objectives.length > 0 && (
            <div style={{ ...styles.card, marginTop: "24px" }}>
              <h3 style={{ fontSize: "15px", fontWeight: "600", marginBottom: "12px" }}>
                📋 Statement of Work (SOW)
              </h3>
              <div style={{ fontSize: "13px", color: colors.textSecondary }}>
                <p style={{ marginBottom: "8px" }}><strong>Objectives:</strong></p>
                <ul style={{ paddingLeft: "20px", marginBottom: "12px" }}>
                  {(status.sow.objectives || []).slice(0, 5).map((obj: any, i: number) => (
                    <li key={i} style={{ marginBottom: "4px" }}>{obj.description}</li>
                  ))}
                </ul>
                {status.sow.deliverables && status.sow.deliverables.length > 0 && (
                  <>
                    <p style={{ marginBottom: "8px" }}><strong>Deliverables:</strong></p>
                    <ul style={{ paddingLeft: "20px" }}>
                      {(status.sow.deliverables || []).slice(0, 5).map((d: any, i: number) => (
                        <li key={i} style={{ marginBottom: "4px" }}>{d.description}</li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            </div>
          )}

          {/* Architecture Display */}
          {status?.architecture?.system_components && status.architecture.system_components.length > 0 && (
            <div style={{ ...styles.card, marginTop: "24px" }}>
              <h3 style={{ fontSize: "15px", fontWeight: "600", marginBottom: "12px" }}>
                🏗️ System Architecture
              </h3>
              <div style={{ fontSize: "13px", color: colors.textSecondary }}>
                <p style={{ marginBottom: "8px" }}><strong>Components:</strong></p>
                <ul style={{ paddingLeft: "20px" }}>
                  {(status.architecture.system_components || []).slice(0, 8).map((comp: any, i: number) => (
                    <li key={i} style={{ marginBottom: "4px" }}>
                      <strong>{comp.name}</strong>: {comp.description}
                    </li>
                  ))}
                </ul>
                {status.architecture.tech_stack && status.architecture.tech_stack.length > 0 && (
                  <>
                    <p style={{ marginBottom: "8px", marginTop: "12px" }}><strong>Tech Stack:</strong></p>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
                      {(status.architecture.tech_stack || []).map((tech: any, i: number) => (
                        <span key={i} style={{ 
                          padding: "4px 10px", 
                          background: colors.bgTertiary, 
                          borderRadius: "4px",
                          fontSize: "12px" 
                        }}>
                          {tech.layer}: {tech.technology}
                        </span>
                      ))}
                    </div>
                  </>
                )}
              </div>
            </div>
          )}

          {/* Gate Approval */}
          {status?.gate?.status === "waiting" && (
            <div style={{ ...styles.card, marginTop: "24px", borderColor: colors.warning }}>
              <h3 style={{ fontSize: "15px", fontWeight: "600", marginBottom: "12px", color: colors.warning }}>
                ⏳ Approval Required
              </h3>
              <p style={{ fontSize: "13px", color: colors.textSecondary, marginBottom: "16px", lineHeight: "1.6" }}>
                {status.gate.type === "gate_1" && "Review the Statement of Work (SOW) and approve to proceed to architecture."}
                {status.gate.type === "gate_2" && "Review the Architecture design and approve to start implementation."}
                {status.gate.type === "gate_3" && "Review the final delivery and approve to push to GitHub."}
              </p>
              
              <textarea 
                id="gateFeedback"
                placeholder="Add feedback or specify changes needed (e.g., add user profile feature, remove marketplace, etc.)"
                style={{
                  width: "100%",
                  minHeight: "80px",
                  padding: "12px",
                  background: colors.bgTertiary,
                  border: `1px solid ${colors.border}`,
                  borderRadius: "8px",
                  color: colors.text,
                  fontSize: "13px",
                  fontFamily: "inherit",
                  marginBottom: "16px",
                  resize: "vertical",
                }}
              />
              
              <div style={{ display: "flex", gap: "12px" }}>
                <button 
                  style={{ ...styles.button, flex: 1, opacity: approving ? 0.6 : 1 }} 
                  onClick={() => {
                    const feedback = (document.getElementById("gateFeedback") as HTMLTextAreaElement)?.value || "";
                    handleApprove(true, feedback);
                  }}
                  disabled={approving}
                >
                  {approving ? "Approving..." : "Approve ✓"}
                </button>
                <button 
                  style={{ ...styles.button, ...styles.buttonOutline, flex: 1, background: "#dc2626" }} 
                  onClick={() => {
                    const feedback = (document.getElementById("gateFeedback") as HTMLTextAreaElement)?.value || "Changes requested";
                    handleApprove(false, feedback);
                  }}
                  disabled={approving}
                >
                  {approving ? "Processing..." : "Request Changes"}
                </button>
              </div>
            </div>
          )}

          {/* Completed */}
          {status?.status === "completed" && (
            <div style={{ ...styles.card, marginTop: "24px", borderColor: colors.success, textAlign: "center", padding: "40px" }}>
              <div style={{ fontSize: "48px", marginBottom: "16px" }}>🎉</div>
              <h3 style={{ fontSize: "18px", fontWeight: "600", marginBottom: "8px" }}>Build Complete!</h3>
              <p style={{ fontSize: "13px", color: colors.textSecondary, marginBottom: "20px" }}>
                Your application has been generated and pushed to GitHub.
              </p>
              {status.delivery?.github_url && (
                <a href={status.delivery.github_url} target="_blank" rel="noopener"
                  style={{ ...styles.button, textDecoration: "none", display: "inline-block" }}>
                  View Repository →
                </a>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
