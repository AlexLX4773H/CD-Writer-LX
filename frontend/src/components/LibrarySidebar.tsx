import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  CheckCircle2,
  CheckSquare,
  ChevronDown,
  ChevronRight,
  FolderTree,
  Image as ImageIcon,
  Loader2,
  Search,
  Square,
} from "lucide-react";
import type { AnimeFranchise, LibraryIndex } from "../types";
import { artImageUrl } from "../api/client";
import { formatBytes } from "../utils/format";

interface LibrarySidebarProps {
  library: LibraryIndex | null;
  selectedSeasonIds: Set<string>;
  excludedEpisodeIds?: Set<string>;
  lastDiscRemainingBytes: number;
  fittingFranchiseIds?: string[];
  fittingSeasonIds?: string[];
  fetchingFranchiseIds?: Set<string>;
  artCacheBust: number;
  onToggleSeason: (seasonId: string) => void;
  onToggleFranchise: (franchise: AnimeFranchise) => void;
  onRestoreSeasonEpisodes?: (seasonId: string) => void;
  onClearSelection: () => void;
  onOpenArtPicker: (franchise: AnimeFranchise, seasonId?: string) => void;
  onSortedOrderChange?: (franchiseIds: string[]) => void;
}

type ArtFilter = "all" | "has_art" | "missing_art" | "fits";
type SortField = "name" | "size" | "episodes" | "seasons" | "art";
type SortDir = "asc" | "desc";

const SORT_STORAGE_KEY = "cdwriter_library_sort_v1";

function loadSavedSort(): { sortBy: SortField; sortDir: SortDir } {
  try {
    const raw = localStorage.getItem(SORT_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (
        ["name", "size", "episodes", "seasons", "art"].includes(parsed.sortBy) &&
        ["asc", "desc"].includes(parsed.sortDir)
      ) {
        return { sortBy: parsed.sortBy, sortDir: parsed.sortDir };
      }
    }
  } catch {
    // ignore
  }
  return { sortBy: "name", sortDir: "asc" };
}

