// pages/settings.tsx
// Settings page - Configuration management and system status

import { useState, useEffect } from "react";
import { useRouter } from "next/router";

interface SystemStatus {
  status: "healthy" | "degraded";
  checks: Record<string, string>;
  version: string;
}

interface ConfigValue {
  key: string;
  value: string;
  masked: boolean;
  description: string;
}

const CONFIG_ITEMS: ConfigValue[] = [
  { key: "LLM_TIER", value: "", masked: false, description: "LLM pricing tier (free/pro/enterprise)" },
  { key: "GEMINI_API_KEY", value: "", masked: true, description: "Google Gemini API key" },
  { key: "GROQ_API_KEY", value: "", masked: true, description: "Groq API key" },
  { key: "ANTHROPIC_API_KEY", value: "", masked: true, description: "Anthropic Claude API key" },
  { key: "POSTGRES_URL", value: "", masked: true, description: "PostgreSQL database URL" },
  { key: "E2B_API_KEY", value: "", masked: true, description: "E2B sandbox API key" },
  { key: "GITHUB_TOKEN", value: "", masked: true, description: "GitHub personal access token" },
  { key: "GITHUB_ORG", value: "", masked: false, description: "GitHub organization" },
  { key: "LANGSMITH_API_KEY", value: "", masked: true, description: "LangSmith observability key" },
  { key: "PROJECT_BUDGET_LIMIT", value: "", masked: false, description: "Max cost per project (USD)" },
  { key: "MAX_WORKER_RETRIES", value: "", masked: false, description: "Max retry attempts per worker" },
  { key: "LOG_LEVEL", value: "", masked: false, description: "Logging verbosity" },
];

