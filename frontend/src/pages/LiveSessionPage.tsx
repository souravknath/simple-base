import { useCallback, useEffect, useRef, useState } from "react";
import RFB from "@novnc/novnc";
import {
  ArrowLeft,
  Camera,
  CheckCircle2,
  Circle,
  ClipboardPaste,
  Code2,
  Download,
  Film,
  Image as ImageIcon,
  Maximize2,
  Monitor,
  RotateCw,
  ScanEye,
  Sparkles,
  Square,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import {
  AccessibilityReport,
  api,
  Artifact,
  BrowserSession,
  EdgeCaseSuggestion,
  LiveReplayStatus,
  LowCodeStep,
  LowCodeTest,
} from "../api/client";
import { BrowserCanvas } from "../components/BrowserCanvas";

const RESOLUTIONS = [
  { label: "1920×1080", width: 1920, height: 1080 },
  { label: "1440×900", width: 1440, height: 900 },
  { label: "1280×800", width: 1280, height: 800 },
  { label: "768×1024", width: 768, height: 1024 },
  { label: "412×915", width: 412, height: 915 },
  { label: "390×844", width: 390, height: 844 },
];

interface LiveSessionPageProps {
  session: BrowserSession;
  selectedProjectId?: string;
  onExit: () => void;
}

export function LiveSessionPage({ session, selectedProjectId, onExit }: LiveSessionPageProps) {
  const [currentSession, setCurrentSession] = useState<BrowserSession>(session);
  const [streamStatus, setStreamStatus] = useState<"connecting" | "connected" | "disconnected">(
    "connecting"
  );
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [clipboardOpen, setClipboardOpen] = useState(false);
  const [clipboardText, setClipboardText] = useState("");
  const [cdpOpen, setCdpOpen] = useState(false);
  const [a11yOpen, setA11yOpen] = useState(false);
  const [a11yReport, setA11yReport] = useState<AccessibilityReport | null>(null);
  const [stepRecorderOpen, setStepRecorderOpen] = useState(false);
  const [recordingSteps, setRecordingSteps] = useState(false);
  const [recordedSteps, setRecordedSteps] = useState<LowCodeStep[]>([]);
  const [manualAsserts, setManualAsserts] = useState<LowCodeStep[]>([]);
  const [existingTests, setExistingTests] = useState<LowCodeTest[]>([]);
  const [targetTestId, setTargetTestId] = useState<string>(session.lowcode_test_id || "");
  const [recorderView, setRecorderView] = useState<"steps" | "code" | "edges">("steps");
  const [edgeSuggestions, setEdgeSuggestions] = useState<EdgeCaseSuggestion[]>([]);
  const [savedEdgeIds, setSavedEdgeIds] = useState<Record<string, boolean>>({});
  const [lowcodeTestName, setLowcodeTestName] = useState("");
  const [assertTextInput, setAssertTextInput] = useState("");
  const isLiveReplay = Boolean(session.test_name?.startsWith("[Live Replay]"));
  const [liveReplayOpen, setLiveReplayOpen] = useState(isLiveReplay);
  const [liveReplay, setLiveReplay] = useState<LiveReplayStatus | null>(null);
  const [isRecording, setIsRecording] = useState(Boolean(session.is_recording));
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const rfbRef = useRef<RFB | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3000);
  };

  useEffect(() => {
    api.listArtifacts(session.id).then(setArtifacts).catch(() => {});
  }, [session.id]);

  // Keep session alive with periodic heartbeat
  useEffect(() => {
    const hb = setInterval(() => {
      api.heartbeat(session.id).catch(() => {});
    }, 30_000);
    const timer = setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => {
      clearInterval(hb);
      clearInterval(timer);
    };
  }, [session.id]);

  // Poll live replay step progress when watching a live automated replay
  useEffect(() => {
    if (!isLiveReplay) return;
    let active = true;
    const poll = () => {
      api
        .getLiveReplayStatus(session.id)
        .then((st) => {
          if (active) setLiveReplay(st);
        })
        .catch(() => {});
    };
    poll();
    const id = setInterval(poll, 800);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [isLiveReplay, session.id]);

  // Load existing Low-Code tests so the user can choose to append to any existing recording
  useEffect(() => {
    if (!stepRecorderOpen) return;
    api
      .listLowCodeTests()
      .then((list) => {
        setExistingTests(list);
        if (!targetTestId && currentSession.lowcode_test_id) {
          setTargetTestId(currentSession.lowcode_test_id);
        }
      })
      .catch(() => {});
  }, [stepRecorderOpen, currentSession.lowcode_test_id, targetTestId]);

  const allCapturedSteps = [...recordedSteps, ...manualAsserts];

  // Poll recorded low-code steps while step recorder is active
  useEffect(() => {
    if (!recordingSteps) return;
    const id = setInterval(() => {
      api
        .syncRecordedSteps(session.id)
        .then(setRecordedSteps)
        .catch(() => {});
    }, 2000);
    return () => clearInterval(id);
  }, [recordingSteps, session.id]);

  // Auto-generate live Edge-Case test suggestions whenever recorded steps grow
  useEffect(() => {
    if (allCapturedSteps.length === 0) {
      setEdgeSuggestions([]);
      return;
    }
    api
      .suggestEdgeCases({
        test_name: lowcodeTestName.trim() || currentSession.test_name || "Recorded Test",
        start_url: currentSession.start_url,
        steps: allCapturedSteps,
      })
      .then(setEdgeSuggestions)
      .catch(() => {});
  }, [allCapturedSteps.length, lowcodeTestName, currentSession.start_url, currentSession.test_name]);

  const handleSaveEdgeCase = async (edge: EdgeCaseSuggestion) => {
    setBusy(true);
    try {
      const saved = await api.createLowCodeTest({
        name: edge.title,
        description: `[${edge.category}] ${edge.reason}`,
        start_url: edge.start_url,
        steps: edge.steps,
        project_id: selectedProjectId || undefined,
      });
      setSavedEdgeIds((prev) => ({ ...prev, [edge.id]: true }));
      const filesMsg =
        saved.generated_files && saved.generated_files.length > 0
          ? ` (${saved.generated_files[0]})`
          : "";
      showToast(`Generated edge-case Playwright test${filesMsg}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to save edge-case test");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleStepRecorder = async () => {
    if (!recordingSteps) {
      setBusy(true);
      try {
        await api.startStepRecorder(session.id);
        setRecordedSteps([]);
        setManualAsserts([]);
        setRecordingSteps(true);
        setStepRecorderOpen(true);
        setLiveReplayOpen(false);
        setDrawerOpen(false);
        setA11yOpen(false);
        showToast("Step Recorder started! Click & type in the browser to capture new steps.");
      } catch (err) {
        showToast(err instanceof Error ? err.message : "Failed to start step recorder");
      } finally {
        setBusy(false);
      }
    } else {
      setStepRecorderOpen((o) => !o);
    }
  };

  const handleSaveLowCodeTest = async (saveAsNew = false) => {
    setBusy(true);
    try {
      const latest = await api.syncRecordedSteps(session.id, true).catch(() => recordedSteps);
      const browserSteps = latest.length > 0 ? latest : recordedSteps;
      const stepsToSave = [...browserSteps, ...manualAsserts];

      if (stepsToSave.length === 0) {
        showToast("No new steps recorded yet — interact with the browser first.");
        return;
      }

      const appendId = !saveAsNew ? (targetTestId || currentSession.lowcode_test_id || "") : "";
      if (appendId) {
        const updated = await api.appendStepsToLowCodeTest(appendId, stepsToSave, {
          source_session_id: currentSession.id,
          project_id: selectedProjectId || undefined,
        });
        setCurrentSession((prev) => ({ ...prev, lowcode_test_id: updated.id }));
        setTargetTestId(updated.id);
        setLiveReplay((prev) =>
          prev
            ? {
                ...prev,
                steps: updated.steps,
                total_steps: updated.steps.length,
              }
            : prev
        );
        setRecordingSteps(false);
        setStepRecorderOpen(false);
        if (isLiveReplay) setLiveReplayOpen(true);
        setRecordedSteps([]);
        setManualAsserts([]);
        const filesMsg =
          updated.generated_files && updated.generated_files.length > 0
            ? ` • Updated ${updated.generated_files[0]}`
            : "";
        showToast(
          `Appended +${stepsToSave.length} steps to "${updated.name}" (${updated.steps.length} total)${filesMsg}`
        );
        return;
      }

      const name = lowcodeTestName.trim() || `Recorded Test (${new Date().toLocaleTimeString()})`;
      const saved = await api.createLowCodeTest({
        name,
        start_url: currentSession.start_url,
        steps: stepsToSave,
        source_session_id: currentSession.id,
        project_id: selectedProjectId || undefined,
      });
      setCurrentSession((prev) => ({ ...prev, lowcode_test_id: saved.id }));
      setTargetTestId(saved.id);
      setRecordingSteps(false);
      setStepRecorderOpen(false);
      setRecordedSteps([]);
      setManualAsserts([]);
      setLowcodeTestName("");
      const filesMsg =
        saved.generated_files && saved.generated_files.length > 0
          ? ` & wrote ${saved.generated_files.join(", ")}`
          : "";
      showToast(`Saved "${name}"${filesMsg}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to save low-code test");
    } finally {
      setBusy(false);
    }
  };

  const handleMarkStatus = async (status: "passed" | "failed") => {
    try {
      const updated = await api.reviewSession(session.id, { test_status: status });
      setCurrentSession((prev) => ({ ...prev, test_status: updated.test_status }));
      showToast(`Test marked as ${status.toUpperCase()}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to update test status");
    }
  };

  const handleResize = async (width: number, height: number) => {
    setBusy(true);
    try {
      const updated = await api.resizeSession(session.id, width, height);
      setCurrentSession((prev) => ({ ...prev, width: updated.width, height: updated.height }));
      showToast(`Resized viewport to ${width}×${height}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Resize failed");
    } finally {
      setBusy(false);
    }
  };

  const handleScreenshot = async () => {
    setBusy(true);
    try {
      const artifact = await api.takeScreenshot(session.id);
      setArtifacts((prev) => [artifact, ...prev]);
      showToast("Screenshot captured");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Screenshot failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRunA11y = async () => {
    setBusy(true);
    try {
      const report = await api.runAccessibilityScan(session.id);
      setA11yReport(report);
      setA11yOpen(true);
      setDrawerOpen(false);
      showToast(`Accessibility Score: ${report.score}/100 (${report.total_issues} issues)`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Accessibility scan failed");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleRecording = async () => {
    setBusy(true);
    try {
      if (!isRecording) {
        await api.startRecording(session.id);
        setIsRecording(true);
        showToast("Video recording started");
      } else {
        const artifact = await api.stopRecording(session.id);
        setIsRecording(false);
        setArtifacts((prev) => [artifact, ...prev]);
        showToast("Video recording saved to Gallery");
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Recording action failed");
    } finally {
      setBusy(false);
    }
  };

  const handleSendClipboard = () => {
    if (!rfbRef.current || !clipboardText) return;
    rfbRef.current.clipboardPasteFrom(clipboardText);
    setClipboardOpen(false);
    setClipboardText("");
    showToast("Sent text to remote clipboard (press Ctrl+V in browser)");
  };

  const handleDownload = async (artifact: Artifact) => {
    try {
      const url = await api.downloadArtifactBlob(session.id, artifact.id);
      const a = document.createElement("a");
      a.href = url;
      a.download = artifact.file_name;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      showToast("Failed to download artifact");
    }
  };

  const handleStop = async () => {
    setBusy(true);
    try {
      await api.stopSession(session.id);
    } finally {
      setBusy(false);
      onExit();
    }
  };

  const handleDiscard = async () => {
    setBusy(true);
    try {
      await api.deleteSession(session.id);
    } finally {
      setBusy(false);
      onExit();
    }
  };

  const handleFullscreen = () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  };

  const handleStatusChange = useCallback(
    (status: "connecting" | "connected" | "disconnected") => {
      setStreamStatus(status);
    },
    []
  );

  const handleRfbReady = useCallback((rfb: RFB | null) => {
    rfbRef.current = rfb;
  }, []);

  const wsUrl = currentSession.ws_token
    ? api.buildWsUrl(currentSession.id, currentSession.ws_token)
    : "";

  const cdpUrl = currentSession.ws_token
    ? api.buildCdpUrl(currentSession.id, currentSession.ws_token)
    : "";

  const mins = String(Math.floor(elapsedSec / 60)).padStart(2, "0");
  const secs = String(elapsedSec % 60).padStart(2, "0");

  return (
    <div className="h-screen flex flex-col bg-slate-950 text-slate-100">
      {/* Top Toolbar */}
      <header className="h-14 px-4 border-b border-slate-800 bg-slate-900 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <button
            onClick={onExit}
            className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
            title="Back to Dashboard (keeps session running)"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div className="flex items-center gap-2 truncate">
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${
                streamStatus === "connected"
                  ? "bg-emerald-400"
                  : streamStatus === "connecting"
                    ? "bg-amber-400 animate-pulse"
                    : "bg-red-400"
              }`}
            />
            <span className="font-semibold text-sm truncate">
              {currentSession.test_name || currentSession.browser_display_name || "Remote Browser"}
            </span>
            <span className="text-xs text-slate-400 font-mono">
              {mins}:{secs}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {/* Quick Pass / Fail Buttons */}
          <button
            onClick={() => handleMarkStatus("passed")}
            className={`p-1.5 rounded-lg border text-xs transition ${
              currentSession.test_status === "passed"
                ? "bg-emerald-600 border-emerald-500 text-white"
                : "bg-slate-800 border-slate-700 text-emerald-400 hover:border-emerald-500"
            }`}
            title="Mark Test Passed"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={() => handleMarkStatus("failed")}
            className={`p-1.5 rounded-lg border text-xs transition ${
              currentSession.test_status === "failed"
                ? "bg-red-600 border-red-500 text-white"
                : "bg-slate-800 border-slate-700 text-red-400 hover:border-red-500"
            }`}
            title="Mark Test Failed"
          >
            <XCircle className="w-3.5 h-3.5" />
          </button>

          {/* Resolution Switcher */}
          <div className="flex items-center gap-1.5 bg-slate-950 border border-slate-800 rounded-lg px-2 py-1.5">
            <Monitor className="w-3.5 h-3.5 text-slate-400" />
            <select
              disabled={busy}
              value={`${currentSession.width}x${currentSession.height}`}
              onChange={(e) => {
                const [w, h] = e.target.value.split("x").map(Number);
                handleResize(w, h);
              }}
              className="bg-transparent text-xs text-slate-200 focus:outline-none"
            >
              {RESOLUTIONS.map((r) => (
                <option key={r.label} value={`${r.width}x${r.height}`} className="bg-slate-900">
                  {r.label}
                </option>
              ))}
            </select>
          </div>

          {/* Record Toggle */}
          <button
            onClick={handleToggleRecording}
            disabled={busy}
            className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition ${
              isRecording
                ? "bg-red-500/20 border border-red-500/50 text-red-300"
                : "bg-slate-800 hover:bg-slate-700 text-slate-200"
            }`}
          >
            <Circle
              className={`w-3 h-3 ${isRecording ? "fill-red-500 text-red-500 animate-pulse" : ""}`}
            />
            {isRecording ? "REC" : "Record"}
          </button>

          {/* Screenshot */}
          <button
            onClick={handleScreenshot}
            disabled={busy}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium transition"
          >
            <Camera className="w-3.5 h-3.5" />
            Shot
          </button>

          {/* WCAG Accessibility Audit */}
          <button
            onClick={handleRunA11y}
            disabled={busy}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-indigo-600 text-xs font-medium transition"
            title="Run WCAG 2.1 AA Accessibility Audit"
          >
            <ScanEye className="w-3.5 h-3.5" />
            A11y
          </button>

          {/* Low-Code Step Recorder */}
          <button
            onClick={handleToggleStepRecorder}
            disabled={busy}
            className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition ${
              recordingSteps
                ? "bg-indigo-600/25 border border-indigo-500 text-indigo-300"
                : "bg-slate-800 hover:bg-indigo-600 text-slate-200"
            }`}
            title="Record clicks & typing as a reusable Low-Code Test"
          >
            <Sparkles className="w-3.5 h-3.5" />
            {recordingSteps ? `Steps (${allCapturedSteps.length})` : "Steps"}
          </button>

          {/* Clipboard Sync */}
          <button
            onClick={() => {
              setClipboardOpen((o) => !o);
              setCdpOpen(false);
            }}
            className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition"
            title="Send text to remote clipboard"
          >
            <ClipboardPaste className="w-3.5 h-3.5" />
          </button>

          {/* Playwright CDP Info */}
          <button
            onClick={() => {
              setCdpOpen((o) => !o);
              setClipboardOpen(false);
            }}
            className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition"
            title="Playwright CDP Endpoint"
          >
            <Code2 className="w-3.5 h-3.5" />
          </button>

          {/* Gallery */}
          <button
            onClick={() => setDrawerOpen((o) => !o)}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium transition"
          >
            <ImageIcon className="w-3.5 h-3.5" />
            ({artifacts.length})
          </button>

          <button
            onClick={handleFullscreen}
            className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition"
            title="Toggle Fullscreen"
          >
            <Maximize2 className="w-3.5 h-3.5" />
          </button>

          <button
            onClick={handleDiscard}
            disabled={busy}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-red-600/30 text-slate-300 hover:text-red-300 text-xs font-medium transition"
            title="End session & discard (do not save session or recording)"
          >
            <Trash2 className="w-3.5 h-3.5" />
            Discard
          </button>

          <button
            onClick={handleStop}
            disabled={busy}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-red-600 hover:bg-red-500 text-white text-xs font-semibold transition"
            title="End session & save recording to All Tests"
          >
            <Square className="w-3.5 h-3.5" />
            End & Save
          </button>
        </div>
      </header>

      {/* Main Content */}
      <div className="flex-1 flex min-h-0 relative">
        <BrowserCanvas
          wsUrl={wsUrl}
          onStatusChange={handleStatusChange}
          onRfbReady={handleRfbReady}
        />

        {/* Clipboard Popover */}
        {clipboardOpen && (
          <div className="absolute top-3 right-4 z-30 w-80 bg-slate-900 border border-slate-700 rounded-xl p-4 shadow-2xl space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-white">Remote Clipboard Sync</span>
              <button onClick={() => setClipboardOpen(false)} className="text-slate-400 hover:text-white">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <textarea
              rows={3}
              value={clipboardText}
              onChange={(e) => setClipboardText(e.target.value)}
              placeholder="Paste OTP or text here to send to remote browser..."
              className="w-full p-2.5 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white focus:outline-none focus:border-indigo-500"
            />
            <button
              onClick={handleSendClipboard}
              className="w-full py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
            >
              Send to Remote Clipboard
            </button>
          </div>
        )}

        {/* Playwright CDP Popover */}
        {cdpOpen && (
          <div className="absolute top-3 right-4 z-30 w-96 bg-slate-900 border border-slate-700 rounded-xl p-4 shadow-2xl space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-white">Playwright / CDP Grid URL</span>
              <button onClick={() => setCdpOpen(false)} className="text-slate-400 hover:text-white">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <code className="block p-2.5 bg-slate-950 border border-slate-800 rounded-lg text-[11px] text-indigo-300 break-all">
              {cdpUrl}
            </code>
            <button
              onClick={() => {
                navigator.clipboard.writeText(cdpUrl).catch(() => {});
                showToast("Copied CDP WebSocket URL");
                setCdpOpen(false);
              }}
              className="w-full py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
            >
              Copy CDP URL
            </button>
          </div>
        )}

        {/* Live Automated Replay Progress Drawer */}
        {liveReplayOpen && (
          <aside className="w-96 border-l border-slate-800 bg-slate-900 flex flex-col shrink-0">
            <div className="p-4 border-b border-slate-800 flex items-center justify-between">
              <div>
                <div className="font-semibold text-sm text-white flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-indigo-400" />
                  Live Test Replay
                </div>
                <div className="text-[11px] text-slate-400 mt-0.5 capitalize">
                  Status:{" "}
                  <span
                    className={`font-bold ${
                      liveReplay?.status === "passed"
                        ? "text-emerald-400"
                        : liveReplay?.status === "failed"
                          ? "text-red-400"
                          : "text-indigo-400"
                    }`}
                  >
                    {liveReplay?.status || "starting"}
                  </span>{" "}
                  • Step {liveReplay?.current_step ?? 0}/{liveReplay?.total_steps ?? 0}
                </div>
              </div>
              <button
                onClick={() => setLiveReplayOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-3 space-y-2">
              {(liveReplay?.steps || []).length === 0 ? (
                <p className="text-xs text-slate-500 text-center py-8">
                  Connecting to browser & starting automated replay...
                </p>
              ) : (
                (liveReplay?.steps || []).map((step, idx) => {
                  const stepNum = idx + 1;
                  const result = liveReplay?.step_results?.find((r) => r.step === stepNum);
                  const isCurrent =
                    liveReplay?.status === "running" &&
                    liveReplay?.current_step === stepNum &&
                    !result;
                  return (
                    <div
                      key={idx}
                      className={`p-3 rounded-lg border text-xs space-y-1 transition ${
                        result?.status === "passed"
                          ? "bg-emerald-500/10 border-emerald-500/30"
                          : result?.status === "failed"
                            ? "bg-red-500/15 border-red-500/40"
                            : isCurrent
                              ? "bg-indigo-600/20 border-indigo-500"
                              : "bg-slate-950 border-slate-800 opacity-70"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white">
                          {stepNum}. {step.action.toUpperCase()}
                        </span>
                        <span
                          className={`text-[10px] font-bold uppercase ${
                            result?.status === "passed"
                              ? "text-emerald-400"
                              : result?.status === "failed"
                                ? "text-red-400"
                                : isCurrent
                                  ? "text-indigo-300 animate-pulse"
                                  : "text-slate-500"
                          }`}
                        >
                          {result
                            ? `${result.status} (${result.duration_ms ?? 0}ms)`
                            : isCurrent
                              ? "Running..."
                              : "Pending"}
                        </span>
                      </div>
                      <div className="text-slate-200">{step.description}</div>
                      {result?.healed_selector && (
                        <div className="text-[10px] text-amber-300">
                          Self-healed: {result.healed_selector}
                        </div>
                      )}
                      {result?.error && (
                        <div className="text-[11px] text-red-300 font-medium">{result.error}</div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
            <div className="p-3 border-t border-slate-800 space-y-2">
              {currentSession.lowcode_test_id && (
                <button
                  disabled={liveReplay?.status === "running" || liveReplay?.status === "starting"}
                  onClick={async () => {
                    try {
                      await api.replayAgainInSession(currentSession.id);
                      showToast("Re-executing all recorded steps live...");
                    } catch (err) {
                      showToast(err instanceof Error ? err.message : "Failed to re-execute");
                    }
                  }}
                  className="w-full py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
                >
                  <RotateCw
                    className={`w-3.5 h-3.5 ${
                      liveReplay?.status === "running" ? "animate-spin" : ""
                    }`}
                  />
                  {liveReplay?.status === "running" ? "Re-executing..." : "Re-execute All Steps"}
                </button>
              )}
              {liveReplay?.run_id && (
                <button
                  onClick={async () => {
                    try {
                      const url = await api.downloadHtmlReport(liveReplay.run_id!);
                      const a = document.createElement("a");
                      a.href = url;
                      a.download = `live-replay-report-${liveReplay.run_id!.slice(0, 8)}.html`;
                      a.click();
                      URL.revokeObjectURL(url);
                    } catch {
                      showToast("Failed to download HTML report");
                    }
                  }}
                  className="w-full py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download HTML Report
                </button>
              )}
            </div>
          </aside>
        )}

        {/* Low-Code Step Recorder Drawer */}
        {stepRecorderOpen && (
          <aside className="w-96 border-l border-slate-800 bg-slate-900 flex flex-col shrink-0">
            <div className="p-4 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-indigo-400" />
                <span className="font-semibold text-sm text-white">Low-Code Step Recorder</span>
              </div>
              <button
                onClick={() => setStepRecorderOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-3 border-b border-slate-800 space-y-2">
              <div className="grid grid-cols-3 bg-slate-950 rounded-lg p-0.5 border border-slate-800 text-[11px] font-semibold">
                <button
                  type="button"
                  onClick={() => setRecorderView("steps")}
                  className={`py-1.5 rounded-md transition ${
                    recorderView === "steps"
                      ? "bg-indigo-600 text-white"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  Steps ({allCapturedSteps.length})
                </button>
                <button
                  type="button"
                  onClick={() => setRecorderView("edges")}
                  className={`py-1.5 rounded-md transition ${
                    recorderView === "edges"
                      ? "bg-amber-600 text-white"
                      : "text-amber-300/80 hover:text-white"
                  }`}
                >
                  Edge Cases ({edgeSuggestions.length})
                </button>
                <button
                  type="button"
                  onClick={() => setRecorderView("code")}
                  className={`py-1.5 rounded-md transition ${
                    recorderView === "code"
                      ? "bg-indigo-600 text-white"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  Playwright
                </button>
              </div>
              <select
                value={targetTestId}
                onChange={(e) => setTargetTestId(e.target.value)}
                className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                title="Choose whether to append to an existing recorded test or create a new one"
              >
                <option value="">+ Create New Recorded Test</option>
                {existingTests.map((t) => (
                  <option key={t.id} value={t.id}>
                    Append to: {t.name} ({t.steps.length} steps)
                  </option>
                ))}
              </select>
              {!targetTestId && (
                <input
                  type="text"
                  value={lowcodeTestName}
                  onChange={(e) => setLowcodeTestName(e.target.value)}
                  placeholder="New test name (e.g., Login & Search Flow)"
                  className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                />
              )}
              <div className="flex gap-1.5">
                <input
                  type="text"
                  value={assertTextInput}
                  onChange={(e) => setAssertTextInput(e.target.value)}
                  placeholder="Add Assert Text check..."
                  className="flex-1 px-2.5 py-1.5 bg-slate-950 border border-slate-800 rounded-lg text-xs text-white"
                />
                <button
                  type="button"
                  onClick={() => {
                    if (!assertTextInput.trim()) return;
                    setManualAsserts((prev) => [
                      ...prev,
                      {
                        action: "assert_text",
                        description: `Verify "${assertTextInput.trim()}" is visible`,
                        selectors: [],
                        value: assertTextInput.trim(),
                        timeout_ms: 15000,
                      },
                    ]);
                    setAssertTextInput("");
                  }}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-indigo-600 text-[11px] font-semibold text-white"
                >
                  + Assert
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-y-auto p-3 space-y-2">
              {recorderView === "edges" ? (
                edgeSuggestions.length === 0 ? (
                  <p className="text-xs text-slate-500 text-center py-8">
                    Interact with inputs & buttons in the browser — live QA edge-case test
                    suggestions (empty fields, invalid email, XSS, boundary overflow, double-click)
                    will appear here automatically.
                  </p>
                ) : (
                  edgeSuggestions.map((edge) => (
                    <div
                      key={edge.id}
                      className="p-3 rounded-lg bg-slate-950 border border-slate-800 space-y-2 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white">{edge.title}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase shrink-0 ${
                            edge.severity === "high"
                              ? "bg-amber-500/20 text-amber-300"
                              : "bg-sky-500/20 text-sky-300"
                          }`}
                        >
                          {edge.category}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-400">{edge.reason}</p>
                      <button
                        type="button"
                        disabled={busy || savedEdgeIds[edge.id]}
                        onClick={() => handleSaveEdgeCase(edge)}
                        className={`w-full py-1.5 rounded-md text-[11px] font-semibold transition ${
                          savedEdgeIds[edge.id]
                            ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/30"
                            : "bg-indigo-600 hover:bg-indigo-500 text-white"
                        }`}
                      >
                        {savedEdgeIds[edge.id]
                          ? "Saved to Playwright Project ✓"
                          : "+ Generate Edge-Case Playwright Test"}
                      </button>
                    </div>
                  ))
                )
              ) : recorderView === "code" ? (
                <pre className="bg-slate-950 border border-slate-800 rounded-lg p-3 text-[11px] text-indigo-300 overflow-x-auto whitespace-pre-wrap">
{`import { test, expect } from "@playwright/test";

test(${JSON.stringify(lowcodeTestName.trim() || "Recorded Test")}, async ({ page }) => {
  await page.goto(${JSON.stringify(currentSession.start_url)});
${allCapturedSteps
  .map((s) => {
    const sel = s.selectors?.[0] || "body";
    if (s.action === "click") return `  await page.locator(${JSON.stringify(sel)}).first().click();`;
    if (s.action === "fill")
      return `  await page.locator(${JSON.stringify(sel)}).first().fill(${JSON.stringify(s.value || "")});`;
    if (s.action === "select")
      return `  await page.locator(${JSON.stringify(sel)}).first().selectOption(${JSON.stringify(s.value || "")});`;
    if (s.action === "check")
      return `  await page.locator(${JSON.stringify(sel)}).first().${s.value === "false" ? "uncheck" : "check"}();`;
    if (s.action === "press")
      return `  await page.locator(${JSON.stringify(sel)}).first().press(${JSON.stringify(s.value || "Enter")});`;
    if (s.action === "assert_text")
      return `  await expect(page.locator("body")).toContainText(${JSON.stringify(s.value || "")});`;
    return `  // ${s.description}`;
  })
  .join("\n")}
});`}
                </pre>
              ) : allCapturedSteps.length === 0 ? (
                <p className="text-xs text-slate-500 text-center py-8">
                  Click and type inside the remote browser — steps, locators, and Playwright code
                  appear here automatically every 2 seconds.
                </p>
              ) : (
                allCapturedSteps.map((s, idx) => (
                  <div
                    key={idx}
                    className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-indigo-300">
                        {idx + 1}. {s.action.toUpperCase()}
                      </span>
                      <span className="text-[10px] text-slate-500">
                        {s.selectors?.length || 0} locators
                      </span>
                    </div>
                    <div className="text-slate-200">{s.description}</div>
                    {s.selectors?.[0] && (
                      <code className="block text-[10px] text-emerald-400 truncate">
                        locator: {s.selectors[0]}
                      </code>
                    )}
                  </div>
                ))
              )}
            </div>
            <div className="p-3 border-t border-slate-800 space-y-2">
              <button
                onClick={() => handleSaveLowCodeTest(false)}
                disabled={busy || allCapturedSteps.length === 0}
                className="w-full py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold"
              >
                {targetTestId || currentSession.lowcode_test_id
                  ? `Append (+${allCapturedSteps.length} steps) to Existing Test`
                  : `Save Reusable Low-Code Test (${allCapturedSteps.length} steps)`}
              </button>
              {(targetTestId || currentSession.lowcode_test_id) && (
                <button
                  type="button"
                  onClick={() => handleSaveLowCodeTest(true)}
                  disabled={busy || allCapturedSteps.length === 0}
                  className="w-full py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-slate-300 text-[11px] font-medium"
                >
                  Save as Separate New Test Instead
                </button>
              )}
            </div>
          </aside>
        )}

        {/* Accessibility Audit Drawer */}
        {a11yOpen && a11yReport && (
          <aside className="w-96 border-l border-slate-800 bg-slate-900 flex flex-col shrink-0">
            <div className="p-4 border-b border-slate-800 flex items-center justify-between">
              <div>
                <div className="font-semibold text-sm text-white">WCAG Accessibility Audit</div>
                <div className="text-[11px] text-slate-400">
                  Score: <span className="font-bold text-indigo-400">{a11yReport.score}/100</span> •{" "}
                  {a11yReport.total_issues} issues
                </div>
              </div>
              <button
                onClick={() => setA11yOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-3 space-y-2">
              {a11yReport.issues.length === 0 ? (
                <div className="text-center py-8 text-xs text-emerald-400">
                  No WCAG 2.1 AA violations detected!
                </div>
              ) : (
                a11yReport.issues.map((issue, idx) => (
                  <div
                    key={`${issue.id}-${idx}`}
                    className="p-3 rounded-lg bg-slate-950 border border-slate-800 space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-white">{issue.id}</span>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded uppercase font-semibold ${
                          issue.impact === "critical"
                            ? "bg-red-500/20 text-red-400"
                            : issue.impact === "serious"
                              ? "bg-amber-500/20 text-amber-400"
                              : "bg-sky-500/20 text-sky-400"
                        }`}
                      >
                        {issue.impact} • {issue.rule}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-300">{issue.detail}</p>
                    <code className="block text-[10px] text-slate-500 truncate">
                      {issue.selector}
                    </code>
                  </div>
                ))
              )}
            </div>
          </aside>
        )}

        {/* Artifacts Drawer */}
        {drawerOpen && (
          <aside className="w-80 border-l border-slate-800 bg-slate-900 flex flex-col shrink-0">
            <div className="p-4 border-b border-slate-800 flex items-center justify-between">
              <span className="font-semibold text-sm">Session Gallery</span>
              <button
                onClick={() => setDrawerOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-3 space-y-2">
              {artifacts.length === 0 ? (
                <p className="text-xs text-slate-500 text-center py-8">
                  Capture a screenshot or record a video from the toolbar.
                </p>
              ) : (
                artifacts.map((art) => (
                  <div
                    key={art.id}
                    className="p-3 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      {art.artifact_type === "video" ? (
                        <Film className="w-4 h-4 text-indigo-400 shrink-0" />
                      ) : (
                        <ImageIcon className="w-4 h-4 text-emerald-400 shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-slate-200 truncate">
                          {art.file_name}
                        </div>
                        <div className="text-[11px] text-slate-500 capitalize">
                          {art.artifact_type} • {new Date(art.created_at).toLocaleTimeString()}
                        </div>
                      </div>
                    </div>
                    <button
                      onClick={() => handleDownload(art)}
                      className="p-1.5 rounded bg-slate-800 hover:bg-indigo-600 text-slate-300 hover:text-white transition"
                      title="Download"
                    >
                      <Download className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))
              )}
            </div>
          </aside>
        )}

        {toast && (
          <div className="absolute bottom-4 right-4 px-4 py-2 rounded-lg bg-slate-900 border border-indigo-500/50 text-xs text-white shadow-xl">
            {toast}
          </div>
        )}
      </div>
    </div>
  );
}
