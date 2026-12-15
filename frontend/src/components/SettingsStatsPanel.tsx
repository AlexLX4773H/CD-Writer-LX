import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  FolderOpen,
  HardDrive,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  Trash2,
} from "lucide-react";

import { api } from "../api/client";
import type { SettingsStatsResponse } from "../types";
import { formatBytes } from "../utils/format";

interface SettingsStatsPanelProps {
  onCacheCleared?: () => void;
}

export function SettingsStatsPanel({ onCacheCleared }: SettingsStatsPanelProps) {
  const [stats, setStats] = useState<SettingsStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);
  const [includeCustomArt, setIncludeCustomArt] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearNotice, setClearNotice] = useState<string | null>(null);

  const loadStats = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getSettingsStats();
      setStats(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load storage statistics");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadStats();
  }, [loadStats]);

  const handleConfirmClearCache = async () => {
    setClearing(true);
    setError(null);
    setClearNotice(null);
    try {
      const res = await api.clearArtworkCache(includeCustomArt);
      setStats(res.stats);
      setConfirmClear(false);
      setIncludeCustomArt(false);
      setClearNotice(
        `Cleared ${res.removed_files} cached file${res.removed_files === 1 ? "" : "s"} (${formatBytes(res.freed_bytes)} freed).`
      );
      onCacheCleared?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear artwork cache");
    } finally {
      setClearing(false);
    }
  };

  if (loading && !stats) {
    return (
      <div className="flex flex-1 items-center justify-center p-10 text-xs text-[var(--ink-muted)]">
        <Loader2 className="mr-2 h-4 w-4 animate-spin text-[var(--bd-accent)]" />
        Calculating artwork cache and storage usage...
      </div>
    );
  }

  if (error && !stats) {
    return (
      <div className="p-5 space-y-3 text-xs">
        <div
          className="rounded border px-3 py-2"
          style={{
            backgroundColor: "var(--err-bg)",
            borderColor: "var(--err-border)",
            color: "var(--err-ink)",
          }}
        >
          {error}
        </div>
        <button
          type="button"
          onClick={() => void loadStats()}
          className="inline-flex items-center gap-1.5 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Retry
        </button>
      </div>
    );
  }

  if (!stats) return null;

  const fullPct =
    stats.total_franchises > 0
      ? Math.round((stats.franchises_full_art / stats.total_franchises) * 100)
      : 0;
  const hasCacheToClear = stats.artwork_cache_total_bytes > 0 || stats.custom_art_files_count > 0;

  return (
    <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs tabular-nums">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="font-bold text-[var(--ink-primary)]">Artwork Cache & Storage Overview</div>
          <div className="text-[11px] text-[var(--ink-muted)]">
            Live disk usage inside `/config` and `/exports`, artwork coverage, and mounted library access.
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              setClearNotice(null);
              setConfirmClear((v) => !v);
            }}
            disabled={!hasCacheToClear || clearing}
            className="inline-flex items-center gap-1.5 rounded-md border border-red-500/80 bg-red-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-red-500 disabled:opacity-40"
            title="Remove cached artwork files under /config/artwork (never deletes cd/ files in anime folders)"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clear Cache
          </button>
          <button
            type="button"
            onClick={() => void loadStats()}
            disabled={loading || clearing}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-[11px] font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {confirmClear && (
        <div
          className="rounded-md border p-3 space-y-2.5"
          style={{
            backgroundColor: "var(--err-bg)",
            borderColor: "var(--err-border)",
          }}
        >
          <div className="font-bold" style={{ color: "var(--err-ink)" }}>
            Clear Cached Artwork?
          </div>
          <div className="text-[11px] text-[var(--ink-secondary)]">
            Removes all fetched posters, logos, and `meta.json` under <code>/config/artwork</code> (
            {stats.cached_posters_count} posters, {stats.cached_logos_count} logos ·{" "}
            {formatBytes(stats.artwork_cache_total_bytes)}). Local <code>cd/</code> folders inside your anime library,
            custom IDs, and Fribb mapping cache are never deleted.
          </div>
          {stats.custom_art_files_count > 0 && (
            <label className="flex items-center gap-2 text-[11px] text-[var(--ink-primary)] cursor-pointer">
              <input
                type="checkbox"
                checked={includeCustomArt}
                onChange={(e) => setIncludeCustomArt(e.target.checked)}
              />
              Also remove {stats.custom_art_files_count} custom uploaded artwork file(s) (
              {formatBytes(stats.custom_art_bytes)})
            </label>
          )}
          <div className="flex items-center gap-2 pt-0.5">
            <button
              type="button"
              onClick={() => void handleConfirmClearCache()}
              disabled={clearing}
              className="inline-flex items-center gap-1.5 rounded border border-red-500 bg-red-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-red-500 disabled:opacity-50"
            >
              {clearing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
              Confirm Clear Cache
            </button>
            <button
              type="button"
              onClick={() => {
                setConfirmClear(false);
                setIncludeCustomArt(false);
              }}
              disabled={clearing}
              className="rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-[11px] font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-50"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {clearNotice && (
        <div
          className="flex items-center gap-2 rounded-md border px-3 py-2 text-[11px] font-semibold"
          style={{
            backgroundColor: "var(--ok-bg)",
            borderColor: "var(--ok-border)",
            color: "var(--ok-ink)",
          }}
        >
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
          {clearNotice}
        </div>
      )}

      {error && (
        <div
          className="rounded border px-3 py-2 text-[11px]"
          style={{
            backgroundColor: "var(--err-bg)",
            borderColor: "var(--err-border)",
            color: "var(--err-ink)",
          }}
        >
          {error}
        </div>
      )}

      {/* Top KPI Cards */}
      <div className="grid grid-cols-2 gap-2.5">
        <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-3 space-y-1">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--ink-muted)]">
            <ImageIcon className="h-3.5 w-3.5 text-[var(--bd-accent)]" />
            Artwork Cache
          </div>
          <div className="text-base font-bold text-[var(--ink-primary)]">
            {formatBytes(stats.artwork_cache_total_bytes)}
          </div>
          <div className="text-[11px] text-[var(--ink-secondary)]">
            {stats.cached_posters_count} posters · {stats.cached_logos_count} logos
          </div>
        </div>

        <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-3 space-y-1">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--ink-muted)]">
            <Database className="h-3.5 w-3.5 text-[var(--dvd-accent)]" />
            Config & Database
          </div>
          <div className="text-base font-bold text-[var(--ink-primary)]">
            {formatBytes(stats.total_config_bytes)}
          </div>
          <div className="text-[11px] text-[var(--ink-secondary)]">
            DB {formatBytes(stats.db_size_bytes)} · {stats.custom_art_files_count} custom art
          </div>
        </div>

        <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-3 space-y-1">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--ink-muted)]">
            <FolderOpen className="h-3.5 w-3.5 text-[var(--bd-ink)]" />
            Export Bundles
          </div>
          <div className="text-base font-bold text-[var(--ink-primary)]">
            {formatBytes(stats.exports_total_bytes)}
          </div>
          <div className="text-[11px] text-[var(--ink-secondary)]">
            {stats.exports_job_count} batches · {stats.exports_file_count} files
          </div>
        </div>

        <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-3 space-y-1">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--ink-muted)]">
            <HardDrive className="h-3.5 w-3.5 text-[var(--ok-ink)]" />
            Anime Library
          </div>
          <div className="text-base font-bold text-[var(--ink-primary)]">
            {formatBytes(stats.total_library_bytes)}
          </div>
          <div className="text-[11px] text-[var(--ink-secondary)]">
            {stats.total_franchises} titles · {stats.total_episodes} episodes
          </div>
        </div>
      </div>

      {/* Cached File Breakdown */}
      <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] overflow-hidden">
        <div className="border-b border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-3 py-2 font-bold text-[var(--ink-primary)]">
          Cached Files & Space Breakdown
        </div>
        <div className="divide-y divide-[var(--border-hairline)]">
          <div className="flex items-center justify-between px-3 py-2">
            <div>
              <span className="font-semibold text-[var(--ink-primary)]">Cached Posters (.jpg)</span>
              <span className="ml-2 text-[11px] text-[var(--ink-muted)]">
                {stats.cached_franchise_dirs} franchise dirs · {stats.cached_season_dirs} season dirs
              </span>
            </div>
            <div className="font-semibold text-[var(--ink-primary)]">
              {stats.cached_posters_count} files · {formatBytes(stats.cached_posters_bytes)}
            </div>
          </div>

          <div className="flex items-center justify-between px-3 py-2">
            <span className="font-semibold text-[var(--ink-primary)]">Cached ClearLogos (.png)</span>
            <div className="font-semibold text-[var(--ink-primary)]">
              {stats.cached_logos_count} files · {formatBytes(stats.cached_logos_bytes)}
            </div>
          </div>

          <div className="flex items-center justify-between px-3 py-2">
            <span className="font-semibold text-[var(--ink-primary)]">Metadata Records (meta.json)</span>
            <div className="text-[var(--ink-secondary)]">{stats.cached_meta_count} files</div>
          </div>

          <div className="flex items-center justify-between px-3 py-2">
            <span className="font-semibold text-[var(--ink-primary)]">Custom Uploaded Artwork</span>
            <div className="font-semibold text-[var(--ink-primary)]">
              {stats.custom_art_files_count} files · {formatBytes(stats.custom_art_bytes)}
            </div>
          </div>

          <div className="flex items-center justify-between px-3 py-2">
            <span className="font-semibold text-[var(--ink-primary)]">Fribb ID Mapping Cache</span>
            <div className="text-[var(--ink-secondary)]">
              {stats.fribb_cache_present ? `Cached · ${formatBytes(stats.fribb_cache_bytes)}` : "Not downloaded"}
            </div>
          </div>

          <div className="flex items-center justify-between px-3 py-2">
            <div>
              <span className="font-semibold text-[var(--ink-primary)]">SQLite Store (app.db)</span>
              <span className="ml-2 text-[11px] text-[var(--ink-muted)]">
                {stats.external_ids_mapped_count} ID maps · {stats.saved_cover_overrides_count} saved covers
              </span>
            </div>
            <div className="font-semibold text-[var(--ink-primary)]">{formatBytes(stats.db_size_bytes)}</div>
          </div>
        </div>
      </div>

      {/* Library Artwork Coverage */}
      <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-3 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="font-bold text-[var(--ink-primary)]">Library Artwork Coverage</span>
          <span className="font-semibold text-[var(--ok-ink)]">
            {fullPct}% Full Art ({stats.franchises_full_art}/{stats.total_franchises})
          </span>
        </div>
        <div className="h-2 w-full overflow-hidden rounded-full border border-[var(--border-hairline)] bg-[var(--bg-subtle)]">
          <div
            className="h-full transition-all"
            style={{ width: `${fullPct}%`, backgroundColor: "var(--ok-ink)" }}
          />
        </div>
        <div className="grid grid-cols-3 gap-2 text-[11px]">
          <div className="rounded border border-[var(--border-hairline)] bg-[var(--bg-panel)] px-2.5 py-1.5">
            <div className="text-[var(--ink-muted)]">Full Art</div>
            <div className="font-bold text-[var(--ok-ink)]">{stats.franchises_full_art}</div>
          </div>
          <div className="rounded border border-[var(--border-hairline)] bg-[var(--bg-panel)] px-2.5 py-1.5">
            <div className="text-[var(--ink-muted)]">Partial Art</div>
            <div className="font-bold text-[var(--warn-ink)]">{stats.franchises_partial_art}</div>
          </div>
          <div className="rounded border border-[var(--border-hairline)] bg-[var(--bg-panel)] px-2.5 py-1.5">
            <div className="text-[var(--ink-muted)]">Missing Art</div>
            <div className="font-bold text-[var(--err-ink)]">{stats.franchises_missing_art}</div>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-[var(--ink-secondary)]">
          <span>
            Season Art Sources: <b>{stats.seasons_local_cd_art}</b> cd/ · <b>{stats.seasons_fetched_art}</b> fetched ·{" "}
            <b>{stats.seasons_custom_art}</b> custom
          </span>
          <span>
            {stats.total_seasons} seasons · <b>{stats.uncensored_franchises_count}</b> Uncensored (U)
          </span>
        </div>
      </div>

      {/* Mounted Root Folders Status */}
      <div className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-card)] p-3 space-y-2">
        <div className="font-bold text-[var(--ink-primary)]">Mounted Library Folders</div>
        <div className="space-y-1.5">
          {stats.roots.map((root) => (
            <div
              key={root.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-hairline)] bg-[var(--bg-panel)] px-2.5 py-2"
            >
              <div className="min-w-0">
                <div className="font-semibold text-[var(--ink-primary)]">{root.label}</div>
                <div className="truncate font-mono text-[10px] text-[var(--ink-muted)]">
                  {root.container_path} &harr; {root.windows_host_root}
                </div>
              </div>
              {!root.enabled ? (
                <span className="rounded border border-[var(--border-strong)] px-2 py-0.5 text-[10px] text-[var(--ink-muted)]">
                  Disabled
                </span>
              ) : !root.exists ? (
                <span
                  className="inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-semibold"
                  style={{
                    backgroundColor: "var(--err-bg)",
                    borderColor: "var(--err-border)",
                    color: "var(--err-ink)",
                  }}
                >
                  <AlertTriangle className="h-3 w-3" /> Not Found
                </span>
              ) : root.writable ? (
                <span
                  className="inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-semibold"
                  style={{
                    backgroundColor: "var(--ok-bg)",
                    borderColor: "var(--ok-border)",
                    color: "var(--ok-ink)",
                  }}
                >
                  <CheckCircle2 className="h-3 w-3" /> Read-Write (:rw)
                </span>
              ) : (
                <span
                  className="inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-semibold"
                  style={{
                    backgroundColor: "var(--warn-bg)",
                    borderColor: "var(--warn-border)",
                    color: "var(--warn-ink)",
                  }}
                >
                  <AlertTriangle className="h-3 w-3" /> Read-Only (:ro)
                </span>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
