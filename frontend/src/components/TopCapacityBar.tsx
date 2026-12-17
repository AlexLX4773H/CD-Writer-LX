import { Disc3, Download, ImagePlus, Moon, RefreshCw, Settings, Sun } from "lucide-react";
import type { BulkFetchStatus, BurnPlan, LibraryIndex, MediaType } from "../types";
import { formatBytes, getDiscDisplayName } from "../utils/format";

interface TopCapacityBarProps {
  library: LibraryIndex | null;
  plan: BurnPlan | null;
  discs: MediaType[];
  scanning: boolean;
  bulkJob: BulkFetchStatus | null;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onRescan: () => void;
  onFetchMissingArt: () => void;
  onOpenSettings: () => void;
  onOpenExport: () => void;
}

const DISC_BAR_CLASS: Record<MediaType, string> = {
  CD: "bg-[var(--cd-bar)]",
  DVD: "bg-[var(--dvd-accent)]",
  BD: "bg-[var(--bd-accent)]",
};

const DISC_CHIP_CLASS: Record<MediaType, string> = {
  CD: "disc-sheen-cd",
  DVD: "disc-sheen-dvd",
  BD: "disc-sheen-bd",
};

export function TopCapacityBar({
  library,
  plan,
  discs,
  scanning,
  bulkJob,
  theme,
  onToggleTheme,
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

  const hasContent = plan?.discs.some((d) => d.segments.length > 0) ?? false;

  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border-hairline)] bg-[var(--bg-panel)] px-4 py-3">
      <div className="mx-auto w-full max-w-[2400px] flex flex-col gap-2.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Optical Console Brand */}
          <div className="flex items-center gap-2.5">
            <div
              className="optical-emblem relative flex h-9 w-9 items-center justify-center rounded-full border border-[var(--border-strong)]"
              aria-hidden="true"
            >
              <span className="flex h-3.5 w-3.5 items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--bg-panel)]">
                <Disc3 className="h-2.5 w-2.5 text-[var(--ink-primary)]" />
              </span>
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-[var(--ink-primary)] leading-none">
                CD Writer LX
              </h1>
              <p className="text-[11px] text-[var(--ink-muted)] mt-0.5">
                Optical Disc Mastering · CDBurnerXP & Epson Photo+
              </p>
            </div>
          </div>

          {/* 4 Live Capacity Cells */}
          <div className="flex flex-wrap items-center gap-2 tabular-nums">
            <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] px-3 py-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                Selected
              </div>
              <div className="text-sm font-semibold text-[var(--ink-primary)]">
                {formatBytes(selectedBytes)}
              </div>
            </div>

            <div className="rounded-md border border-[var(--dvd-border)] bg-[var(--dvd-tint)] px-3 py-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--dvd-ink)]">
                Capacity ({comboLabel || "None"})
              </div>
              <div className="text-sm font-semibold text-[var(--dvd-ink)]">
                {formatBytes(capacityBytes)}
              </div>
            </div>

            <div
              className="rounded-md border px-3 py-1.5"
              style={{
                backgroundColor: overflowBytes > 0 ? "var(--err-bg)" : "var(--ok-bg)",
                borderColor: overflowBytes > 0 ? "var(--err-border)" : "var(--ok-border)",
              }}
            >
              <div
                className="text-[10px] font-semibold uppercase tracking-wider"
                style={{ color: overflowBytes > 0 ? "var(--err-ink)" : "var(--ok-ink)" }}
              >
                {overflowBytes > 0 ? "Overflow" : "Size Remaining"}
              </div>
              <div
                className="text-sm font-semibold"
                style={{ color: overflowBytes > 0 ? "var(--err-ink)" : "var(--ok-ink)" }}
              >
                {overflowBytes > 0
                  ? `+${formatBytes(overflowBytes)} over`
                  : `${formatBytes(remainingBytes)} left`}
              </div>
            </div>

            <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] px-3 py-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                Rest of Library
              </div>
              <div className="text-sm font-semibold text-[var(--ink-secondary)]">
                {formatBytes(restOfLibraryBytes)} unselected
              </div>
            </div>
          </div>

          {/* Toolbar Actions */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={onRescan}
              disabled={scanning}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
              {scanning ? "Scanning..." : "Rescan"}
            </button>

            <button
              type="button"
              onClick={onFetchMissingArt}
              disabled={bulkJob?.status === "running"}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-60"
            >
              <ImagePlus className="h-3.5 w-3.5 text-[var(--dvd-accent)]" />
              {bulkJob?.status === "running"
                ? `Fetching ${bulkJob.completed}/${bulkJob.total}`
                : "Fetch Missing Art"}
            </button>

            <button
              type="button"
              onClick={onOpenSettings}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
            >
              <Settings className="h-3.5 w-3.5" />
              Settings
            </button>

            <button
              type="button"
              onClick={onToggleTheme}
              title={theme === "light" ? "Switch to Dark Polycarbonate theme" : "Switch to Brushed Silver theme"}
              aria-label={theme === "light" ? "Switch to Dark Polycarbonate theme" : "Switch to Brushed Silver theme"}
              className="inline-flex items-center justify-center rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] p-1.5 text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
            >
              {theme === "light" ? <Moon className="h-3.5 w-3.5" /> : <Sun className="h-3.5 w-3.5" />}
            </button>

            <button
              type="button"
              onClick={onOpenExport}
              disabled={!hasContent}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd-accent)] bg-[var(--bd-accent)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[var(--bd-accent-hover)] disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Download className="h-3.5 w-3.5" />
              Export .dxp & .etdx
            </button>
          </div>
        </div>

        {/* Segmented Per-Disc Capacity Strip */}
        {plan && plan.discs.length > 0 && (
          <div
            className="grid gap-2 tabular-nums"
            style={{ gridTemplateColumns: `repeat(${plan.discs.length}, minmax(0, 1fr))` }}
          >
            {plan.discs.map((disc) => (
              <div
                key={disc.disc_index}
                className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] px-2.5 py-1.5"
              >
                <div className="flex items-center justify-between text-[11px] mb-1 gap-2">
                  <span
                    className="inline-flex items-center gap-1.5 font-semibold text-[var(--ink-primary)] min-w-0"
                    title={getDiscDisplayName(disc)}
                  >
                    <span
                      className={`shrink-0 inline-block rounded border px-1.5 py-0 text-[10px] font-bold leading-4 ${DISC_CHIP_CLASS[disc.media_type]}`}
                    >
                      {disc.media_type}
                    </span>
                    <span className="truncate">{getDiscDisplayName(disc)}</span>
                  </span>
                  <span className="shrink-0 text-[var(--ink-secondary)]">
                    {formatBytes(disc.used_bytes)} / {formatBytes(disc.usable_capacity_bytes)} ({disc.fill_percent}%)
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-sm bg-[var(--bg-subtle)] border border-[var(--border-hairline)]">
                  <div
                    className={`h-full transition-all duration-300 ${
                      disc.fill_percent > 98 ? "bg-amber-600" : DISC_BAR_CLASS[disc.media_type]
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
