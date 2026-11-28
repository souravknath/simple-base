import { FormEvent, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Code2,
  Copy,
  Download,
  Eye,
  FileText,
  Play,
  Plus,
  Sparkles,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { api, BrowserSession, LowCodeStep, LowCodeTest, RunLowCodeResult } from "../api/client";

interface LowCodePanelProps {
  onTestFinished?: () => void;
  onOpenSession?: (session: BrowserSession) => void;
}

export function LowCodePanel({ onTestFinished, onOpenSession }: LowCodePanelProps) {
  const [tests, setTests] = useState<LowCodeTest[]>([]);
  const [loading, setLoading] = useState(true);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [runBrowser, setRunBrowser] = useState<"chrome" | "edge">("chrome");
  const [activeReport, setActiveReport] = useState<{
    testName: string;
    run: RunLowCodeResult;
  } | null>(null);
  const [historyFor, setHistoryFor] = useState<{
    test: LowCodeTest;
    runs: RunLowCodeResult[];
  } | null>(null);
  const [exportedCode, setExportedCode] = useState<{
    name: string;
    playwright: string;
    vitest: string;
    tab: "playwright" | "vitest";
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Quick manual builder state
  const [showBuilder, setShowBuilder] = useState(false);
  const [newName, setNewName] = useState("");
  const [newUrl, setNewUrl] = useState("https://example.com");
  const [newSteps, setNewSteps] = useState<LowCodeStep[]>([
    {
      action: "assert_text",
      description: 'Verify "Example Domain" is visible',
      selectors: [],
      value: "Example Domain",
      timeout_ms: 8000,
    },
  ]);

  const loadTests = async () => {
    try {
      const list = await api.listLowCodeTests();
      setTests(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load low-code tests");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTests();
  }, []);

  const handleAddStep = () => {
    setNewSteps((prev) => [
      ...prev,
      {
        action: "click",
        description: "Click element",
        selectors: ["a"],
        value: "",
        timeout_ms: 8000,
      },
    ]);
  };

  const handleCreateTest = async (e: FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setError(null);
    try {
      await api.createLowCodeTest({
        name: newName.trim(),
        start_url: newUrl.trim(),
        steps: newSteps,
      });
      setNewName("");
      setShowBuilder(false);
      await loadTests();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create test");
    }
  };

  const handleRun = async (test: LowCodeTest) => {
    setError(null);
    setRunningId(test.id);
    try {
      const res = await api.runLowCodeTest(test.id, {
        browser_name: runBrowser,
        width: 1280,
        height: 800,
      });
      setActiveReport({ testName: test.name, run: res });
      await loadTests();
      onTestFinished?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Test execution failed");
    } finally {
      setRunningId(null);
    }
  };

  const handleRunLive = async (test: LowCodeTest) => {
    setError(null);
    setRunningId(test.id);
    try {
      const sess = await api.runLowCodeTestLive(test.id, {
        browser_name: runBrowser,
        width: 1280,
        height: 800,
      });
      onOpenSession?.(sess);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start live replay");
    } finally {
      setRunningId(null);
    }
  };

  const handleOpenHistory = async (test: LowCodeTest) => {
    setError(null);
    try {
      const runs = await api.listTestRuns(test.id);
      setHistoryFor({ test, runs });
      if (runs.length > 0) {
        setActiveReport({ testName: test.name, run: runs[0] });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load run history");
    }
  };

  const handleDownloadSpec = (name: string, code: string, ext: ".spec.ts" | ".test.ts") => {
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "test";
    const blob = new Blob([code], { type: "text/typescript" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${slug}${ext}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDownloadHtmlReport = async (runId: string) => {
    try {
      const url = await api.downloadHtmlReport(runId);
      const a = document.createElement("a");
      a.href = url;
      a.download = `browsercloud-report-${runId.slice(0, 8)}.html`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to download report");
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteLowCodeTest(id);
      setTests((prev) => prev.filter((t) => t.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-indigo-400" />
            <h2 className="text-lg font-bold text-white">
              Auto-Generated Playwright Tests & Failure Reports
            </h2>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Record your app inside any Live Chrome/Edge session (click <strong>Steps</strong>) to
            auto-write Playwright <code>.spec.ts</code> tests, re-run them anytime, and get
            detailed Pass/Fail HTML reports + MP4 video & failure screenshots.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={runBrowser}
            onChange={(e) => setRunBrowser(e.target.value as "chrome" | "edge")}
            className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
          >
            <option value="chrome">Run on Chrome</option>
            <option value="edge">Run on Edge</option>
          </select>
          <button
            onClick={() => setShowBuilder((v) => !v)}
            className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition"
          >
            <Plus className="w-4 h-4" />
            New Test
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-300 text-xs">
          {error}
        </div>
      )}

      {/* Manual No-Code Builder */}
      {showBuilder && (
        <form
          onSubmit={handleCreateTest}
          className="bg-slate-900 border border-indigo-500/40 rounded-2xl p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">Create Playwright Test Case</h3>
            <button type="button" onClick={() => setShowBuilder(false)} className="text-slate-400 hover:text-white">
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="grid sm:grid-cols-2 gap-3">
            <input
              type="text"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Test Name (e.g., Login & Checkout Smoke)"
              className="px-3.5 py-2.5 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
            />
            <input
              type="text"
              required
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
              placeholder="Start URL (https://example.com)"
              className="px-3.5 py-2.5 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
            />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400">Steps ({newSteps.length})</span>
              <button
                type="button"
                onClick={handleAddStep}
                className="text-xs text-indigo-400 hover:text-indigo-300 font-medium"
              >
                + Add Step
              </button>
            </div>
            {newSteps.map((step, idx) => (
              <div
                key={idx}
                className="grid grid-cols-1 sm:grid-cols-12 gap-2 bg-slate-950 border border-slate-800 rounded-lg p-2.5"
              >
                <select
                  value={step.action}
                  onChange={(e) => {
                    const copy = [...newSteps];
                    copy[idx] = { ...copy[idx], action: e.target.value };
                    setNewSteps(copy);
                  }}
                  className="sm:col-span-2 bg-slate-900 border border-slate-800 rounded px-2 py-1.5 text-xs text-slate-200"
                >
                  <option value="click">Click</option>
                  <option value="fill">Type Text</option>
                  <option value="press">Press Key</option>
                  <option value="assert_text">Assert Text</option>
                  <option value="goto">Go to URL</option>
                  <option value="scroll">Scroll (px)</option>
                  <option value="wait">Wait (ms)</option>
                </select>
                <input
                  type="text"
                  value={step.selectors[0] || ""}
                  onChange={(e) => {
                    const copy = [...newSteps];
                    copy[idx] = { ...copy[idx], selectors: e.target.value ? [e.target.value] : [] };
                    setNewSteps(copy);
                  }}
                  placeholder="CSS selector (for click/fill)"
                  className="sm:col-span-4 bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-white"
                />
                <input
                  type="text"
                  value={step.value || ""}
                  onChange={(e) => {
                    const copy = [...newSteps];
                    copy[idx] = { ...copy[idx], value: e.target.value };
                    setNewSteps(copy);
                  }}
                  placeholder="Value / Expected text"
                  className="sm:col-span-3 bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-white"
                />
                <input
                  type="text"
                  value={step.description}
                  onChange={(e) => {
                    const copy = [...newSteps];
                    copy[idx] = { ...copy[idx], description: e.target.value };
                    setNewSteps(copy);
                  }}
                  placeholder="Human description"
                  className="sm:col-span-2 bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-white"
                />
                <button
                  type="button"
                  onClick={() => setNewSteps((prev) => prev.filter((_, i) => i !== idx))}
                  className="sm:col-span-1 flex items-center justify-center text-slate-500 hover:text-red-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>

          <button
            type="submit"
            className="px-5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
          >
            Save & Auto-Generate Playwright Test
          </button>
        </form>
      )}

      {/* Detailed Execution / Failure Report Card */}
      {activeReport && (
        <div
          className={`bg-slate-900 border rounded-2xl p-5 space-y-4 ${
            activeReport.run.status === "passed"
              ? "border-emerald-500/40"
              : "border-red-500/50"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              {activeReport.run.status === "passed" ? (
                <CheckCircle2 className="w-5 h-5 text-emerald-400" />
              ) : (
                <XCircle className="w-5 h-5 text-red-400" />
              )}
              <div>
                <div className="text-sm font-bold text-white">
                  {activeReport.testName} — {activeReport.run.status.toUpperCase()}
                </div>
                <div className="text-[11px] text-slate-400">
                  {activeReport.run.passed_steps}/{activeReport.run.total_steps} steps passed •{" "}
                  {activeReport.run.duration_ms}ms • Browser: {activeReport.run.browser_name} •
                  Video & Failure Screenshot saved in All Tests
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => handleDownloadHtmlReport(activeReport.run.id)}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
              >
                <Download className="w-3.5 h-3.5" />
                Download HTML Report
              </button>
              <button
                onClick={() => setActiveReport(null)}
                className="p-1.5 text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Step-by-Step Breakdown */}
          <div className="space-y-1.5">
            {activeReport.run.step_results.map((r) => (
              <div
                key={r.step}
                className={`flex flex-wrap items-center justify-between gap-2 text-xs rounded-lg px-3 py-2 border ${
                  r.status === "passed"
                    ? "bg-slate-950 border-slate-800"
                    : "bg-red-500/10 border-red-500/40"
                }`}
              >
                <div className="flex items-center gap-2">
                  <span
                    className={`font-bold ${
                      r.status === "passed" ? "text-emerald-400" : "text-red-400"
                    }`}
                  >
                    #{r.step} {r.status.toUpperCase()}
                  </span>
                  <span className="text-slate-200">{r.description}</span>
                  {r.healed_selector && (
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px]">
                      Self-Healed: {r.healed_selector}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-3">
                  {r.error && <span className="text-red-300 font-medium">{r.error}</span>}
                  {r.duration_ms !== undefined && (
                    <span className="text-slate-500 font-mono text-[11px]">{r.duration_ms}ms</span>
                  )}
                </div>
              </div>
            ))}
          </div>

          {/* Console Exceptions if any */}
          {activeReport.run.console_errors?.length > 0 && (
            <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 space-y-1">
              <div className="text-xs font-semibold text-amber-300 flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5" />
                Browser Console Exceptions ({activeReport.run.console_errors.length})
              </div>
              {activeReport.run.console_errors.map((err, i) => (
                <code key={i} className="block text-[11px] text-amber-200">
                  {err}
                </code>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Run History Selector (when Reports clicked) */}
      {historyFor && (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-white">
              Run History for "{historyFor.test.name}" ({historyFor.runs.length} runs)
            </span>
            <button onClick={() => setHistoryFor(null)} className="text-slate-400 hover:text-white">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          {historyFor.runs.length === 0 ? (
            <p className="text-xs text-slate-500">No runs yet. Click Run in Cloud to execute.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {historyFor.runs.map((r) => (
                <button
                  key={r.id}
                  onClick={() => setActiveReport({ testName: historyFor.test.name, run: r })}
                  className={`px-3 py-1.5 rounded-lg border text-xs flex items-center gap-2 transition ${
                    r.status === "passed"
                      ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                      : "bg-red-500/10 border-red-500/30 text-red-300"
                  }`}
                >
                  <span className="font-bold uppercase">{r.status}</span>
                  <span>
                    {r.passed_steps}/{r.total_steps}
                  </span>
                  <span className="text-[10px] opacity-75">
                    {new Date(r.created_at).toLocaleTimeString()}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Saved Playwright / Low-Code Tests List */}
      {loading ? (
        <div className="text-center py-12 text-sm text-slate-500">Loading tests...</div>
      ) : tests.length === 0 ? (
        <div className="bg-slate-900/50 border border-slate-800 rounded-2xl p-10 text-center space-y-2">
          <p className="text-sm text-slate-300 font-medium">No Recorded Playwright Tests yet</p>
          <p className="text-xs text-slate-500">
            Launch a Chrome/Edge session, click <strong>Steps</strong> in the toolbar to record
            your app flow, and BrowserCloud will auto-write the Playwright test for you.
          </p>
        </div>
      ) : (
        <div className="grid gap-3">
          {tests.map((t) => (
            <div
              key={t.id}
              className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-white text-sm">{t.name}</span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                      t.last_status === "passed"
                        ? "bg-emerald-500/15 text-emerald-400"
                        : t.last_status === "failed"
                          ? "bg-red-500/15 text-red-400"
                          : "bg-slate-800 text-slate-400"
                    }`}
                  >
                    {t.last_status.replace("_", " ")}
                  </span>
                </div>
                <div className="text-xs text-slate-400 truncate mt-0.5">
                  {t.start_url} • {t.steps.length} steps
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  disabled={runningId !== null}
                  onClick={() => handleRunLive(t)}
                  className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold transition"
                  title="Open live browser canvas and watch every step execute in real time"
                >
                  <Eye className="w-3.5 h-3.5" />
                  {runningId === t.id ? "Starting..." : "Watch Live"}
                </button>
                <button
                  disabled={runningId !== null}
                  onClick={() => handleRun(t)}
                  className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-semibold transition"
                >
                  <Play className="w-3.5 h-3.5" />
                  {runningId === t.id ? "Running..." : "Re-run Test"}
                </button>
                <button
                  onClick={() => handleOpenHistory(t)}
                  className="flex items-center gap-1 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium"
                  title="View Run History & Failure Reports"
                >
                  <FileText className="w-3.5 h-3.5 text-indigo-400" />
                  Reports
                </button>
                <button
                  onClick={() =>
                    setExportedCode({
                      name: t.name,
                      playwright: t.playwright_code,
                      vitest: t.vitest_code || t.playwright_code,
                      tab: "playwright",
                    })
                  }
                  className="flex items-center gap-1 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium"
                  title="View / Download Playwright (.spec.ts) or Vitest (.test.ts)"
                >
                  <Code2 className="w-3.5 h-3.5" />
                  Code
                </button>
                <button
                  onClick={() => handleDelete(t.id)}
                  className="p-2 rounded-lg bg-slate-800 hover:bg-red-600/30 text-slate-400 hover:text-red-300"
                  title="Delete Test"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Playwright / Vitest Code Modal */}
      {exportedCode && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-2xl p-5 space-y-3 shadow-2xl">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <span className="text-sm font-semibold text-white">
                  Auto-Generated Test: {exportedCode.name}
                </span>
                <div className="flex bg-slate-950 rounded-lg p-0.5 border border-slate-800 text-[11px] font-semibold">
                  <button
                    type="button"
                    onClick={() => setExportedCode({ ...exportedCode, tab: "playwright" })}
                    className={`px-2.5 py-1 rounded-md transition ${
                      exportedCode.tab === "playwright"
                        ? "bg-indigo-600 text-white"
                        : "text-slate-400 hover:text-white"
                    }`}
                  >
                    Playwright (.spec.ts)
                  </button>
                  <button
                    type="button"
                    onClick={() => setExportedCode({ ...exportedCode, tab: "vitest" })}
                    className={`px-2.5 py-1 rounded-md transition ${
                      exportedCode.tab === "vitest"
                        ? "bg-emerald-600 text-white"
                        : "text-slate-400 hover:text-white"
                    }`}
                  >
                    Vitest (.test.ts)
                  </button>
                </div>
              </div>
              <button
                onClick={() => setExportedCode(null)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <pre className="bg-slate-950 border border-slate-800 rounded-xl p-4 text-xs text-indigo-300 overflow-x-auto max-h-96">
              {exportedCode.tab === "vitest" ? exportedCode.vitest : exportedCode.playwright}
            </pre>
            <div className="flex items-center gap-2">
              <button
                onClick={() =>
                  handleDownloadSpec(
                    exportedCode.name,
                    exportedCode.tab === "vitest" ? exportedCode.vitest : exportedCode.playwright,
                    exportedCode.tab === "vitest" ? ".test.ts" : ".spec.ts"
                  )
                }
                className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
              >
                <Download className="w-3.5 h-3.5" />
                Download {exportedCode.tab === "vitest" ? ".test.ts" : ".spec.ts"}
              </button>
              <button
                onClick={() =>
                  navigator.clipboard
                    .writeText(
                      exportedCode.tab === "vitest" ? exportedCode.vitest : exportedCode.playwright
                    )
                    .catch(() => {})
                }
                className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold"
              >
                <Copy className="w-3.5 h-3.5" />
                Copy Code
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
