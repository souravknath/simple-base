import { FormEvent, useState } from "react";
import { FileCode2, FolderGit2, FolderPlus, Trash2, X } from "lucide-react";
import { api, PlaywrightProject } from "../api/client";

interface ProjectWorkspaceBarProps {
  projects: PlaywrightProject[];
  selectedProjectId: string;
  onSelectProject: (project: PlaywrightProject | null) => void;
  onProjectsChanged: () => void;
}

export function ProjectWorkspaceBar({
  projects,
  selectedProjectId,
  onSelectProject,
  onProjectsChanged,
}: ProjectWorkspaceBarProps) {
  const [creating, setCreating] = useState(projects.length === 0);
  const [name, setName] = useState("");
  const [folderName, setFolderName] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [framework, setFramework] = useState<"playwright" | "vitest">("playwright");
  const [showFiles, setShowFiles] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeProject = projects.find((p) => p.id === selectedProjectId) || null;

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setError(null);
    setBusy(true);
    try {
      const created = await api.createProject({
        name: name.trim(),
        folder_name: folderName.trim() || undefined,
        base_url: baseUrl.trim(),
        framework,
      });
      setName("");
      setFolderName("");
      setCreating(false);
      onProjectsChanged();
      onSelectProject(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create Playwright project");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: string) => {
    setBusy(true);
    try {
      await api.deleteProject(id);
      if (selectedProjectId === id) onSelectProject(null);
      onProjectsChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete project");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="bg-slate-900 border border-indigo-500/30 rounded-2xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center">
            <FolderGit2 className="w-4 h-4 text-indigo-400" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-white">
              Playwright Project Workspace
            </h2>
            <p className="text-xs text-slate-400">
              Choose or create a project path — recorded scenarios automatically write{" "}
              <code>tests/*.spec.ts</code>, <code>pages/*.locators.ts</code>, and{" "}
              <code>test-data/*.data.json</code> to disk.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {projects.length > 0 && (
            <select
              value={selectedProjectId}
              onChange={(e) => {
                const found = projects.find((p) => p.id === e.target.value) || null;
                onSelectProject(found);
              }}
              className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.files.length} files)
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={() => setCreating((v) => !v)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition"
          >
            <FolderPlus className="w-3.5 h-3.5" />
            New Project
          </button>
        </div>
      </div>

      {error && (
        <div className="p-2.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-xs">
          {error}
        </div>
      )}

      {activeProject && !creating && (
        <div className="bg-slate-950 border border-slate-800 rounded-xl p-3.5 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-slate-400">Local Path:</span>
              <code className="text-emerald-400 font-mono truncate">{activeProject.host_path}</code>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setShowFiles((v) => !v)}
                className="flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] font-medium"
              >
                <FileCode2 className="w-3.5 h-3.5 text-indigo-400" />
                {showFiles ? "Hide Files" : `View Files (${activeProject.files.length})`}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleDelete(activeProject.id)}
                className="p-1.5 rounded bg-slate-800 hover:bg-red-600/30 text-slate-400 hover:text-red-300"
                title="Delete Playwright project folder"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {showFiles && (
            <div className="pt-2 border-t border-slate-800 flex flex-wrap gap-1.5">
              {activeProject.files.map((f) => (
                <span
                  key={f}
                  className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[11px] font-mono text-indigo-300"
                >
                  {f}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {creating && (
        <form
          onSubmit={handleCreate}
          className="bg-slate-950 border border-slate-800 rounded-xl p-4 space-y-3"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-white">
              Create New Playwright Project
            </span>
            {projects.length > 0 && (
              <button
                type="button"
                onClick={() => setCreating(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Project Name (e.g. ETHIC Regression)"
              className="px-3 py-2 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white"
            />
            <input
              type="text"
              value={folderName}
              onChange={(e) => setFolderName(e.target.value)}
              placeholder="Folder name (e.g. ethic-e2e)"
              className="px-3 py-2 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white font-mono"
            />
            <input
              type="text"
              required
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="Base App URL (e.g. https://your-app.com)"
              className="px-3 py-2 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white"
            />
            <select
              value={framework}
              onChange={(e) => setFramework(e.target.value as "playwright" | "vitest")}
              className="px-3 py-2 bg-slate-900 border border-slate-800 rounded-lg text-xs text-white font-medium"
            >
              <option value="playwright">Framework: Playwright (.spec.ts)</option>
              <option value="vitest">Framework: Vitest (.test.ts)</option>
            </select>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] text-slate-500 font-mono">
              Will scaffold: c:\Project\browserstack\playwright-projects\
              {(folderName || name || "my-project")
                .toLowerCase()
                .replace(/[^a-z0-9_-]+/g, "-")}
            </span>
            <button
              type="submit"
              disabled={busy}
              className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold"
            >
              {busy ? "Creating..." : "Create Playwright Project"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
