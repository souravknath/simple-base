import { FormEvent, useEffect, useState } from "react";
import {
  ClipboardList,
  Clock,
  Copy,
  Globe,
  LogOut,
  Monitor,
  Moon,
  Play,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Square,
  Sun,
  Tablet,
  Terminal,
  Trash2,
  Video,
} from "lucide-react";
import {
  api,
  BrowserImage,
  BrowserSession,
  getStoredToken,
  PlaywrightProject,
  TunnelInfo,
  User,
} from "../api/client";
import { AllTestsPanel } from "../components/AllTestsPanel";
import { LowCodePanel } from "../components/LowCodePanel";
import { ProjectWorkspaceBar } from "../components/ProjectWorkspaceBar";
import { SecurityModal } from "../components/SecurityModal";
import { SessionDetailsModal } from "../components/SessionDetailsModal";

interface DevicePreset {
  label: string;
  width: number;
  height: number;
  icon: typeof Monitor;
  userAgent?: string;
}

const DEVICE_PRESETS: DevicePreset[] = [
  { label: "Desktop HD", width: 1920, height: 1080, icon: Monitor },
  { label: "Laptop", width: 1440, height: 900, icon: Monitor },
  { label: "Standard", width: 1280, height: 800, icon: Monitor },
  {
    label: "iPad Pro",
    width: 768,
    height: 1024,
    icon: Tablet,
    userAgent:
      "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
  },
  {
    label: "iPhone 15 Pro",
    width: 390,
    height: 844,
    icon: Smartphone,
    userAgent:
      "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
  },
  {
    label: "Pixel 8",
    width: 412,
    height: 915,
    icon: Smartphone,
    userAgent:
      "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Mobile Safari/537.36",
  },
];

interface DashboardPageProps {
  user: User;
  selectedProjectId: string;
  onSelectProjectId: (id: string) => void;
  onUserUpdated: (user: User) => void;
  onLogout: () => void;
  onOpenSession: (session: BrowserSession) => void;
}