export default function SettingsPage() {
  const router = useRouter();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [envVars, setEnvVars] = useState<ConfigValue[]>(CONFIG_ITEMS);
  const [showSecrets, setShowSecrets] = useState<Record<string, boolean>>({});

  useEffect(() => {
    fetchStatus();
  }, []);

  const fetchStatus = async () => {
    setLoading(true);
    try {
      const res = await fetch("/health");
      if (!res.ok) throw new Error("Failed to fetch status");
      const data = await res.json();
      setStatus(data);
    } catch (e: any) {
      setError(e.message || "Failed to connect to backend");
    } finally {
      setLoading(false);
    }
  };

  const toggleSecret = (key: string) => {
    setShowSecrets(prev => ({ ...prev, [key]: !prev[key] }));
  };

  const getStatusColor = (checkStatus: string): string => {
    if (checkStatus === "ok") return "#4ade80";
    if (checkStatus === "missing") return "#f87171";
    return "#fbbf24";
  };

  const getOverallStatus = (): string => {
    if (!status) return "loading";
    if (status.status === "healthy") return "All systems operational";
    return "Some components need attention";
  };

  const getOverallColor = (): string => {
    if (!status) return "#888";
    return status.status === "healthy" ? "#4ade80" : "#fbbf24";
  };

  return (
    <div style={styles.page}>
      {/* Header */}
      <header style={styles.header}>
        <div style={styles.headerLeft}>
          <button style={styles.backBtn} onClick={() => router.push("/")}>← Back</button>
          <div>
            <h1 style={styles.pageTitle}>Settings</h1>
            <p style={styles.projectName}>System configuration & status</p>
          </div>
        </div>
      </header>

      <div style={styles.body}>
        {/* System Status Card */}
        <div style={styles.card}>
          <div style={styles.cardHeader}>
            <h2 style={styles.cardTitle}>System Status</h2>
            <button style={styles.refreshBtn} onClick={fetchStatus} disabled={loading}>
              {loading ? "Refreshing..." : "Refresh"}
            </button>
          </div>

          {error && (
            <div style={styles.errorBox}>
              <p style={styles.errorText}>⚠ {error}</p>
              <p style={styles.errorHint}>Make sure the backend is running on port 8000</p>
            </div>
          )}

          {!error && status && (
            <>
              <div style={styles.statusBanner}>
                <span style={{
                  ...styles.statusDot,
                  background: getOverallColor(),
                  boxShadow: `0 0 8px ${getOverallColor()}`,
                }} />
                <span style={styles.statusText}>{getOverallStatus()}</span>
                <span style={styles.versionText}>v{status.version}</span>
              </div>

              <div style={styles.checksGrid}>
                {Object.entries(status.checks).map(([key, value]) => (
                  <div key={key} style={styles.checkItem}>
                    <span style={styles.checkKey}>{key}</span>
                    <span style={{
                      ...styles.checkValue,
                      color: getStatusColor(value),
                    }}>
                      {value}
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>

        {/* Configuration Card */}
        <div style={styles.card}>
          <div style={styles.cardHeader}>
            <h2 style={styles.cardTitle}>Environment Variables</h2>
            <a
              href="https://github.com/settings/tokens"
              target="_blank"
              rel="noopener noreferrer"
              style={styles.helpLink}
            >
              Get tokens →
            </a>
          </div>

          <p style={styles.cardDesc}>
            These values are loaded from your .env file. Contact your administrator to modify.
          </p>

          <div style={styles.configList}>
            {envVars.map((item) => (
              <div key={item.key} style={styles.configItem}>
                <div style={styles.configHeader}>
                  <span style={styles.configKey}>{item.key}</span>
                  <span style={styles.configDesc}>{item.description}</span>
                </div>
                <div style={styles.configValue}>
                  {item.masked ? (
                    <div style={styles.maskedValue}>
                      <span style={styles.maskedText}>••••••••••••••••</span>
                      <button
                        style={styles.toggleBtn}
                        onClick={() => toggleSecret(item.key)}
                      >
                        {showSecrets[item.key] ? "Hide" : "Show"}
                      </button>
                    </div>
                  ) : (
                    <span style={styles.valueText}>
                      {item.value || "(not set)"}
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Quick Actions Card */}
        <div style={styles.card}>
          <h2 style={styles.cardTitle}>Quick Actions</h2>
          <div style={styles.actionsGrid}>
            <button
              style={styles.actionBtn}
              onClick={() => router.push("/")}
            >
              <span style={styles.actionIcon}>📁</span>
              <span style={styles.actionText}>New Project</span>
            </button>
            <button
              style={styles.actionBtn}
              onClick={fetchStatus}
            >
              <span style={styles.actionIcon}>🔄</span>
              <span style={styles.actionText}>Check Status</span>
            </button>
            <a
              href="https://github.com/siddhartth04/aakaar"
              target="_blank"
              rel="noopener noreferrer"
              style={styles.actionLink}
            >
              <span style={styles.actionIcon}>📖</span>
              <span style={styles.actionText}>Documentation</span>
            </a>
          </div>
        </div>

        {/* About Card */}
        <div style={styles.card}>
          <h2 style={styles.cardTitle}>About Aakaar</h2>
          <p style={styles.aboutText}>
            Aakaar Autonomous SDLC transforms Business Requirements Documents 
            into production-ready applications through 13 specialized AI agents.
          </p>
          <div style={styles.aboutStats}>
            <div style={styles.statItem}>
              <span style={styles.statValue}>13</span>
              <span style={styles.statLabel}>AI Agents</span>
            </div>
            <div style={styles.statItem}>
              <span style={styles.statValue}>5</span>
              <span style={styles.statLabel}>LLM Providers</span>
            </div>
            <div style={styles.statItem}>
              <span style={styles.statValue}>∞</span>
              <span style={styles.statLabel}>Possibilities</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  page: {
    minHeight: "100vh",
    background: "#0a0a0a",
    color: "#f0f0f0",
    fontFamily: "'DM Sans', 'Inter', sans-serif",
  },
  header: {
    display: "flex",
    alignItems: "center",
    padding: "24px 32px",
    borderBottom: "1px solid #1a1a1a",
    background: "#0d0d0d",
  },
  headerLeft: {
    display: "flex",
    alignItems: "center",
    gap: "20px",
  },
  backBtn: {
    background: "transparent",
    border: "1px solid #2a2a2a",
    color: "#888",
    padding: "8px 14px",
    borderRadius: "8px",
    cursor: "pointer",
    fontSize: "13px",
  },
  pageTitle: {
    fontSize: "20px",
    fontWeight: "600",
    margin: "0 0 2px",
    color: "#fff",
  },
  projectName: {
    fontSize: "13px",
    color: "#555",
    margin: 0,
  },
  body: {
    maxWidth: "800px",
    margin: "0 auto",
    padding: "32px 24px",
    display: "flex",
    flexDirection: "column",
    gap: "24px",
  },
  card: {
    background: "#111",
    border: "1px solid #1e1e1e",
    borderRadius: "14px",
    padding: "24px",
  },
  cardHeader: {
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: "16px",
  },
  cardTitle: {
    fontSize: "16px",
    fontWeight: "600",
    margin: 0,
    color: "#e0e0e0",
  },
  cardDesc: {
    fontSize: "13px",
    color: "#666",
    margin: "0 0 20px",
    lineHeight: "1.5",
  },
  refreshBtn: {
    background: "transparent",
    border: "1px solid #2a2a2a",
    color: "#888",
    padding: "6px 12px",
    borderRadius: "6px",
    cursor: "pointer",
    fontSize: "12px",
  },
  errorBox: {
    background: "rgba(248,113,113,0.08)",
    border: "1px solid rgba(248,113,113,0.2)",
    borderRadius: "8px",
    padding: "16px",
    marginBottom: "16px",
  },
  errorText: {
    color: "#f87171",
    fontSize: "14px",
    margin: "0 0 4px",
  },
  errorHint: {
    color: "#666",
    fontSize: "12px",
    margin: 0,
  },
  statusBanner: {
    display: "flex",
    alignItems: "center",
    gap: "12px",
    padding: "12px 16px",
    background: "#0d0d0d",
    borderRadius: "8px",
    marginBottom: "20px",
  },
  statusDot: {
    width: "10px",
    height: "10px",
    borderRadius: "50%",
    flexShrink: 0,
  },
  statusText: {
    fontSize: "14px",
    fontWeight: "500",
    color: "#e0e0e0",
    flex: 1,
  },
  versionText: {
    fontSize: "12px",
    color: "#444",
    fontFamily: "monospace",
  },
  checksGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(2, 1fr)",
    gap: "12px",
  },
  checkItem: {
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    padding: "10px 14px",
    background: "#0d0d0d",
    borderRadius: "8px",
  },
  checkKey: {
    fontSize: "12px",
    fontWeight: "500",
    color: "#888",
    textTransform: "uppercase",
    letterSpacing: "0.05em",
  },
  checkValue: {
    fontSize: "13px",
    fontWeight: "500",
  },
  configList: {
    display: "flex",
    flexDirection: "column",
    gap: "12px",
  },
  configItem: {
    padding: "14px 16px",
    background: "#0d0d0d",
    borderRadius: "8px",
  },
  configHeader: {
    display: "flex",
    alignItems: "center",
    gap: "12px",
    marginBottom: "8px",
  },
  configKey: {
    fontSize: "13px",
    fontWeight: "600",
    color: "#e0e0e0",
    fontFamily: "monospace",
  },
  configDesc: {
    fontSize: "12px",
    color: "#555",
  },
  configValue: {
    display: "flex",
    alignItems: "center",
  },
  maskedValue: {
    display: "flex",
    alignItems: "center",
    gap: "12px",
    flex: 1,
  },
  maskedText: {
    fontSize: "13px",
    color: "#555",
    fontFamily: "monospace",
  },
  valueText: {
    fontSize: "13px",
    color: "#888",
    fontFamily: "monospace",
  },
  toggleBtn: {
    background: "transparent",
    border: "none",
    color: "#4ade80",
    fontSize: "12px",
    cursor: "pointer",
    padding: "4px 8px",
  },
  helpLink: {
    fontSize: "12px",
    color: "#4ade80",
    textDecoration: "none",
  },
  actionsGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(3, 1fr)",
    gap: "12px",
  },
  actionBtn: {
    display: "flex",
    flexDirection: "column",
    alignItems: "center",
    gap: "8px",
    padding: "20px",
    background: "#0d0d0d",
    border: "1px solid #1a1a1a",
    borderRadius: "10px",
    cursor: "pointer",
    transition: "border-color 0.2s",
  },
  actionLink: {
    display: "flex",
    flexDirection: "column",
    alignItems: "center",
    gap: "8px",
    padding: "20px",
    background: "#0d0d0d",
    border: "1px solid #1a1a1a",
    borderRadius: "10px",
    textDecoration: "none",
    transition: "border-color 0.2s",
  },
  actionIcon: {
    fontSize: "24px",
  },
  actionText: {
    fontSize: "13px",
    color: "#888",
  },
  aboutText: {
    fontSize: "14px",
    color: "#666",
    lineHeight: "1.6",
    margin: "0 0 20px",
  },
  aboutStats: {
    display: "flex",
    gap: "24px",
  },
  statItem: {
    display: "flex",
    flexDirection: "column",
    alignItems: "center",
    gap: "4px",
  },
  statValue: {
    fontSize: "28px",
    fontWeight: "700",
    color: "#4ade80",
  },
  statLabel: {
    fontSize: "12px",
    color: "#555",
  },
};
