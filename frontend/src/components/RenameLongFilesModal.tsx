import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, ArrowRight, CheckCircle2, FileEdit, Loader2, X } from "lucide-react";
import type { LongPathRenameCandidate } from "../types";

interface RenameLongFilesModalProps {
  open: boolean;
  candidates: LongPathRenameCandidate[];
  exportModePending?: "dxp" | "bundle" | null;
  onConfirmRename: (
    items: Array<{ episode_id: string; new_filename: string }>
  ) => Promise<{ ok: boolean; errors: string[] }>;
  onSkipAndExport?: () => void;
  onClose: () => void;
}

const VALID_VIDEO_EXT_RE = /\.(mkv|mp4|avi|m4v|webm|ts|mov)$/i;
const ILLEGAL_WIN_CHARS_RE = /[\\/:*?"<>|]/;

function getParentDir(winPath: string): string {
  const idx = winPath.lastIndexOf("\\");
  return idx >= 0 ? winPath.slice(0, idx) : "";
}

export function RenameLongFilesModal({
  open,
  candidates,
  exportModePending = null,
  onConfirmRename,
  onSkipAndExport,
  onClose,
}: RenameLongFilesModalProps) {
  const [checkedById, setCheckedById] = useState<Record<string, boolean>>({});
  const [nameById, setNameById] = useState<Record<string, string>>({});
  const [running, setRunning] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  useEffect(() => {
    if (!open) return;
    const initChecked: Record<string, boolean> = {};
    const initNames: Record<string, string> = {};
    for (const c of candidates) {
      initChecked[c.episode_id] = c.can_auto_shorten;
      initNames[c.episode_id] = c.proposed_filename;
    }
    setCheckedById(initChecked);
    setNameById(initNames);
    setErrors([]);
    setRunning(false);
  }, [open, candidates]);

  const evaluated = useMemo(() => {
    const dirNameCounts: Record<string, Record<string, number>> = {};
    const drafts = candidates.map((c) => {
      const parentDir = getParentDir(c.current_windows_path);
      const draftName = (nameById[c.episode_id] ?? c.proposed_filename).trim();
      const isChecked = !!checkedById[c.episode_id] && c.can_auto_shorten;
      if (isChecked && draftName) {
        const key = parentDir.toLowerCase();
        dirNameCounts[key] = dirNameCounts[key] ?? {};
        const lowerName = draftName.toLowerCase();
        dirNameCounts[key][lowerName] = (dirNameCounts[key][lowerName] ?? 0) + 1;
      }
      return { c, parentDir, draftName, isChecked };
    });

    return drafts.map(({ c, parentDir, draftName, isChecked }) => {
      const nextPathLen = parentDir ? parentDir.length + 1 + draftName.length : draftName.length;
      const dupCount =
        isChecked && draftName
          ? (dirNameCounts[parentDir.toLowerCase()]?.[draftName.toLowerCase()] ?? 0)
          : 0;
      let invalidReason: string | null = null;
      if (!c.can_auto_shorten) {
        invalidReason = c.reason || "Parent folder path is too long.";
      } else if (!draftName) {
        invalidReason = "Filename cannot be empty.";
      } else if (ILLEGAL_WIN_CHARS_RE.test(draftName)) {
        invalidReason = 'Cannot contain \\ / : * ? " < > |';
      } else if (!VALID_VIDEO_EXT_RE.test(draftName)) {
        invalidReason = "Keep a video extension (.mkv, .mp4, etc.).";
      } else if (nextPathLen > c.max_allowed_length) {
        invalidReason = `Still ${nextPathLen} / ${c.max_allowed_length} chars.`;
      } else if (dupCount > 1) {
        invalidReason = "Duplicate filename in same folder.";
      }
      return {
        candidate: c,
        draftName,
        isChecked,
        nextPathLen,
        invalidReason,
      };
    });
  }, [candidates, checkedById, nameById]);

  if (!open) return null;

  const selectedItems = evaluated.filter((item) => item.isChecked);
  const hasInvalidSelected = selectedItems.some((item) => item.invalidReason !== null);

  const handleConfirm = async () => {
    if (selectedItems.length === 0 || hasInvalidSelected) return;
    setRunning(true);
    setErrors([]);
    try {
      const res = await onConfirmRename(
        selectedItems.map((item) => ({
          episode_id: item.candidate.episode_id,
          new_filename: item.draftName,
        }))
      );
      if (!res.ok) {
        setErrors(res.errors.length > 0 ? res.errors : ["Could not rename selected files."]);
      }
    } catch (err) {
      setErrors([err instanceof Error ? err.message : "Rename failed."]);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4 backdrop-blur-[2px]">
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-lg border border-[var(--border-strong)] bg-[var(--bg-panel)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--border-hairline)] bg-[var(--bg-card)] px-5 py-3.5">
          <div className="flex items-center gap-2">
            <FileEdit className="h-4 w-4 text-[var(--dvd-accent)]" />
            <h2 className="text-sm font-bold text-[var(--ink-primary)]">
              Confirm Shortening Long Episode Filenames
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={running}
            className="text-[var(--ink-muted)] hover:text-[var(--ink-primary)] disabled:opacity-40"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          <div
            className="flex items-start gap-2.5 rounded-md border px-3.5 py-2.5 text-xs"
            style={{
              backgroundColor: "var(--warn-bg)",
              borderColor: "var(--warn-border)",
              color: "var(--warn-ink)",
            }}
          >
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div className="font-semibold">
                {candidates.length}{" "}
                {candidates.length === 1 ? "episode path exceeds" : "episode paths exceed"}{" "}
                CDBurnerXP&apos;s 259-character Windows path limit.
              </div>
              <div className="text-[11px] opacity-90">
                Review or edit the proposed shorter filenames below (season and episode tags are preserved).
                Only checked files will be renamed in-place inside their existing folders.
              </div>
            </div>
          </div>

          <div className="divide-y divide-[var(--border-hairline)] rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)]">
            {evaluated.map(({ candidate: c, draftName, isChecked, nextPathLen, invalidReason }) => (
              <div key={c.episode_id} className="p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="flex items-center gap-2 text-xs font-semibold text-[var(--ink-primary)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={isChecked}
                      disabled={!c.can_auto_shorten || running}
                      onChange={(e) =>
                        setCheckedById((prev) => ({
                          ...prev,
                          [c.episode_id]: e.target.checked,
                        }))
                      }
                    />
                    <span>{c.franchise_title}</span>
                    <span className="rounded border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--ink-secondary)]">
                      Disc {c.disc_index}
                    </span>
                  </label>

                  <div className="flex items-center gap-2 text-[11px] tabular-nums">
                    <span
                      className="rounded border px-1.5 py-0.5 font-semibold"
                      style={{
                        backgroundColor: "var(--err-bg)",
                        borderColor: "var(--err-border)",
                        color: "var(--err-ink)",
                      }}
                    >
                      Current: {c.current_path_length} / {c.max_allowed_length}
                    </span>
                    <ArrowRight className="h-3 w-3 text-[var(--ink-muted)]" />
                    <span
                      className="inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-semibold"
                      style={
                        invalidReason === null
                          ? {
                              backgroundColor: "var(--ok-bg)",
                              borderColor: "var(--ok-border)",
                              color: "var(--ok-ink)",
                            }
                          : {
                              backgroundColor: "var(--err-bg)",
                              borderColor: "var(--err-border)",
                              color: "var(--err-ink)",
                            }
                      }
                    >
                      {invalidReason === null && <CheckCircle2 className="h-3 w-3" />}
                      New: {nextPathLen} / {c.max_allowed_length}
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-1.5 text-[11px] pl-6">
                  <div className="text-[var(--ink-muted)] break-all">
                    <span className="font-semibold text-[var(--ink-secondary)] mr-1">From:</span>
                    <span className="font-mono">{c.current_filename}</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-[var(--ink-secondary)] shrink-0">To:</span>
                    <input
                      type="text"
                      value={draftName}
                      disabled={!c.can_auto_shorten || running}
                      onChange={(e) =>
                        setNameById((prev) => ({
                          ...prev,
                          [c.episode_id]: e.target.value,
                        }))
                      }
                      aria-label={`New filename for ${c.current_filename}`}
                      className="flex-1 min-w-[240px] rounded border border-[var(--border-strong)] bg-[var(--bg-panel)] px-2.5 py-1 font-mono text-xs text-[var(--ink-primary)] focus:border-[var(--bd-accent)] focus:outline-none disabled:opacity-50"
                    />
                  </div>
                  {invalidReason && (
                    <div className="text-[11px] font-medium" style={{ color: "var(--err-ink)" }}>
                      {invalidReason}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>

          {errors.length > 0 && (
            <div
              className="rounded-md border px-3 py-2 text-xs space-y-1"
              style={{
                backgroundColor: "var(--err-bg)",
                borderColor: "var(--err-border)",
                color: "var(--err-ink)",
              }}
            >
              {errors.map((err, idx) => (
                <div key={idx}>{err}</div>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-hairline)] bg-[var(--bg-card)] px-5 py-3">
          <span className="text-[11px] text-[var(--ink-muted)]">
            {selectedItems.length} of {candidates.length} selected for rename
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={running}
              className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-panel)] px-3 py-1.5 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50"
            >
              Cancel
            </button>
            {exportModePending && onSkipAndExport && (
              <button
                type="button"
                onClick={onSkipAndExport}
                disabled={running}
                className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-xs font-semibold text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)] disabled:opacity-50"
              >
                Skip Rename &amp; Export Anyway
              </button>
            )}
            <button
              type="button"
              onClick={() => void handleConfirm()}
              disabled={running || selectedItems.length === 0 || hasInvalidSelected}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd-accent)] bg-[var(--bd-accent)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[var(--bd-accent-hover)] disabled:opacity-50"
            >
              {running ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" /> Renaming...
                </>
              ) : exportModePending ? (
                `Confirm Rename (${selectedItems.length}) & Export`
              ) : (
                `Confirm Rename (${selectedItems.length})`
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
