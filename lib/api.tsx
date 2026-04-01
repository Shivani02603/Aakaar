// lib/api.ts
// All API calls to the Aakaar FastAPI backend
// Never hardcoded responses — always real HTTP calls

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

export interface ProjectCreateResponse {
  project_id: string;
  name:        string;
  status:      string;
  message:     string;
}

export interface RequirementItem {
  req_id:     string;
  text:       string;
  priority:   "MUST" | "SHOULD" | "COULD";
  scope:      "IN_SCOPE" | "PENDING" | "OUT_SCOPE" | "DEFERRED";
  complexity: "S" | "M" | "L" | "XL";
  criteria:   string[];
  ambiguous:  boolean;
}

export interface RTMResponse {
  project_id:   string;
  requirements: RequirementItem[];
  total:        number;
  in_scope:     number;
  pending:      number;
  warnings:     string[];
}

export interface BuildStatus {
  project_id:      string;
  status:          string;
  github_url:      string;
  requirements:    number;
  files_generated: number;
  tests_passed:    number;
  cost_usd:        number;
  error:           string | null;
  warnings:        string[];
}

export interface HealthCheck {
  status:  "healthy" | "degraded";
  checks:  Record<string, string>;
  version: string;
}

// ── Health ────────────────────────────────────────────────────

export async function checkHealth(): Promise<HealthCheck> {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) throw new Error("API unreachable");
  return res.json();
}

// ── Step 1: Upload document ───────────────────────────────────

export async function uploadDocument(
  file: File,
  projectName: string,
): Promise<ProjectCreateResponse> {
  const form = new FormData();
  form.append("file", file);
  form.append("name", projectName);

  // Use /projects (without /api) for file upload - backend expects FormData at /projects
  const uploadUrl = "http://localhost:8000/projects";
  
  const res = await fetch(`${uploadUrl}?name=${encodeURIComponent(projectName)}`, {
    method: "POST",
    body:   form,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Upload failed" }));
    throw new Error(err.detail || "Upload failed");
  }

  return res.json();
}

// ── Step 2: Poll requirements ─────────────────────────────────

export async function getRequirements(projectId: string): Promise<RTMResponse> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/requirements`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to get requirements" }));
    throw new Error(err.detail || "Failed to get requirements");
  }
  return res.json();
}

// ── Step 2b: Start pipeline ─────────────────────────────────
export async function startPipeline(projectId: string): Promise<any> {
  const url = "http://localhost:8000/api/projects/" + projectId + "/start";
  const res = await fetch(url, {
    method: "POST",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to start pipeline" }));
    throw new Error(err.detail || "Failed to start pipeline");
  }
  return res.json();
}

// ── Step 3: Confirm + start build ────────────────────────────

export async function startBuild(
  projectId:         string,
  confirmedReqIds:   string[],
  overrides:         Record<string, string> = {},
): Promise<{ status: string; message: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/build`, {
    method:  "POST",
    headers: { "Content-Type": "application/json" },
    body:    JSON.stringify({
      confirmed_req_ids: confirmedReqIds,
      overrides,
    }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Build start failed" }));
    throw new Error(err.detail || "Build start failed");
  }

  return res.json();
}

// ── Step 4: Poll build status ─────────────────────────────────

export async function getBuildStatus(projectId: string): Promise<any> {
  // Use /api/projects/{id} to get full project data with requirements
  const url = "http://localhost:8000/api/projects/" + projectId;
  const res = await fetch(url);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Status check failed" }));
    throw new Error(err.detail || "Status check failed");
  }
  return res.json();
}

// ── Approve gate ──────────────────────────────────────────────
export async function approveGate(projectId: string, approved: boolean, feedback: string = ""): Promise<any> {
  const url = "http://localhost:8000/api/projects/" + projectId + "/approve";
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approved, feedback, approved_by: "user" }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Gate approval failed" }));
    throw new Error(err.detail || "Gate approval failed");
  }
  return res.json();
}

// ── List all projects ─────────────────────────────────────────

export async function listProjects(): Promise<{
  projects: Array<{
    project_id:  string;
    name:        string;
    status:      string;
    created_at:  string;
    github_url:  string;
  }>;
}> {
  const res = await fetch(`${API_BASE}/projects`);
  if (!res.ok) throw new Error("Failed to list projects");
  return res.json();
}

// ── Polling helper ────────────────────────────────────────────

export async function pollUntilDone(
  projectId:  string,
  onUpdate:   (status: BuildStatus) => void,
  intervalMs: number = 2000,
  timeoutMs:  number = 600_000,   // 10 minutes
): Promise<BuildStatus> {
  const deadline = Date.now() + timeoutMs;

  return new Promise((resolve, reject) => {
    const poll = async () => {
      if (Date.now() > deadline) {
        reject(new Error("Build timed out after 10 minutes"));
        return;
      }

      try {
        const status = await getBuildStatus(projectId);
        onUpdate(status);

        if (["COMPLETE", "FAILED"].includes(status.status)) {
          resolve(status);
          return;
        }

        setTimeout(poll, intervalMs);
      } catch (err) {
        reject(err);
      }
    };

    poll();
  });
}
