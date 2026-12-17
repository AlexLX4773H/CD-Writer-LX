import { useEffect, useState } from "react";
import { AlertTriangle, Archive, CheckCircle2, Download, FileCode2, FolderOutput, Loader2, X } from "lucide-react";
import { api } from "../api/client";
import type { BurnPlan, CoverConfig, ExportResponse } from "../types";
import { formatBytes } from "../utils/format";

interface ExportModalProps {
  open: boolean;
  plan: BurnPlan | null;
  coversByDisc: Record<number, CoverConfig>;
  defaultSaveToCd?: boolean;
  onOpenRenameLongFiles?: () => void;
  onRequestRenameForExport?: (
    mode: "dxp" | "bundle",
    proceedExport: (updatedPlan?: BurnPlan) => Promise<void>
  ) => void;
  onClose: () => void;
}

export function ExportModal({
  open,
  plan,
  coversByDisc,
  defaultSaveToCd = false,
  onOpenRenameLongFiles,
  onRequestRenameForExport,
  onClose,
}: ExportModalProps) {
  const [jobName, setJobName] = useState("");
  const [saveToCd, setSaveToCd] = useState(defaultSaveToCd);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ExportResponse | null>(null);

  useEffect(() => {
    if (open) {
      setSaveToCd(defaultSaveToCd);
    }
  }, [open, defaultSaveToCd]);

  if (!open || !plan) return null;

  const coversList = Object.values(coversByDisc);

  const runExportWithPlan = async (mode: "dxp" | "etdx" | "bundle", activePlan: BurnPlan) => {
    setRunning(true);
    setError(null);
    try {
      const res =
        mode === "dxp"
          ? await api.exportDxp(activePlan, jobName, saveToCd, coversList)
          : mode === "etdx"
          ? await api.exportEtdx(activePlan, coversList, jobName, saveToCd)
          : await api.exportBundle(activePlan, coversList, jobName, saveToCd);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setRunning(false);
    }
  };

  const runExport = async (mode: "dxp" | "etdx" | "bundle") => {
    if (
      (mode === "dxp" || mode === "bundle") &&
      plan.long_path_issues &&
      plan.long_path_issues.length > 0 &&
      onRequestRenameForExport
    ) {
      onRequestRenameForExport(mode, (updatedPlan) =>
        runExportWithPlan(mode, updatedPlan ?? plan)
      );
      return;
    }
    await runExportWithPlan(mode, plan);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-[2px]">
      <div className="w-full max-w-2xl overflow-hidden rounded-lg border border-[var(--border-strong)] bg-[var(--bg-panel)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--border-hairline)] bg-[var(--bg-card)] px-5 py-3.5">
          <div className="flex items-center gap-2">
            <FolderOutput className="h-4 w-4 text-[var(--bd-accent)]" />
            <h2 className="text-sm font-bold text-[var(--ink-primary)]">
              Export CDBurnerXP (.dxp) & Epson Photo+ (.etdx)
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-[var(--ink-muted)] hover:text-[var(--ink-primary)]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[var(--ink-secondary)] mb-1">
              Job Folder Name (optional)
            </label>
            <input
              type="text"
              value={jobName}
              onChange={(e) => setJobName(e.target.value)}
              placeholder="e.g. anime_batch_01"
              className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-xs text-[var(--ink-primary)]"
            />
          </div>

          <label className="flex items-start gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-2 text-xs text-[var(--ink-primary)] cursor-pointer">
            <input
              type="checkbox"
              checked={saveToCd}
              onChange={(e) => setSaveToCd(e.target.checked)}
              className="mt-0.5"
            />
            <span>
              <span className="font-semibold">Also copy exported files + artwork into anime `cd/` folder</span>
              <span className="block text-[11px] text-[var(--ink-muted)] mt-0.5">
                Writes `.dxp` / `.etdx` plus active poster (`.jpg`) &amp; logo (`.png`) additively into the first anime&apos;s first/lowest season `cd/` subfolder (requires `:rw` mount in Docker).
              </span>
            </span>
          </label>

          {plan.long_path_issues && plan.long_path_issues.length > 0 && (
            <div
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 text-xs"
              style={{
                backgroundColor: "var(--warn-bg)",
                borderColor: "var(--warn-border)",
                color: "var(--warn-ink)",
              }}
            >
              <div className="flex items-start gap-2 min-w-0">
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                <span>
                  {plan.long_path_issues.length}{" "}
                  {plan.long_path_issues.length === 1 ? "episode path exceeds" : "episode paths exceed"}{" "}
                  CDBurnerXP&apos;s 259-char limit. You will be prompted to confirm shortening before `.dxp` export.
                </span>
              </div>
              {onOpenRenameLongFiles && (
                <button
                  type="button"
                  onClick={onOpenRenameLongFiles}
                  className="rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-[11px] font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] shrink-0"
                >
                  Review &amp; Rename...
                </button>
              )}
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={running}
              onClick={() => runExport("bundle")}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd-accent)] bg-[var(--bd-accent)] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[var(--bd-accent-hover)] disabled:opacity-50"
            >
              {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Archive className="h-3.5 w-3.5" />}
              Export All (.dxp + .etdx + .zip)
            </button>

            <button
              type="button"
              disabled={running}
              onClick={() => runExport("dxp")}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-2 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
            >
              <FileCode2 className="h-3.5 w-3.5" /> Save .dxp Only
            </button>

            <button
              type="button"
              disabled={running}
              onClick={() => runExport("etdx")}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--dvd-border)] bg-[var(--dvd-tint)] px-3 py-2 text-xs font-semibold text-[var(--dvd-ink)] hover:brightness-95"
            >
              Save .etdx Only
            </button>
          </div>

          {error && (
            <div
              className="rounded-md border px-3 py-2 text-xs"
              style={{
                backgroundColor: "var(--err-bg)",
                borderColor: "var(--err-border)",
                color: "var(--err-ink)",
              }}
            >
              {error}
            </div>
          )}

          {result && (
            <div
              className="rounded-md border p-3.5 space-y-2.5"
              style={{ backgroundColor: "var(--ok-bg)", borderColor: "var(--ok-border)" }}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-bold" style={{ color: "var(--ok-ink)" }}>
                  <CheckCircle2 className="h-4 w-4" />
                  Saved to {result.export_dir}
                </div>
                {result.bundle_download_url && (
                  <a
                    href={result.bundle_download_url}
                    download
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--bd-accent)] bg-[var(--bd-accent)] px-3 py-1 text-xs font-semibold text-white hover:bg-[var(--bd-accent-hover)]"
                  >
                    <Download className="h-3.5 w-3.5" /> Download All (.zip)
                  </a>
                )}
              </div>

              <div className="divide-y divide-[var(--border-hairline)] rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] tabular-nums">
                {result.files.map((f) => (
                  <div
                    key={f.filename}
                    className="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="rounded border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10px] uppercase text-[var(--bd-ink)] font-mono font-semibold">
                        {f.kind}
                      </span>
                      <span className="truncate text-[var(--ink-primary)]">{f.filename}</span>
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                      <span className="text-[11px] text-[var(--ink-muted)]">{formatBytes(f.size_bytes)}</span>
                      <a
                        href={f.download_url}
                        download={f.filename}
                        className="text-[var(--bd-accent)] hover:underline font-semibold"
                      >
                        Download
                      </a>
                    </div>
                  </div>
                ))}
              </div>

              {result.cd_written_paths && result.cd_written_paths.length > 0 && (
                <div className="rounded border border-[var(--ok-border)] bg-[var(--bg-card)] px-2.5 py-2 text-[11px] space-y-1">
                  <div className="font-semibold" style={{ color: "var(--ok-ink)" }}>
                    Also saved to anime `cd/` folder:
                  </div>
                  {result.cd_written_paths.map((p) => (
                    <div key={p} className="font-mono text-[10px] text-[var(--ink-secondary)] break-all">
                      {p}
                    </div>
                  ))}
                </div>
              )}

              {result.warnings && result.warnings.length > 0 && (
                <div
                  className="rounded border px-2.5 py-2 text-[11px] space-y-1"
                  style={{
                    backgroundColor: "var(--warn-bg)",
                    borderColor: "var(--warn-border)",
                    color: "var(--warn-ink)",
                  }}
                >
                  {result.warnings.map((w, idx) => (
                    <div key={idx} className="flex items-start gap-1.5">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