export function DashboardPage({
  user,
  selectedProjectId,
  onSelectProjectId,
  onUserUpdated,
  onLogout,
  onOpenSession,
}: DashboardPageProps) {
  const [activeTab, setActiveTab] = useState<"live" | "tests" | "lowcode">("live");
  const [browsers, setBrowsers] = useState<BrowserImage[]>([]);
  const [sessions, setSessions] = useState<BrowserSession[]>([]);
  const [projects, setProjects] = useState<PlaywrightProject[]>([]);
  const [tunnels, setTunnels] = useState<TunnelInfo[]>([]);
  const [selectedBrowserId, setSelectedBrowserId] = useState<string>("");
  const [startUrl, setStartUrl] = useState("");
  const [testName, setTestName] = useState("");
  const [autoRecord, setAutoRecord] = useState(true);
  const [presetIdx, setPresetIdx] = useState(2);
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedHistorySession, setSelectedHistorySession] = useState<BrowserSession | null>(null);
  const [showDevTools, setShowDevTools] = useState(false);
  const [showSecurity, setShowSecurity] = useState(false);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [darkMode, setDarkMode] = useState(() => {
    const saved = localStorage.getItem("browsercloud_theme");
    const isDark = saved === "dark";
    document.documentElement.classList.toggle("dark", isDark);
    return isDark;
  });

  const toggleTheme = () => {
    setDarkMode((prev) => {
      const next = !prev;
      document.documentElement.classList.toggle("dark", next);
      localStorage.setItem("browsercloud_theme", next ? "dark" : "light");
      return next;
    });
  };

  const loadData = async () => {
    try {
      const [browserList, sessionList, tunnelList, projectList] = await Promise.all([
        api.listBrowsers(),
        api.listSessions(),
        api.listTunnels().catch(() => []),
        api.listProjects().catch(() => []),
      ]);
      setBrowsers(browserList);
      setSessions(sessionList);
      setTunnels(tunnelList);
      setProjects(projectList);
      if (browserList.length > 0 && !selectedBrowserId) {
        setSelectedBrowserId(browserList[0].id);
      }
      if (projectList.length > 0 && !selectedProjectId) {
        onSelectProjectId(projectList[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard data");
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const launchWithParams = async (params: {
    browser_image_id: string;
    start_url: string;
    width: number;
    height: number;
    device_name?: string;
    user_agent?: string;
    test_name?: string;
    auto_record?: boolean;
  }) => {
    setError(null);
    setLaunching(true);
    try {
      const sess = await api.createSession(params);
      onOpenSession(sess);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to launch browser");
    } finally {
      setLaunching(false);
    }
  };

  const handleLaunch = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedBrowserId) return;
    const preset = DEVICE_PRESETS[presetIdx];
    await launchWithParams({
      browser_image_id: selectedBrowserId,
      start_url: startUrl,
      width: preset.width,
      height: preset.height,
      device_name: preset.label,
      user_agent: preset.userAgent,
      test_name: testName.trim() || undefined,
      auto_record: autoRecord,
    });
  };

  const handleRelaunch = async (sess: BrowserSession) => {
    setSelectedHistorySession(null);
    await launchWithParams({
      browser_image_id: sess.browser_image_id,
      start_url: sess.start_url,
      width: sess.width,
      height: sess.height,
      device_name: sess.device_name || undefined,
      user_agent: sess.user_agent || undefined,
      test_name: sess.test_name || undefined,
      auto_record: autoRecord,
    });
  };

  const handleResume = async (sessionId: string) => {
    try {
      const fresh = await api.getSession(sessionId);
      onOpenSession(fresh);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reconnect");
    }
  };

  const handleStop = async (sessionId: string) => {
    try {
      await api.stopSession(sessionId);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stop session");
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    try {
      await api.deleteSession(sessionId);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete session");
    }
  };

  const token = getStoredToken() || "<YOUR_JWT>";
  const tunnelCliCmd = `python cli/browsercloud_local.py --port 3000 --token ${token}`;

  const copyTunnelCmd = () => {
    navigator.clipboard.writeText(tunnelCliCmd).catch(() => {});
    setCopiedCmd(true);
    setTimeout(() => setCopiedCmd(false), 2000);
  };

  const activeSessions = sessions.filter((s) => s.status === "running" || s.status === "starting");
  const pastSessions = sessions.filter((s) => s.status !== "running" && s.status !== "starting");

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70 backdrop-blur">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-6">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-indigo-600 flex items-center justify-center">
                <Globe className="w-5 h-5 text-white" />
              </div>
              <span className="font-bold text-white">BrowserCloud</span>
            </div>

            {/* Primary Tabs: Live Testing vs All Tests Panel */}
            <nav className="flex items-center gap-1 bg-slate-950 p-1 rounded-lg border border-slate-800">
              <button
                onClick={() => setActiveTab("live")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  activeTab === "live"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <Play className="w-3.5 h-3.5" />
                Live Testing
              </button>
              <button
                onClick={() => setActiveTab("tests")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  activeTab === "tests"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <ClipboardList className="w-3.5 h-3.5" />
                All Tests ({sessions.length})
              </button>
              <button
                onClick={() => setActiveTab("lowcode")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  activeTab === "lowcode"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <Sparkles className="w-3.5 h-3.5" />
                Low-Code
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              onClick={toggleTheme}
              className="p-2 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 hover:border-slate-700 transition"
              title={darkMode ? "Switch to Light Mode" : "Switch to Dark Mode"}
            >
              {darkMode ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
            </button>
            <button
              onClick={() => setShowDevTools((v) => !v)}
              className={`hidden md:flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg border transition ${
                showDevTools
                  ? "bg-indigo-600/20 border-indigo-500 text-indigo-300"
                  : "bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700"
              }`}
            >
              <Terminal className="w-3.5 h-3.5" />
              Tunnel & Grid
            </button>
            <button
              onClick={() => setShowSecurity(true)}
              className={`flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg border transition ${
                user.totp_enabled
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                  : "bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700"
              }`}
              title="Manage 2FA Security"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              {user.totp_enabled ? "2FA On" : "2FA"}
            </button>
            <span className="text-xs text-slate-400 hidden lg:inline">{user.email}</span>
            <button
              onClick={onLogout}
              className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-white px-2.5 py-1.5 rounded-lg hover:bg-slate-800 transition"
            >
              <LogOut className="w-4 h-4" />
              Logout
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-8 space-y-8">
        {error && (
          <div className="p-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-300 text-sm">
            {error}
          </div>
        )}

        {/* Local Tunnel & Playwright Grid Drawer */}
        {showDevTools && (
          <section className="bg-slate-900 border border-indigo-500/30 rounded-2xl p-6 space-y-5">
            <div className="grid md:grid-cols-2 gap-6">
              <div>
                <h3 className="text-sm font-semibold text-white mb-1">
                  Local Testing Tunnel (BrowserStack Local)
                </h3>
                <p className="text-xs text-slate-400 mb-3">
                  Expose a local app (e.g. localhost:3000) to remote browser containers:
                </p>
                <div className="bg-slate-950 border border-slate-800 rounded-lg p-3 flex items-center justify-between gap-2">
                  <code className="text-[11px] text-indigo-300 truncate">{tunnelCliCmd}</code>
                  <button
                    onClick={copyTunnelCmd}
                    className="p-1.5 rounded bg-slate-800 hover:bg-indigo-600 text-slate-300 hover:text-white shrink-0"
                    title="Copy command"
                  >
                    <Copy className="w-3.5 h-3.5" />
                  </button>
                </div>
                {copiedCmd && (
                  <p className="text-[11px] text-emerald-400 mt-1">Copied tunnel CLI command!</p>
                )}
                {tunnels.length > 0 && (
                  <div className="mt-3 space-y-2">
                    <div className="text-[11px] font-semibold text-emerald-400 uppercase">
                      Active Tunnels ({tunnels.length})
                    </div>
                    {tunnels.map((t) => (
                      <div
                        key={t.tunnel_id}
                        className="flex items-center justify-between bg-slate-950 border border-emerald-500/30 rounded-lg px-3 py-2 text-xs"
                      >
                        <span className="text-slate-200 truncate">{t.container_url}</span>
                        <button
                          onClick={() => setStartUrl(t.container_url)}
                          className="text-indigo-400 hover:text-indigo-300 font-semibold ml-2 shrink-0"
                        >
                          Use URL
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h3 className="text-sm font-semibold text-white mb-1">
                  Automated Testing Grid (Playwright CDP)
                </h3>
                <p className="text-xs text-slate-400 mb-3">
                  Connect Playwright directly to any running Chrome or Edge container:
                </p>
                <pre className="bg-slate-950 border border-slate-800 rounded-lg p-3 text-[11px] text-slate-300 overflow-x-auto">
{`import { chromium } from "playwright";

const browser = await chromium.connectOverCDP(
  "ws://localhost:8000/ws/grid/<SESSION_ID>/cdp?token=<WS_TOKEN>"
);`}
                </pre>
              </div>
            </div>
          </section>
        )}

        {activeTab === "tests" ? (
          <AllTestsPanel
            sessions={sessions}
            onRefresh={loadData}
            onRelaunch={handleRelaunch}
            onResume={handleResume}
            onOpenSession={onOpenSession}
          />
        ) : activeTab === "lowcode" ? (
          <LowCodePanel onTestFinished={loadData} onOpenSession={onOpenSession} />
        ) : (
          <>
            <ProjectWorkspaceBar
              projects={projects}
              selectedProjectId={selectedProjectId}
              onSelectProject={(proj) => {
                onSelectProjectId(proj?.id || "");
              }}
              onProjectsChanged={loadData}
            />

            {/* Launcher Card */}
            <section className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl">
              <h2 className="text-lg font-semibold text-white mb-1">Start a Live Browser Session</h2>
              <p className="text-sm text-slate-400 mb-6">
                Launch an isolated Docker browser container with desktop or mobile emulation.
              </p>

              <form onSubmit={handleLaunch} className="space-y-6">
                {/* Browser Picker */}
                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
                    1. Select Browser
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    {browsers.map((b) => {
                      const selected = b.id === selectedBrowserId;
                      return (
                        <button
                          type="button"
                          key={b.id}
                          onClick={() => setSelectedBrowserId(b.id)}
                          className={`p-4 rounded-xl border text-left transition ${
                            selected
                              ? "bg-indigo-600/15 border-indigo-500 text-white"
                              : "bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700"
                          }`}
                        >
                          <div className="font-semibold">{b.display_name}</div>
                          <div className="text-xs text-slate-400 mt-0.5">
                            Version: {b.version} • Linux Container
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Device & Viewport Presets */}
                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
                    2. Device & Viewport Preset
                  </label>
                  <div className="flex flex-wrap gap-2">
                    {DEVICE_PRESETS.map((preset, idx) => {
                      const Icon = preset.icon;
                      const active = idx === presetIdx;
                      return (
                        <button
                          type="button"
                          key={preset.label}
                          onClick={() => setPresetIdx(idx)}
                          className={`flex items-center gap-2 px-3.5 py-2 rounded-lg border text-sm transition ${
                            active
                              ? "bg-indigo-600 border-indigo-500 text-white"
                              : "bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700"
                          }`}
                        >
                          <Icon className="w-4 h-4" />
                          <span>{preset.label}</span>
                          <span className="text-xs opacity-75">
                            {preset.width}×{preset.height}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* URL, Optional Test Name, Auto-Record & Launch */}
                <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                  <input
                    type="text"
                    value={startUrl}
                    onChange={(e) => setStartUrl(e.target.value)}
                    placeholder="https://example.com"
                    className="md:col-span-6 px-4 py-3 bg-slate-950 border border-slate-800 rounded-xl text-sm text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                  />
                  <input
                    type="text"
                    value={testName}
                    onChange={(e) => setTestName(e.target.value)}
                    placeholder="Optional test name (e.g. Login 2FA)"
                    className="md:col-span-3 px-4 py-3 bg-slate-950 border border-slate-800 rounded-xl text-sm text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                  />
                  <button
                    type="submit"
                    disabled={launching || !selectedBrowserId}
                    className="md:col-span-3 flex items-center justify-center gap-2 px-6 py-3 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-semibold text-sm rounded-xl transition"
                  >
                    <Play className="w-4 h-4" />
                    {launching ? "Starting..." : "Launch Session"}
                  </button>
                </div>

                <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={autoRecord}
                    onChange={(e) => setAutoRecord(e.target.checked)}
                    className="rounded border-slate-700 bg-slate-950 text-indigo-600"
                  />
                  <Video className="w-3.5 h-3.5 text-indigo-400" />
                  Auto-record video for this session (saved automatically when session ends)
                </label>
              </form>
            </section>

            {/* Active Sessions */}
            {activeSessions.length > 0 && (
              <section className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
                    Active Sessions ({activeSessions.length}/{user.max_concurrent_sessions})
                  </h3>
                  <button
                    onClick={loadData}
                    className="text-xs text-slate-400 hover:text-white flex items-center gap-1"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    Refresh
                  </button>
                </div>
                <div className="grid gap-3">
                  {activeSessions.map((s) => (
                    <div
                      key={s.id}
                      className="bg-slate-900 border border-emerald-500/30 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                          <span className="font-semibold text-white">
                            {s.test_name || s.browser_display_name || "Browser"}{" "}
                            {s.device_name ? `• ${s.device_name}` : ""} ({s.width}×{s.height})
                          </span>
                        </div>
                        <p className="text-xs text-slate-400 mt-1 truncate max-w-md">{s.start_url}</p>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => handleResume(s.id)}
                          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition"
                        >
                          Open Live View
                        </button>
                        <button
                          onClick={() => handleStop(s.id)}
                          className="px-3 py-2 rounded-lg bg-red-500/15 hover:bg-red-500/25 text-red-300 text-xs font-semibold flex items-center gap-1 transition"
                        >
                          <Square className="w-3.5 h-3.5" />
                          Stop
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            )}

            {/* Recent History Preview */}
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
                  Recent Sessions
                </h3>
                <button
                  onClick={() => setActiveTab("tests")}
                  className="text-xs text-indigo-400 hover:text-indigo-300 font-semibold"
                >
                  Open All Tests Panel →
                </button>
              </div>
              {pastSessions.length === 0 ? (
                <div className="bg-slate-900/50 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-500">
                  No completed sessions yet. Launch a browser above to get started.
                </div>
              ) : (
                <div className="bg-slate-900 border border-slate-800 rounded-xl divide-y divide-slate-800">
                  {pastSessions.slice(0, 8).map((s) => (
                    <div
                      key={s.id}
                      onClick={() => setSelectedHistorySession(s)}
                      className="p-4 flex items-center justify-between text-sm hover:bg-slate-800/50 cursor-pointer transition"
                    >
                      <div className="min-w-0">
                        <div className="font-medium text-slate-200">
                          {s.test_name || s.browser_display_name || "Browser"}{" "}
                          {s.device_name ? `• ${s.device_name}` : ""} • {s.width}×{s.height}
                        </div>
                        <div className="text-xs text-slate-500 truncate max-w-md">{s.start_url}</div>
                      </div>
                      <div className="flex items-center gap-3 text-xs text-slate-400 shrink-0">
                        <span className="hidden sm:flex items-center gap-1">
                          <Clock className="w-3.5 h-3.5" />
                          {new Date(s.started_at).toLocaleString()}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 capitalize">
                          {s.test_status !== "unmarked" ? s.test_status : s.status}
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleRelaunch(s);
                          }}
                          className="px-2.5 py-1 rounded-md bg-indigo-600/20 hover:bg-indigo-600 text-indigo-300 hover:text-white font-medium transition"
                        >
                          Re-launch
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteSession(s.id);
                          }}
                          className="p-1.5 rounded-md bg-slate-800 hover:bg-red-600/30 text-slate-400 hover:text-red-300 transition"
                          title="Delete session"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}
      </main>

      {selectedHistorySession && (
        <SessionDetailsModal
          session={selectedHistorySession}
          onClose={() => setSelectedHistorySession(null)}
          onRelaunch={handleRelaunch}
        />
      )}

      {showSecurity && (
        <SecurityModal
          user={user}
          onUserUpdated={onUserUpdated}
          onClose={() => setShowSecurity(false)}
        />
      )}
    </div>
  );
}
