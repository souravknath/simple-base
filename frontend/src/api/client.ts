export interface User {
  id: string;
  email: string;
  max_concurrent_sessions: number;
  totp_enabled: boolean;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token?: string | null;
  token_type: string;
  user?: User | null;
  requires_2fa?: boolean;
  temp_token?: string | null;
}

export interface BrowserImage {
  id: string;
  name: string;
  display_name: string;
  version: string;
  docker_image: string;
  is_active: boolean;
}

export interface BrowserSession {
  id: string;
  browser_image_id: string;
  browser_name?: string;
  browser_display_name?: string;
  browser_version?: string;
  status: string;
  start_url: string;
  width: number;
  height: number;
  device_name?: string | null;
  user_agent?: string | null;
  is_recording?: boolean;
  test_name?: string | null;
  test_status: "unmarked" | "passed" | "failed" | string;
  notes?: string | null;
  lowcode_test_id?: string | null;
  artifact_count: number;
  stream_protocol?: string;
  started_at: string;
  ended_at?: string | null;
  ws_token?: string | null;
}

export interface Artifact {
  id: string;
  session_id: string;
  artifact_type: "screenshot" | "video" | string;
  file_name: string;
  created_at: string;
}

export interface TestStats {
  total_tests: number;
  running_tests: number;
  passed_tests: number;
  failed_tests: number;
  total_screenshots: number;
  total_videos: number;
}

export interface TunnelInfo {
  tunnel_id: string;
  name: string;
  container_url: string;
  connected_at: string;
}

export interface VisualBaseline {
  id: string;
  name: string;
  url: string;
  width: number;
  height: number;
  artifact_id: string;
  created_at: string;
}

export interface VisualCompareResult {
  diff_percentage: number;
  changed_pixels: number;
  total_pixels: number;
  status: "passed" | "changed" | string;
  diff_artifact_id: string;
  session_id: string;
}

export interface AccessibilityIssue {
  id: string;
  impact: string;
  rule: string;
  selector: string;
  detail: string;
}

export interface AccessibilityReport {
  id: string;
  session_id: string;
  url: string;
  score: number;
  total_issues: number;
  issues: AccessibilityIssue[];
  created_at: string;
}

export interface LowCodeStep {
  action: "goto" | "click" | "fill" | "assert_text" | "scroll" | "wait" | string;
  description: string;
  selectors: string[];
  text?: string;
  value?: string;
  timeout_ms?: number;
}

export interface LowCodeTest {
  id: string;
  project_id?: string | null;
  name: string;
  description?: string | null;
  start_url: string;
  steps: LowCodeStep[];
  variables: Record<string, string>;
  playwright_code: string;
  vitest_code?: string;
  generated_files?: string[];
  last_status: string;
  last_session_id?: string | null;
  last_run_at?: string | null;
  created_at: string;
}

export interface LowCodeStepResult {
  step: number;
  description: string;
  action: string;
  status: "passed" | "failed";
  duration_ms?: number;
  healed_selector?: string | null;
  error?: string | null;
}

export interface RunLowCodeResult {
  id: string;
  test_id: string;
  session_id?: string | null;
  browser_name: string;
  status: "passed" | "failed";
  total_steps: number;
  passed_steps: number;
  failed_steps: number;
  duration_ms: number;
  step_results: LowCodeStepResult[];
  console_errors: string[];
  created_at: string;
}

export interface LiveReplayStatus {
  status: "idle" | "starting" | "running" | "passed" | "failed" | string;
  current_step: number;
  total_steps: number;
  steps: LowCodeStep[];
  step_results: LowCodeStepResult[];
  console_errors?: string[];
  run_id?: string | null;
}

export interface PlaywrightProject {
  id: string;
  name: string;
  slug: string;
  folder_path: string;
  host_path: string;
  base_url: string;
  framework: "playwright" | "vitest" | string;
  files: string[];
  created_at: string;
}

export interface EdgeCaseSuggestion {
  id: string;
  title: string;
  category: string;
  severity: "high" | "medium" | string;
  reason: string;
  start_url: string;
  steps: LowCodeStep[];
}