export function LibrarySidebar({
  library,
  selectedSeasonIds,
  excludedEpisodeIds,
  lastDiscRemainingBytes,
  fittingFranchiseIds,
  fittingSeasonIds,
  fetchingFranchiseIds,
  artCacheBust,
  onToggleSeason,
  onToggleFranchise,
  onRestoreSeasonEpisodes,
  onClearSelection,
  onOpenArtPicker,
  onSortedOrderChange,
}: LibrarySidebarProps) {
  const fittingFrSet = useMemo(
    () => (fittingFranchiseIds ? new Set(fittingFranchiseIds) : null),
    [fittingFranchiseIds]
  );
  const fittingSnSet = useMemo(
    () => (fittingSeasonIds ? new Set(fittingSeasonIds) : null),
    [fittingSeasonIds]
  );
  const initialSort = useMemo(() => loadSavedSort(), []);
  const [search, setSearch] = useState("");
  const [artFilter, setArtFilter] = useState<ArtFilter>("all");
  const [bucketFilter, setBucketFilter] = useState<string>("all");
  const [sortBy, setSortBy] = useState<SortField>(initialSort.sortBy);
  const [sortDir, setSortDir] = useState<SortDir>(initialSort.sortDir);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  useEffect(() => {
    try {
      localStorage.setItem(SORT_STORAGE_KEY, JSON.stringify({ sortBy, sortDir }));
    } catch {
      // ignore
    }
  }, [sortBy, sortDir]);

  const buckets = useMemo(() => {
    if (!library) return [];
    const set = new Set<string>();
    for (const fr of library.franchises) {
      for (const s of fr.seasons) set.add(s.bucket);
    }
    return Array.from(set).sort();
  }, [library]);

  const fitsWholeFranchise = useMemo(
    () => (fr: AnimeFranchise) =>
      fittingFrSet
        ? fittingFrSet.has(fr.id)
        : fr.total_size_bytes > 0 && fr.total_size_bytes <= lastDiscRemainingBytes,
    [fittingFrSet, lastDiscRemainingBytes]
  );

  const filteredAndSorted = useMemo(() => {
    if (!library) return [];
    const q = search.trim().toLowerCase();
    const list = library.franchises.filter((fr) => {
      if (bucketFilter !== "all" && !fr.seasons.some((s) => s.bucket === bucketFilter)) {
        return false;
      }
      if (q) {
        const hay = `${fr.primary_title} ${fr.alternate_title ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      const hasFullArt = fr.has_poster && fr.has_logo;
      if (artFilter === "has_art" && !hasFullArt) return false;
      if (artFilter === "missing_art" && hasFullArt) return false;
      if (artFilter === "fits") {
        const nonEmptySeasons = fr.seasons.filter((s) => !s.is_empty);
        const selectedCount = nonEmptySeasons.filter((s) => selectedSeasonIds.has(s.id)).length;
        const allSelected = nonEmptySeasons.length > 0 && selectedCount === nonEmptySeasons.length;
        if (allSelected) return false;
        if (selectedCount === 0) {
          if (!fitsWholeFranchise(fr)) return false;
        } else {
          const hasFittingRemainingSeason = nonEmptySeasons.some(
            (s) =>
              !selectedSeasonIds.has(s.id) &&
              (fittingSnSet ? fittingSnSet.has(s.id) : s.total_size_bytes <= lastDiscRemainingBytes)
          );
          if (!hasFittingRemainingSeason) return false;
        }
      }
      return true;
    });

    const isFranchiseSelected = (fr: AnimeFranchise) =>
      fr.seasons.some((s) => !s.is_empty && selectedSeasonIds.has(s.id));

    const mult = sortDir === "asc" ? 1 : -1;
    list.sort((a, b) => {
      const selA = isFranchiseSelected(a) ? 1 : 0;
      const selB = isFranchiseSelected(b) ? 1 : 0;
      if (selA !== selB) return selB - selA;

      let cmp = 0;
      if (sortBy === "name") {
        cmp = a.primary_title.localeCompare(b.primary_title, undefined, { sensitivity: "base" });
      } else if (sortBy === "size") {
        cmp = a.total_size_bytes - b.total_size_bytes;
      } else if (sortBy === "episodes") {
        cmp = a.total_episodes - b.total_episodes;
      } else if (sortBy === "seasons") {
        cmp = a.seasons.length - b.seasons.length;
      } else if (sortBy === "art") {
        const scoreA = (a.has_poster ? 1 : 0) + (a.has_logo ? 1 : 0);
        const scoreB = (b.has_poster ? 1 : 0) + (b.has_logo ? 1 : 0);
        cmp = scoreA - scoreB;
      }
      if (cmp === 0) {
        cmp = a.primary_title.localeCompare(b.primary_title, undefined, { sensitivity: "base" });
      }
      return cmp * mult;
    });
    return list;
  }, [library, search, artFilter, bucketFilter, selectedSeasonIds, lastDiscRemainingBytes, fitsWholeFranchise, fittingSnSet, sortBy, sortDir]);

  const onSortedOrderRef = useRef(onSortedOrderChange);
  onSortedOrderRef.current = onSortedOrderChange;
  const lastOrderSigRef = useRef("");

  useEffect(() => {
    const nextIds = filteredAndSorted.map((f) => f.id);
    const sig = nextIds.join(",");
    if (sig !== lastOrderSigRef.current) {
      lastOrderSigRef.current = sig;
      onSortedOrderRef.current?.(nextIds);
    }
  }, [filteredAndSorted]);

  const toggleExpand = (fid: string) => {
    setExpanded((prev) => ({ ...prev, [fid]: !prev[fid] }));
  };

  const rootCount = library?.roots.filter((r) => r.enabled).length ?? 0;
  const selectedInViewCount = useMemo(
    () =>
      filteredAndSorted.filter((fr) =>
        fr.seasons.some((s) => !s.is_empty && selectedSeasonIds.has(s.id))
      ).length,
    [filteredAndSorted, selectedSeasonIds]
  );

  return (
    <section className="flex flex-col rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-panel)] overflow-hidden h-[calc(100vh-158px)] min-h-[540px]">
      {/* Filter & Sort Header */}
      <div className="border-b border-[var(--border-hairline)] p-3 space-y-2.5 bg-[var(--bg-panel)]">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-[var(--ink-primary)] tabular-nums">
            Anime Library{" "}
            <span className="text-xs font-normal text-[var(--ink-muted)]">
              ({library?.total_franchises ?? 0} titles · {library?.total_episodes ?? 0} eps
              {rootCount > 1 ? ` · ${rootCount} paths` : ""})
            </span>
          </h2>
          {selectedSeasonIds.size > 0 && (
            <button
              type="button"
              onClick={onClearSelection}
              className="inline-flex items-center gap-1 rounded-md border border-red-700 bg-red-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-red-700 shadow-sm transition-colors"
            >
              Clear ({selectedSeasonIds.size})
            </button>
          )}
        </div>

        <div className="relative">
          <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-[var(--ink-muted)]" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search primary or alternate title..."
            className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] pl-8 pr-3 py-1.5 text-xs text-[var(--ink-primary)] placeholder:text-[var(--ink-muted)] focus:border-[var(--bd-accent)] focus:outline-none"
          />
        </div>

        {/* Filter Chips + Folder/Source Filter */}
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              ["all", "All"],
              ["has_art", "Has Art"],
              ["missing_art", "Missing Art"],
              ["fits", "Fits Space"],
            ] as [ArtFilter, string][]
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setArtFilter(id)}
              className={`rounded-md border px-2 py-1 text-[11px] font-medium transition ${
                artFilter === id
                  ? "bg-[var(--bd-accent)] border-[var(--bd-accent)] text-white"
                  : "bg-[var(--bg-card)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              {label}
            </button>
          ))}

          {buckets.length > 1 && (
            <label className="ml-auto inline-flex items-center gap-1 text-[11px] text-[var(--ink-muted)]">
              <FolderTree className="h-3 w-3" />
              <select
                value={bucketFilter}
                onChange={(e) => setBucketFilter(e.target.value)}
                aria-label="Filter by source folder"
                className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-1 text-[11px] text-[var(--ink-primary)]"
              >
                <option value="all">All Folders</option>
                {buckets.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        {/* Ordering Bar */}
        <div className="flex items-center justify-between gap-2 rounded-md border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-1.5">
          <span className="text-[11px] font-medium text-[var(--ink-secondary)]">Order by</span>
          <div className="flex items-center gap-1.5">
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortField)}
              aria-label="Order anime by"
              className="rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-0.5 text-[11px] font-medium text-[var(--ink-primary)]"
            >
              <option value="name">Name</option>
              <option value="size">Total Size</option>
              <option value="episodes">Episode Count</option>
              <option value="seasons">Season Count</option>
              <option value="art">Artwork Status</option>
            </select>

            <button
              type="button"
              onClick={() => setSortDir((d) => (d === "asc" ? "desc" : "asc"))}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-card)] px-2 py-0.5 text-[11px] font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
              title="Toggle ascending / descending order"
            >
              {sortDir === "asc" ? (
                <>
                  <ArrowUpNarrowWide className="h-3 w-3 text-[var(--bd-accent)]" />
                  Asc
                </>
              ) : (
                <>
                  <ArrowDownWideNarrow className="h-3 w-3 text-[var(--dvd-accent)]" />
                  Desc
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Franchise List */}
      <div className="min-h-0 flex-1 overflow-y-auto divide-y divide-[var(--border-hairline)] bg-[var(--bg-card)]">
        {filteredAndSorted.length === 0 ? (
          <div className="p-8 text-center text-xs text-[var(--ink-muted)]">
            {library?.total_franchises === 0
              ? "No anime folders found. Configure your anime paths in Settings or run Rescan."
              : "No anime match the current search or filters."}
          </div>
        ) : (
          filteredAndSorted.map((fr, idx) => {
            const nonEmptySeasons = fr.seasons.filter((s) => !s.is_empty);
            const selectedCount = nonEmptySeasons.filter((s) => selectedSeasonIds.has(s.id)).length;
            const allSelected = nonEmptySeasons.length > 0 && selectedCount === nonEmptySeasons.length;
            const someSelected = selectedCount > 0 && !allSelected;
            const isSelected = selectedCount > 0;
            const prevFr = idx > 0 ? filteredAndSorted[idx - 1] : null;
            const prevSelected = prevFr
              ? prevFr.seasons.some((s) => !s.is_empty && selectedSeasonIds.has(s.id))
              : false;
            const isExpanded = !!expanded[fr.id];
            const fitsRemaining = selectedCount === 0 && fitsWholeFranchise(fr);
            const hasFullArt = fr.has_poster && fr.has_logo;
            const isFetching = fetchingFranchiseIds?.has(fr.id) ?? false;
            const posterPath = fr.seasons.find((s) => s.artwork.background_jpg)?.artwork.background_jpg;

            return (
              <div
                key={fr.id}
                className={
                  isSelected
                    ? "bg-[var(--bg-card)] border-l-[3px] border-l-[var(--dvd-accent)]"
                    : "bg-[var(--bg-card)]"
                }
              >
                {idx === 0 && isSelected && (
                  <div className="flex items-center justify-between bg-[var(--dvd-tint)] px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-[var(--dvd-ink)] border-b border-[var(--border-hairline)]">
                    <span>Selected Anime ({selectedInViewCount})</span>
                  </div>
                )}
                {idx > 0 && !isSelected && prevSelected && (
                  <div className="bg-[var(--bg-subtle)] px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-[var(--ink-muted)] border-b border-[var(--border-hairline)]">
                    Library
                  </div>
                )}
                <div className="flex items-start gap-2.5 p-2.5 hover:bg-[var(--bg-subtle)] transition-colors">
                  <button
                    type="button"
                    disabled={nonEmptySeasons.length === 0}
                    onClick={() => onToggleFranchise(fr)}
                    className="mt-1 text-[var(--ink-muted)] hover:text-[var(--dvd-accent)] disabled:opacity-30"
                    title="Select/deselect all seasons"
                  >
                    {allSelected ? (
                      <CheckSquare className="h-4 w-4 text-[var(--dvd-accent)]" />
                    ) : someSelected ? (
                      <CheckSquare className="h-4 w-4 text-[var(--bd-accent)]" />
                    ) : (
                      <Square className="h-4 w-4" />
                    )}
                  </button>

                  {/* Poster thumbnail */}
                  <div className="relative h-12 w-9 shrink-0 overflow-hidden rounded border border-[var(--border-hairline)] bg-[var(--bg-subtle)] flex items-center justify-center">
                    {fr.has_poster ? (
                      <img
                        src={artImageUrl(
                          fr.id,
                          "bg",
                          true,
                          artCacheBust,
                          posterPath ? { variantPath: posterPath } : undefined
                        )}
                        alt={fr.primary_title}
                        loading="eager"
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <ImageIcon className="h-4 w-4 text-[var(--ink-muted)]" />
                    )}
                    {isFetching && (
                      <div
                        className="absolute inset-0 flex items-center justify-center bg-black/55"
                        title="Downloading artwork in background..."
                      >
                        <Loader2 className="h-4 w-4 animate-spin text-sky-300" />
                      </div>
                    )}
                  </div>

                  {/* Franchise info */}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => toggleExpand(fr.id)}
                        className="text-left group flex items-start gap-1 min-w-0"
                      >
                        {isExpanded ? (
                          <ChevronDown className="h-3.5 w-3.5 mt-0.5 shrink-0 text-[var(--ink-muted)]" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 mt-0.5 shrink-0 text-[var(--ink-muted)]" />
                        )}
                        <div className="min-w-0">
                          <div className="text-xs font-semibold text-[var(--ink-primary)] group-hover:text-[var(--bd-accent)] truncate">
                            {fr.primary_title}
                          </div>
                          {fr.alternate_title && (
                            <div className="text-[11px] text-[var(--ink-muted)] truncate">
                              {fr.alternate_title}
                            </div>
                          )}
                        </div>
                      </button>

                      <div className="flex items-center gap-1.5 shrink-0">
                        {fr.is_uncensored && (
                          <span
                            className="inline-flex items-center rounded border border-pink-400/60 bg-pink-500/15 px-1.5 py-0.5 text-[10px] font-bold text-pink-400"
                            title="Uncensored anime detected (folder ends with U)"
                          >
                            U
                          </span>
                        )}
                        {fitsRemaining && (
                          <span
                            className="inline-flex items-center gap-0.5 rounded border px-1.5 py-0.5 text-[10px] font-semibold"
                            style={{
                              backgroundColor: "var(--ok-bg)",
                              borderColor: "var(--ok-border)",
                              color: "var(--ok-ink)",
                            }}
                          >
                            <CheckCircle2 className="h-2.5 w-2.5" /> Fits
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => onOpenArtPicker(fr)}
                          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold border"
                          style={
                            isFetching
                              ? {
                                  backgroundColor: "var(--bd-tint)",
                                  borderColor: "var(--bd-border)",
                                  color: "var(--bd-ink)",
                                }
                              : hasFullArt
                              ? {
                                  backgroundColor: "var(--ok-bg)",
                                  borderColor: "var(--ok-border)",
                                  color: "var(--ok-ink)",
                                }
                              : {
                                  backgroundColor: "var(--warn-bg)",
                                  borderColor: "var(--warn-border)",
                                  color: "var(--warn-ink)",
                                }
                          }
                        >
                          {isFetching ? (
                            <>
                              <Loader2 className="h-2.5 w-2.5 animate-spin" /> Fetching
                            </>
                          ) : hasFullArt ? (
                            "Art OK"
                          ) : (
                            "Fetch Art"
                          )}
                        </button>
                      </div>
                    </div>

                    <div className="mt-1 flex items-center gap-2 text-[11px] text-[var(--ink-muted)] tabular-nums">
                      <span className="font-semibold text-[var(--ink-secondary)]">
                        {formatBytes(fr.total_size_bytes)}
                      </span>
                      <span>·</span>
                      <span>
                        {fr.seasons.length} {fr.seasons.length === 1 ? "folder" : "folders"}
                      </span>
                      <span>·</span>
                      <span>{fr.total_episodes} eps</span>
                    </div>
                  </div>
                </div>

                {/* Expanded Seasons */}
                {isExpanded && (
                  <div className="bg-[var(--bg-subtle)] border-t border-[var(--border-hairline)] pl-9 pr-3 py-1.5 space-y-1">
                    {fr.seasons.map((season) => {
                      const isChecked = selectedSeasonIds.has(season.id);
                      const seasonLabel =
                        season.kind === "season"
                          ? `Season ${season.season_number}`
                          : season.special_subtitle || season.kind.toUpperCase();
                      const variantCount = Math.max(
                        season.artwork.saved_posters.length,
                        season.artwork.saved_logos.length
                      );

                      return (
                        <div
                          key={season.id}
                          className={`flex items-center justify-between gap-2 rounded px-2 py-1 text-xs ${
                            season.is_empty ? "opacity-50" : "hover:bg-[var(--bg-hover)]"
                          }`}
                        >
                          <button
                            type="button"
                            disabled={season.is_empty}
                            onClick={() => !season.is_empty && onToggleSeason(season.id)}
                            className="flex items-center gap-2 min-w-0 flex-1 text-left disabled:cursor-not-allowed"
                          >
                            {season.is_empty ? (
                              <Square className="h-3.5 w-3.5 text-[var(--ink-muted)] shrink-0" />
                            ) : isChecked ? (
                              <CheckSquare className="h-3.5 w-3.5 text-[var(--dvd-accent)] shrink-0" />
                            ) : (
                              <Square className="h-3.5 w-3.5 text-[var(--ink-muted)] shrink-0" />
                            )}
                            <span className="truncate font-medium text-[var(--ink-primary)]">
                              {seasonLabel}
                            </span>
                            {rootCount > 1 && (
                              <span className="rounded border border-[var(--border-hairline)] bg-[var(--bg-card)] px-1 py-0 text-[10px] text-[var(--ink-muted)]">
                                {season.root_label}
                              </span>
                            )}
                            {season.is_empty && (
                              <span className="rounded border border-[var(--border-hairline)] bg-[var(--bg-card)] px-1.5 text-[10px] text-[var(--ink-muted)]">
                                Empty
                              </span>
                            )}
                            {season.has_missing_episodes && (
                              <span
                                className="inline-flex items-center gap-0.5 text-[10px]"
                                style={{ color: "var(--warn-ink)" }}
                                title={`Missing episodes: ${season.missing_episode_numbers.join(", ")}`}
                              >
                                <AlertTriangle className="h-3 w-3" /> Missing ep
                              </span>
                            )}
                            {!isChecked && !season.is_empty && fittingSnSet?.has(season.id) && (
                              <span
                                className="rounded border px-1 py-0 text-[10px] font-semibold"
                                style={{
                                  backgroundColor: "var(--ok-bg)",
                                  borderColor: "var(--ok-border)",
                                  color: "var(--ok-ink)",
                                }}
                              >
                                Fits
                              </span>
                            )}
                          </button>

                          <div className="flex items-center gap-2 shrink-0 tabular-nums">
                            {isChecked &&
                              excludedEpisodeIds &&
                              season.episodes.some((ep) => excludedEpisodeIds.has(ep.id)) && (
                                <button
                                  type="button"
                                  onClick={() => onRestoreSeasonEpisodes?.(season.id)}
                                  className="rounded border border-[var(--bd-border)] bg-[var(--bd-tint)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--bd-ink)] hover:brightness-95"
                                  title="Restore removed episodes for this season"
                                >
                                  Restore
                                </button>
                              )}
                            {fr.seasons.length > 1 && (
                              <button
                                type="button"
                                onClick={() => onOpenArtPicker(fr, season.id)}
                                className="rounded border border-[var(--border-hairline)] bg-[var(--bg-card)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
                                title="Select poster/logo specifically for this season"
                              >
                                {season.artwork.scope === "season" || season.artwork.scope === "local_cd"
                                  ? `Season Art${variantCount > 1 ? ` (${variantCount})` : ""}`
                                  : "Season Art"}
                              </button>
                            )}
                            <span className="text-[11px] text-[var(--ink-muted)]">
                              {isChecked &&
                              excludedEpisodeIds &&
                              season.episodes.some((ep) => excludedEpisodeIds.has(ep.id))
                                ? `${season.episodes.filter((ep) => !excludedEpisodeIds.has(ep.id)).length}/${season.episode_count} eps`
                                : `${season.episode_count} eps`}{" "}
                              · {formatBytes(season.total_size_bytes)}
                            </span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}
