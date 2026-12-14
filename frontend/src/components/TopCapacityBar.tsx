import { Disc3, Download, ImagePlus, RefreshCw, Settings } from "lucide-react";
import type { BulkFetchStatus, BurnPlan, LibraryIndex, MediaType } from "../types";
import { formatBytes } from "../utils/format";

interface TopCapacityBarProps {
  library: LibraryIndex | null;
  plan: BurnPlan | null;
  discs: MediaType[];
  scanning: boolean;
  bulkJob: BulkFetchStatus | null;
  onRescan: () => void;
  onFetchMissingArt: () => void;
  onOpenSettings: () => void;
  onOpenExport: () => void;
}

const DISC_COLORS: Record<MediaType, string> = {
  CD: "bg-sky-500",
  DVD: "bg-indigo-500",
  BD: "bg-violet-500",
};

export function TopCapacityBar({
  library,
  plan,
  discs,
  scanning,
  bulkJob,
  onRescan,
  onFetchMissingArt,
  onOpenSettings,
  onOpenExport,
}: TopCapacityBarProps) {
  const selectedBytes = plan?.total_selected_bytes ?? 0;
  const capacityBytes = plan?.total_capacity_bytes ?? 0;
  const remainingBytes = plan?.total_remaining_bytes ?? 0;
  const overflowBytes = plan?.overflow_bytes ?? 0;
  const restOfLibraryBytes =
    plan?.rest_of_library_bytes ?? Math.max(0, (library?.total_size_bytes ?? 0) - selectedBytes);

  const comboLabel = (() => {
    const counts: Partial<Record<MediaType, number>> = {};
    for (const d of discs) counts[d] = (counts[d] ?? 0) + 1;
    return (["BD", "DVD", "CD"] as MediaType[])
      .filter((k) => (counts[k] ?? 0) > 0)
      .map((k) => `${counts[k]} ${k}`)
      .join(" + ");
  })();

  const hasContent = (plan?.discs.some((d) => d.segments.length > 0) ?? false);

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800 bg-slate-950/95 backdrop-blur px-4 py-3">
      <div className="mx-auto max-w-[1680px] flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Brand */}
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600/20 border border-indigo-500/40 text-indigo-400">
              <Disc3 className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-slate-100 leading-none">
                CD Writer LX
              </h1>
              <p className="text-xs text-slate-400 mt-0.5">
                Single-Layer Optical Disc Archiver · CDBurnerXP & Epson Photo+
              </p>
            </div>
          </div>

          {/* 4 Live Readout Pills */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-1.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-400">Selected</div>
              <div className="text-sm font-semibold text-slate-100">{formatBytes(selectedBytes)}</div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-1.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-400">
                Total Capacity ({comboLabel || "None"})
              </div>
              <div className="text-sm font-semibold text-indigo-300">{formatBytes(capacityBytes)}</div>
            </div>

            <div
              className={`rounded-lg border px-3 py-1.5 ${
                overflowBytes > 0
                  ? "border-rose-500/50 bg-rose-950/40"
                  : "border-emerald-500/30 bg-emerald-950/20"
              }`}
            >
              <div className="text-[10px] uppercase tracking-wider text-slate-400">
                {overflowBytes > 0 ? "Overflow" : "Size Remaining"}
              </div>
              <div
                className={`text-sm font-semibold ${
                  overflowBytes > 0 ? "text-rose-400" : "text-emerald-400"
                }`}
              >
                {overflowBytes > 0
                  ? `+${formatBytes(overflowBytes)} over`
                  : `${formatBytes(remainingBytes)} left`}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-1.5">
              <div className="text-[10px] uppercase tracking-wider text-slate-400">
                Rest of Library
              </div>
              <div className="text-sm font-semibold text-amber-300">
                {formatBytes(restOfLibraryBytes)} unselected
              </div>
            </div>
          </div>

          {/* Quick Actions */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onRescan}
              disabled={scanning}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
              {scanning ? "Scanning..." : "Rescan"}
            </button>

            <button
              type="button"
              onClick={onFetchMissingArt}
              disabled={bulkJob?.status === "running"}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-60"
            >
              <ImagePlus className="h-3.5 w-3.5 text-sky-400" />
              {bulkJob?.status === "running"
                ? `Fetching ${bulkJob.completed}/${bulkJob.total}`
                : "Fetch Missing Art"}
            </button>

            <button
              type="button"
              onClick={onOpenSettings}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
            >
              <Settings className="h-3.5 w-3.5" />
              Settings
            </button>

            <button
              type="button"
              onClick={onOpenExport}
              disabled={!hasContent}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Download className="h-3.5 w-3.5" />
              Export .dxp & .etdx
            </button>
          </div>
        </div>

        {/* Segmented Per-Disc Capacity Strip */}
        {plan && plan.discs.length > 0 && (
          <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(${plan.discs.length}, minmax(0, 1fr))` }}>
            {plan.discs.map((disc) => (
              <div
                key={disc.disc_index}
                className="rounded-md border border-slate-800 bg-slate-900/70 px-2.5 py-1.5"
              >
                <div className="flex items-center justify-between text-[11px] mb-1">
                  <span className="font-medium text-slate-200">
                    Disc {disc.disc_index} [{disc.media_type}]
                  </span>
                  <span className="text-slate-400">
                    {formatBytes(disc.used_bytes)} / {formatBytes(disc.usable_capacity_bytes)} ({disc.fill_percent}%)
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className={`h-full transition-all duration-300 ${
                      disc.fill_percent > 98 ? "bg-amber-400" : DISC_COLORS[disc.media_type]
                    }`}
                    style={{ width: `${Math.min(100, disc.fill_percent)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </header>
  );
}