const TOKEN_KEY = "browsercloud_jwt";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) {
        message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore JSON parse error
    }
    throw new Error(message);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  register: (email: string, password: string) =>
    request<AuthTokenResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  login: (email: string, password: string) =>
    request<AuthTokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  verify2FALogin: (temp_token: string, code: string) =>
    request<AuthTokenResponse>("/api/auth/verify-2fa", {
      method: "POST",
      body: JSON.stringify({ temp_token, code }),
    }),

  getAuthProviders: () =>
    request<{
      password: boolean;
      email_otp: boolean;
      google: boolean;
      github: boolean;
      microsoft: boolean;
      enterprise_sso: boolean;
    }>("/api/auth/providers"),

  requestEmailOtp: (email: string) =>
    request<{ message: string; expires_in_seconds: number; dev_code?: string | null }>(
      "/api/auth/otp/request",
      {
        method: "POST",
        body: JSON.stringify({ email }),
      }
    ),

  verifyEmailOtp: (email: string, code: string) =>
    request<AuthTokenResponse>("/api/auth/otp/verify", {
      method: "POST",
      body: JSON.stringify({ email, code }),
    }),

  setup2FA: () =>
    request<{ secret: string; otpauth_uri: string }>("/api/auth/2fa/setup", {
      method: "POST",
    }),

  enable2FA: (code: string) =>
    request<User>("/api/auth/2fa/enable", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),

  disable2FA: (code: string) =>
    request<User>("/api/auth/2fa/disable", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),

  me: () => request<User>("/api/auth/me"),

  listBrowsers: () => request<BrowserImage[]>("/api/browsers"),

  listSessions: () => request<BrowserSession[]>("/api/sessions"),

  getTestStats: () => request<TestStats>("/api/sessions/stats"),

  listTunnels: () => request<TunnelInfo[]>("/api/tunnels"),

  getSession: (id: string) => request<BrowserSession>(`/api/sessions/${id}`),

  createSession: (payload: {
    browser_image_id: string;
    start_url: string;
    width: number;
    height: number;
    device_name?: string;
    user_agent?: string;
    test_name?: string;
    auto_record?: boolean;
  }) =>
    request<BrowserSession>("/api/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  reviewSession: (
    id: string,
    payload: {
      test_name?: string;
      test_status?: "unmarked" | "passed" | "failed";
      notes?: string;
    }
  ) =>
    request<BrowserSession>(`/api/sessions/${id}/review`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  heartbeat: (id: string) =>
    request<void>(`/api/sessions/${id}/heartbeat`, { method: "POST" }),

  resizeSession: (id: string, width: number, height: number) =>
    request<BrowserSession>(`/api/sessions/${id}/resize`, {
      method: "POST",
      body: JSON.stringify({ width, height }),
    }),

  takeScreenshot: (id: string) =>
    request<Artifact>(`/api/sessions/${id}/screenshot`, { method: "POST" }),

  startRecording: (id: string) =>
    request<BrowserSession>(`/api/sessions/${id}/recording/start`, { method: "POST" }),

  stopRecording: (id: string) =>
    request<Artifact>(`/api/sessions/${id}/recording/stop`, { method: "POST" }),

  listArtifacts: (id: string) =>
    request<Artifact[]>(`/api/sessions/${id}/artifacts`),

  stopSession: (id: string) =>
    request<void>(`/api/sessions/${id}`, { method: "DELETE" }),

  deleteSession: (id: string) =>
    request<void>(`/api/sessions/${id}?permanent=true`, { method: "DELETE" }),

  listBaselines: () => request<VisualBaseline[]>("/api/quality/baselines"),

  createBaseline: (name: string, artifact_id: string) =>
    request<VisualBaseline>("/api/quality/baselines", {
      method: "POST",
      body: JSON.stringify({ name, artifact_id }),
    }),

  compareVisual: (baseline_id: string, target_artifact_id: string) =>
    request<VisualCompareResult>("/api/quality/visual/compare", {
      method: "POST",
      body: JSON.stringify({ baseline_id, target_artifact_id }),
    }),

  runAccessibilityScan: (sessionId: string) =>
    request<AccessibilityReport>(`/api/quality/sessions/${sessionId}/accessibility`, {
      method: "POST",
    }),

  listAccessibilityReports: (sessionId: string) =>
    request<AccessibilityReport[]>(`/api/quality/sessions/${sessionId}/accessibility`),

  reportBugWebhook: (payload: {
    session_id: string;
    webhook_url: string;
    title: string;
    description: string;
  }) =>
    request<{ status: string }>("/api/quality/report-bug", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startStepRecorder: (sessionId: string) =>
    request<{ status: string }>(`/api/lowcode/sessions/${sessionId}/recorder/start`, {
      method: "POST",
    }),

  syncRecordedSteps: (sessionId: string, clear = false) =>
    request<LowCodeStep[]>(
      `/api/lowcode/sessions/${sessionId}/recorder/steps?clear=${clear ? "true" : "false"}`
    ),

  listLowCodeTests: () => request<LowCodeTest[]>("/api/lowcode/tests"),

  createLowCodeTest: (payload: {
    name: string;
    description?: string;
    start_url: string;
    steps: LowCodeStep[];
    variables?: Record<string, string>;
    source_session_id?: string;
    project_id?: string;
  }) =>
    request<LowCodeTest>("/api/lowcode/tests", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listProjects: () => request<PlaywrightProject[]>("/api/projects"),

  createProject: (payload: {
    name: string;
    folder_name?: string;
    base_url: string;
    framework?: "playwright" | "vitest";
  }) =>
    request<PlaywrightProject>("/api/projects", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteProject: (projectId: string) =>
    request<void>(`/api/projects/${projectId}`, { method: "DELETE" }),

  deleteLowCodeTest: (testId: string) =>
    request<void>(`/api/lowcode/tests/${testId}`, { method: "DELETE" }),

  appendStepsToLowCodeTest: (
    testId: string,
    steps: LowCodeStep[],
    options?: { source_session_id?: string; project_id?: string }
  ) =>
    request<LowCodeTest>(`/api/lowcode/tests/${testId}/append-steps`, {
      method: "POST",
      body: JSON.stringify({
        steps,
        source_session_id: options?.source_session_id,
        project_id: options?.project_id,
      }),
    }),

  runLowCodeTest: (
    testId: string,
    payload: { browser_name?: string; width?: number; height?: number } = {}
  ) =>
    request<RunLowCodeResult>(`/api/lowcode/tests/${testId}/run`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  runLowCodeTestLive: (
    testId: string,
    payload: { browser_name?: string; width?: number; height?: number } = {}
  ) =>
    request<BrowserSession>(`/api/lowcode/tests/${testId}/run-live`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getLiveReplayStatus: (sessionId: string) =>
    request<LiveReplayStatus>(`/api/lowcode/sessions/${sessionId}/live-status`),

  replayAgainInSession: (sessionId: string) =>
    request<{ status: string }>(`/api/lowcode/sessions/${sessionId}/replay-again`, {
      method: "POST",
    }),

  suggestEdgeCases: (payload: {
    test_name: string;
    start_url: string;
    steps: LowCodeStep[];
  }) =>
    request<EdgeCaseSuggestion[]>("/api/lowcode/edge-cases/suggest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  exportPlaywright: (testId: string) =>
    request<{ code: string }>(`/api/lowcode/tests/${testId}/export-playwright`),

  listTestRuns: (testId: string) =>
    request<RunLowCodeResult[]>(`/api/lowcode/tests/${testId}/runs`),

  downloadHtmlReport: async (runId: string): Promise<string> => {
    const token = getStoredToken();
    const res = await fetch(`/api/lowcode/runs/${runId}/report.html`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error("Failed to download HTML report");
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  downloadArtifactBlob: async (sessionId: string, artifactId: string): Promise<string> => {
    const token = getStoredToken();
    const res = await fetch(`/api/sessions/${sessionId}/artifacts/${artifactId}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error("Failed to download artifact");
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  buildWsUrl: (sessionId: string, wsToken: string): string => {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${protocol}//${window.location.host}/ws/sessions/${sessionId}?token=${encodeURIComponent(wsToken)}`;
  },

  buildCdpUrl: (sessionId: string, wsToken: string): string => {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${protocol}//${window.location.host}/ws/grid/${sessionId}/cdp?token=${encodeURIComponent(wsToken)}`;
  },
};
