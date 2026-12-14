import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckSquare,
  ChevronDown,
  ChevronRight,
  Image as ImageIcon,
  Search,
  Sparkles,
  Square,
} from "lucide-react";
import type { AnimeFranchise, LibraryIndex } from "../types";
import { artImageUrl } from "../api/client";
import { formatBytes } from "../utils/format";

interface LibrarySidebarProps {
  library: LibraryIndex | null;
  selectedSeasonIds: Set<string>;
  lastDiscRemainingBytes: number;
  artCacheBust: number;
  onToggleSeason: (seasonId: string) => void;
  onToggleFranchise: (franchise: AnimeFranchise) => void;
  onClearSelection: () => void;
  onOpenArtPicker: (franchise: AnimeFranchise) => void;
}

type ArtFilter = "all" | "has_art" | "missing_art" | "fits";

export function LibrarySidebar({
  library,
  selectedSeasonIds,
  lastDiscRemainingBytes,
  artCacheBust,
  onToggleSeason,
  onToggleFranchise,
  onClearSelection,
  onOpenArtPicker,
}: LibrarySidebarProps) {
  const [search, setSearch] = useState("");
  const [artFilter, setArtFilter] = useState<ArtFilter>("all");
  const [bucketFilter, setBucketFilter] = useState<string>("all");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  const buckets = useMemo(() => {
    if (!library) return [];
    const set = new Set<string>();
    for (const fr of library.franchises) {
      for (const s of fr.seasons) set.add(s.bucket);
    }
    return Array.from(set).sort();
  }, [library]);

  const filtered = useMemo(() => {
    if (!library) return [];
    const q = search.trim().toLowerCase();
    return library.franchises.filter((fr) => {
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
        const anySelected = fr.seasons.some((s) => selectedSeasonIds.has(s.id));
        if (anySelected || fr.total_size_bytes <= 0 || fr.total_size_bytes > lastDiscRemainingBytes) {
          return false;
        }
      }
      return true;
    });
  }, [library, search, artFilter, bucketFilter, selectedSeasonIds, lastDiscRemainingBytes]);

  const toggleExpand = (fid: string) => {
    setExpanded((prev) => ({ ...prev, [fid]: !prev[fid] }));
  };

  return (
    <section className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/60 overflow-hidden h-[calc(100vh-158px)] min-h-[540px]">
      {/* Filter Header */}
      <div className="border-b border-slate-800 p-3 space-y-2.5 bg-slate-900/90">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100">
            Anime Library{" "}
            <span className="text-xs font-normal text-slate-400">
              ({library?.total_franchises ?? 0} titles · {library?.total_episodes ?? 0} eps)
            </span>
          </h2>
          {selectedSeasonIds.size > 0 && (
            <button
              type="button"
              onClick={onClearSelection}
              className="text-xs text-rose-400 hover:text-rose-300"
            >
              Clear ({selectedSeasonIds.size})
            </button>
          )}
        </div>

        <div className="relative">
          <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search primary or alternate title..."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 pl-8 pr-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
        </div>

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
              className={`rounded-md px-2 py-1 text-[11px] font-medium transition ${
                artFilter === id
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-800 text-slate-300 hover:bg-slate-700"
              }`}
            >
              {label}
            </button>
          ))}

          {buckets.length > 1 && (
            <select
              value={bucketFilter}
              onChange={(e) => setBucketFilter(e.target.value)}
              className="ml-auto rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-300"
            >
              <option value="all">All Folders</option>
              {buckets.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      {/* Franchise List */}
      <div className="flex-1 overflow-y-auto divide-y divide-slate-800/80">
        {filtered.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400">
            {library?.total_franchises === 0
              ? "No anime folders found in ANIME_CONTAINER_ROOT. Mount your anime directory or run Rescan."
              : "No anime match the current search/filters."}
          </div>
        ) : (
          filtered.map((fr) => {
            const nonEmptySeasons = fr.seasons.filter((s) => !s.is_empty);
            const selectedCount = nonEmptySeasons.filter((s) => selectedSeasonIds.has(s.id)).length;
            const allSelected = nonEmptySeasons.length > 0 && selectedCount === nonEmptySeasons.length;
            const someSelected = selectedCount > 0 && !allSelected;
            const isExpanded = !!expanded[fr.id];
            const fitsRemaining =
              selectedCount === 0 &&
              fr.total_size_bytes > 0 &&
              fr.total_size_bytes <= lastDiscRemainingBytes;
            const hasFullArt = fr.has_poster && fr.has_logo;

            return (
              <div key={fr.id} className="bg-slate-900/30">
                <div className="flex items-start gap-2.5 p-2.5 hover:bg-slate-800/40">
                  <button
                    type="button"
                    disabled={nonEmptySeasons.length === 0}
                    onClick={() => onToggleFranchise(fr)}
                    className="mt-1 text-slate-400 hover:text-indigo-400 disabled:opacity-30"
                    title="Select/deselect all seasons"
                  >
                    {allSelected ? (
                      <CheckSquare className="h-4 w-4 text-indigo-400" />
                    ) : someSelected ? (
                      <CheckSquare className="h-4 w-4 text-amber-400" />
                    ) : (
                      <Square className="h-4 w-4" />
                    )}
                  </button>

                  {/* Poster thumbnail */}
                  <div className="h-12 w-9 shrink-0 overflow-hidden rounded border border-slate-700 bg-slate-800 flex items-center justify-center">
                    {fr.has_poster ? (
                      <img
                        src={artImageUrl(fr.id, "bg", true, artCacheBust)}
                        alt={fr.primary_title}
                        className="h-full w-full object-cover"
                        loading="lazy"
                      />
                    ) : (
                      <ImageIcon className="h-4 w-4 text-slate-600" />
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
                          <ChevronDown className="h-3.5 w-3.5 mt-0.5 shrink-0 text-slate-500" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 mt-0.5 shrink-0 text-slate-500" />
                        )}
                        <div className="min-w-0">
                          <div className="text-xs font-semibold text-slate-100 group-hover:text-indigo-300 truncate">
                            {fr.primary_title}
                          </div>
                          {fr.alternate_title && (
                            <div className="text-[11px] text-slate-400 truncate">
                              {fr.alternate_title}
                            </div>
                          )}
                        </div>
                      </button>

                      <div className="flex items-center gap-1.5 shrink-0">
                        {fitsRemaining && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                            <Sparkles className="h-2.5 w-2.5" /> Fits!
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => onOpenArtPicker(fr)}
                          className={`rounded px-1.5 py-0.5 text-[10px] font-medium border ${
                            hasFullArt
                              ? "border-emerald-500/30 bg-emerald-950/40 text-emerald-300 hover:bg-emerald-900/50"
                              : "border-amber-500/40 bg-amber-950/40 text-amber-300 hover:bg-amber-900/50"
                          }`}
                        >
                          {hasFullArt ? "Art OK" : "Fetch Art"}
                        </button>
                      </div>
                    </div>

                    <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-400">
                      <span className="font-medium text-slate-300">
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
                  <div className="bg-slate-950/60 border-t border-slate-800/70 pl-9 pr-3 py-1.5 space-y-1">
                    {fr.seasons.map((season) => {
                      const isChecked = selectedSeasonIds.has(season.id);
                      const seasonLabel =
                        season.kind === "season"
                          ? `Season ${season.season_number}`
                          : season.special_subtitle || season.kind.toUpperCase();
                      return (
                        <div
                          key={season.id}
                          className={`flex items-center justify-between gap-2 rounded px-2 py-1 text-xs ${
                            season.is_empty
                              ? "opacity-45 cursor-not-allowed"
                              : "hover:bg-slate-800/50 cursor-pointer"
                          }`}
                          onClick={() => !season.is_empty && onToggleSeason(season.id)}
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            {season.is_empty ? (
                              <Square className="h-3.5 w-3.5 text-slate-600 shrink-0" />
                            ) : isChecked ? (
                              <CheckSquare className="h-3.5 w-3.5 text-indigo-400 shrink-0" />
                            ) : (
                              <Square className="h-3.5 w-3.5 text-slate-500 shrink-0" />
                            )}
                            <span className="truncate text-slate-200">{seasonLabel}</span>
                            {season.is_empty && (
                              <span className="rounded bg-slate-800 px-1.5 py-0.2 text-[10px] text-slate-400">
                                Empty
                              </span>
                            )}
                            {season.has_missing_episodes && (
                              <span
                                className="inline-flex items-center gap-0.5 text-[10px] text-amber-400"
                                title={`Missing episodes: ${season.missing_episode_numbers.join(", ")}`}
                              >
                                <AlertTriangle className="h-3 w-3" /> Missing ep
                              </span>
                            )}
                          </div>
                          <div className="shrink-0 text-[11px] text-slate-400">
                            {season.episode_count} eps · {formatBytes(season.total_size_bytes)}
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
