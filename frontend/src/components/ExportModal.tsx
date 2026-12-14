import { useState } from "react";
import { Archive, CheckCircle2, Download, FileCode2, FolderOutput, Loader2, X } from "lucide-react";
import { api } from "../api/client";
import type { BurnPlan, CoverConfig, ExportResponse } from "../types";
import { formatBytes } from "../utils/format";

interface ExportModalProps {
  open: boolean;
  plan: BurnPlan | null;
  coversByDisc: Record<number, CoverConfig>;
  onClose: () => void;
}

export function ExportModal({ open, plan, coversByDisc, onClose }: ExportModalProps) {
  const [jobName, setJobName] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ExportResponse | null>(null);

  if (!open || !plan) return null;

  const coversList = Object.values(coversByDisc);

  const runExport = async (mode: "dxp" | "etdx" | "bundle") => {
    setRunning(true);
    setError(null);
    try {
      const res =
        mode === "dxp"
          ? await api.exportDxp(plan, jobName)
          : mode === "etdx"
          ? await api.exportEtdx(plan, coversList, jobName)
          : await api.exportBundle(plan, coversList, jobName);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-2xl overflow-hidden rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <FolderOutput className="h-4 w-4 text-indigo-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Export CDBurnerXP (.dxp) & Epson Photo+ (.etdx)
            </h2>
          </div>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-200">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">
              Job Folder Name (optional)
            </label>
            <input
              type="text"
              value={jobName}
              onChange={(e) => setJobName(e.target.value)}
              placeholder="e.g. anime_batch_01"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
            />
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={running}
              onClick={() => runExport("bundle")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Archive className="h-3.5 w-3.5" />}
              Export All (.dxp + .etdx + .zip)
            </button>

            <button
              type="button"
              disabled={running}
              onClick={() => runExport("dxp")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700"
            >
              <FileCode2 className="h-3.5 w-3.5" /> Save .dxp Only
            </button>

            <button
              type="button"
              disabled={running}
              onClick={() => runExport("etdx")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700"
            >
              Save .etdx Only
            </button>
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          {result && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
                  <CheckCircle2 className="h-4 w-4" />
                  Saved to {result.export_dir}
                </div>
                {result.bundle_download_url && (
                  <a
                    href={result.bundle_download_url}
                    download
                    className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-500"
                  >
                    <Download className="h-3.5 w-3.5" /> Download All (.zip)
                  </a>
                )}
              </div>

              <div className="divide-y divide-slate-800/70 rounded-lg border border-slate-800 bg-slate-950/70">
                {result.files.map((f) => (
                  <div
                    key={f.filename}
                    className="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-indigo-300 font-mono">
                        {f.kind}
                      </span>
                      <span className="truncate text-slate-200">{f.filename}</span>
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                      <span className="text-[11px] text-slate-500">{formatBytes(f.size_bytes)}</span>
                      <a
                        href={f.download_url}
                        download={f.filename}
                        className="text-indigo-400 hover:text-indigo-300 font-medium"
                      >
                        Download
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
