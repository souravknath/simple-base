import { useEffect, useState } from "react";
import { Download, Film, Image as ImageIcon, Play, X } from "lucide-react";
import { api, Artifact, BrowserSession } from "../api/client";

interface SessionDetailsModalProps {
  session: BrowserSession;
  onClose: () => void;
  onRelaunch: (session: BrowserSession) => void;
}

export function SessionDetailsModal({
  session,
  onClose,
  onRelaunch,
}: SessionDetailsModalProps) {
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [previews, setPreviews] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const urls: string[] = [];

    api
      .listArtifacts(session.id)
      .then(async (list) => {
        if (!active) return;
        setArtifacts(list);
        const map: Record<string, string> = {};
        for (const art of list) {
          try {
            const url = await api.downloadArtifactBlob(session.id, art.id);
            urls.push(url);
            map[art.id] = url;
          } catch {
            // ignore preview error
          }
        }
        if (active) setPreviews(map);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      urls.forEach((u) => URL.revokeObjectURL(u));
    };
  }, [session.id]);

  const handleDownload = (art: Artifact) => {
    const url = previews[art.id];
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = art.file_name;
    a.click();
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-3xl max-h-[85vh] flex flex-col shadow-2xl">
        <div className="p-5 border-b border-slate-800 flex items-center justify-between gap-4">
          <div className="min-w-0">
            <h3 className="text-base font-semibold text-white">
              {session.browser_display_name || "Browser"}{" "}
              {session.device_name ? `• ${session.device_name}` : ""} ({session.width}×
              {session.height})
            </h3>
            <p className="text-xs text-slate-400 truncate mt-0.5">{session.start_url}</p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={() => onRelaunch(session)}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition"
            >
              <Play className="w-3.5 h-3.5" />
              Re-launch
            </button>
            <button
              onClick={onClose}
              className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="p-5 overflow-y-auto space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
              <div className="text-slate-500">Status</div>
              <div className="font-medium text-slate-200 capitalize mt-0.5">{session.status}</div>
            </div>
            <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
              <div className="text-slate-500">Started</div>
              <div className="font-medium text-slate-200 mt-0.5">
                {new Date(session.started_at).toLocaleTimeString()}
              </div>
            </div>
            <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
              <div className="text-slate-500">Viewport</div>
              <div className="font-medium text-slate-200 mt-0.5">
                {session.width}×{session.height}
              </div>
            </div>
            <div className="bg-slate-950 border border-slate-800 rounded-lg p-3">
              <div className="text-slate-500">Artifacts</div>
              <div className="font-medium text-slate-200 mt-0.5">{artifacts.length}</div>
            </div>
          </div>

          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
              Captured Screenshots & Recordings
            </h4>
            {loading ? (
              <p className="text-sm text-slate-500 py-6 text-center">Loading artifacts...</p>
            ) : artifacts.length === 0 ? (
              <p className="text-sm text-slate-500 py-8 text-center bg-slate-950/60 border border-slate-800 rounded-xl">
                No screenshots or video recordings were captured during this session.
              </p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {artifacts.map((art) => (
                  <div
                    key={art.id}
                    className="bg-slate-950 border border-slate-800 rounded-xl overflow-hidden flex flex-col"
                  >
                    {art.artifact_type === "video" ? (
                      previews[art.id] ? (
                        <video
                          src={previews[art.id]}
                          controls
                          className="w-full h-44 bg-black object-contain"
                        />
                      ) : (
                        <div className="h-44 flex items-center justify-center text-slate-500">
                          <Film className="w-8 h-8" />
                        </div>
                      )
                    ) : previews[art.id] ? (
                      <img
                        src={previews[art.id]}
                        alt={art.file_name}
                        className="w-full h-44 object-contain bg-black"
                      />
                    ) : (
                      <div className="h-44 flex items-center justify-center text-slate-500">
                        <ImageIcon className="w-8 h-8" />
                      </div>
                    )}
                    <div className="p-3 flex items-center justify-between gap-2 border-t border-slate-800">
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-slate-200 truncate">
                          {art.file_name}
                        </div>
                        <div className="text-[11px] text-slate-500 capitalize">
                          {art.artifact_type} • {new Date(art.created_at).toLocaleTimeString()}
                        </div>
                      </div>
                      <button
                        onClick={() => handleDownload(art)}
                        className="p-1.5 rounded-lg bg-slate-800 hover:bg-indigo-600 text-slate-300 hover:text-white transition"
                        title="Download"
                      >
                        <Download className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
