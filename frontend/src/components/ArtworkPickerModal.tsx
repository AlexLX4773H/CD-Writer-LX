import { useEffect, useRef, useState } from "react";
import { Check, Layers, Loader2, Search, X } from "lucide-react";
import { api } from "../api/client";
import type {
  AnimeFranchise,
  ArtworkCandidate,
  ArtworkCandidatesResponse,
  BulkFetchStatus,
} from "../types";

interface ArtworkPickerModalProps {
  franchise: AnimeFranchise | null;
  initialSeasonId?: string;
  defaultMultiSelect?: boolean;
  onClose: () => void;
  onJobStarted: (job: BulkFetchStatus) => void;
}

export function ArtworkPickerModal({
  franchise,
  initialSeasonId,
  defaultMultiSelect = false,
  onClose,
  onJobStarted,
}: ArtworkPickerModalProps) {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<ArtworkCandidatesResponse | null>(null);

  const [targetSeasonId, setTargetSeasonId] = useState<string>("");
  const [multiSelect, setMultiSelect] = useState<boolean>(defaultMultiSelect);

  const [queryOverride, setQueryOverride] = useState("");
  const [tvdbOverride, setTvdbOverride] = useState("");
  const [tmdbOverride, setTmdbOverride] = useState("");

  const [selectedPosters, setSelectedPosters] = useState<ArtworkCandidate[]>([]);
  const [selectedLogos, setSelectedLogos] = useState<ArtworkCandidate[]>([]);
  const requestSeq = useRef(0);

  const fetchCandidates = async (useOverrides = false, seasonOverride?: string) => {
    if (!franchise) return;
    const seq = ++requestSeq.current;
    const activeSeason = seasonOverride !== undefined ? seasonOverride : targetSeasonId;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getArtworkCandidates(franchise.id, {
        ...(useOverrides
          ? {
              query: queryOverride.trim() || undefined,
              tvdbId: tvdbOverride.trim() || undefined,
              tmdbId: tmdbOverride.trim() || undefined,
            }
          : {}),
        seasonId: activeSeason || undefined,
      });
      if (seq !== requestSeq.current) return;
      setData(res);
      const defaultPoster = res.posters.find((p) => p.is_textless) ?? res.posters[0];
      const defaultLogo = res.logos.find((l) => l.language === "en") ?? res.logos[0];
      setSelectedPosters(defaultPoster ? [defaultPoster] : []);
      setSelectedLogos(defaultLogo ? [defaultLogo] : []);
    } catch (err) {
      if (seq !== requestSeq.current) return;
      setError(err instanceof Error ? err.message : "Failed to fetch candidates");
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  };

  useEffect(() => {
    if (franchise) {
      const sId = initialSeasonId ?? "";
      setTargetSeasonId(sId);
      setMultiSelect(defaultMultiSelect);
      setQueryOverride(franchise.primary_title);
      setTvdbOverride(franchise.external_ids.tvdb_id ? String(franchise.external_ids.tvdb_id) : "");
      setTmdbOverride(franchise.external_ids.tmdb_id ? String(franchise.external_ids.tmdb_id) : "");
      void fetchCandidates(false, sId);
    }
  }, [franchise?.id, initialSeasonId, defaultMultiSelect]);

  if (!franchise) return null;

  const togglePoster = (cand: ArtworkCandidate) => {
    setSelectedPosters((prev) => {
      const exists = prev.some((p) => p.id === cand.id);
      if (!multiSelect) {
        return exists ? [] : [cand];
      }
      return exists ? prev.filter((p) => p.id !== cand.id) : [...prev, cand];
    });
  };

  const toggleLogo = (cand: ArtworkCandidate) => {
    setSelectedLogos((prev) => {
      const exists = prev.some((l) => l.id === cand.id);
      if (!multiSelect) {
        return exists ? [] : [cand];
      }
      return exists ? prev.filter((l) => l.id !== cand.id) : [...prev, cand];
    });
  };

  const handleSave = async () => {
    if (selectedPosters.length === 0 && selectedLogos.length === 0) return;
    setSaving(true);
    setError(null);
    try {
      const job = await api.startSelectArtworkJob(franchise.id, {
        poster_url: selectedPosters[0]?.url,
        logo_url: selectedLogos[0]?.url,
        poster_urls: selectedPosters.map((p) => p.url),
        logo_urls: selectedLogos.map((l) => l.url),
        season_id: targetSeasonId || undefined,
        provider: selectedLogos[0]?.provider ?? selectedPosters[0]?.provider ?? "fanart",
      });
      onJobStarted(job);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start background artwork save");
    } finally {
      setSaving(false);
    }
  };

  const totalSelectedCount = selectedPosters.length + selectedLogos.length;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-[2px]">
      <div className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-lg border border-[var(--border-strong)] bg-[var(--bg-panel)] shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-[var(--border-hairline)] bg-[var(--bg-card)] px-5 py-3.5">
          <div>
            <h2 className="text-base font-bold text-[var(--ink-primary)]">{franchise.primary_title}</h2>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-[var(--ink-muted)]">
              {franchise.alternate_title && <span>{franchise.alternate_title}</span>}
              {data && (
                <span className="font-mono text-[11px] font-medium text-[var(--bd-ink)]">
                  AniList:{data.resolved_ids.anilist_id ?? "—"} · TVDB:{data.resolved_ids.tvdb_id ?? "—"} · TMDB:{data.resolved_ids.tmdb_id ?? "—"}
                </span>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-[var(--ink-muted)] hover:text-[var(--ink-primary)]"
            aria-label="Close artwork picker"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Optional Season Target & Multi-Save Controls */}
        <div className="border-b border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-5 py-2 flex flex-wrap items-center justify-between gap-2">
          {franchise.seasons.length > 1 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--ink-secondary)] mr-1">
                <Layers className="h-3 w-3" /> Save Target:
              </span>
              <button
                type="button"
                onClick={() => {
                  setTargetSeasonId("");
                  void fetchCandidates(false, "");
                }}
                className={`rounded border px-2 py-0.5 text-[11px] font-medium ${
                  targetSeasonId === ""
                    ? "bg-[var(--bd-accent)] border-[var(--bd-accent)] text-white"
                    : "bg-[var(--bg-card)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                Franchise Default
              </button>
              {franchise.seasons.map((s) => {
                const sLabel =
                  s.kind === "season"
                    ? `Season ${s.season_number}`
                    : s.special_subtitle || s.kind.toUpperCase();
                return (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => {
                      setTargetSeasonId(s.id);
                      void fetchCandidates(false, s.id);
                    }}
                    className={`rounded border px-2 py-0.5 text-[11px] font-medium ${
                      targetSeasonId === s.id
                        ? "bg-[var(--dvd-accent)] border-[var(--dvd-accent)] text-white"
                        : "bg-[var(--bg-card)] border-[var(--border-hairline)] text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]"
                    }`}
                  >
                    {sLabel}
                  </button>
                );
              })}
            </div>
          ) : (
            <span className="text-[11px] text-[var(--ink-muted)]">Single-season anime artwork</span>
          )}

          <label className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[var(--ink-primary)] cursor-pointer">
            <input
              type="checkbox"
              checked={multiSelect}
              onChange={(e) => {
                const next = e.target.checked;
                setMultiSelect(next);
                if (!next) {
                  setSelectedPosters((p) => (p[0] ? [p[0]] : []));
                  setSelectedLogos((l) => (l[0] ? [l[0]] : []));
                }
              }}
            />
            Save multiple posters / title PNGs
          </label>
        </div>

        {/* Manual Search / ID Override Bar */}
        <div className="border-b border-[var(--border-hairline)] bg-[var(--bg-panel)] px-5 py-2.5 flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={queryOverride}
            onChange={(e) => setQueryOverride(e.target.value)}
            placeholder="Custom title search..."
            className="flex-1 min-w-[180px] rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-xs text-[var(--ink-primary)]"
          />
          <input
            type="text"
            value={tvdbOverride}
            onChange={(e) => setTvdbOverride(e.target.value)}
            placeholder="TVDB ID"
            className="w-28 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-xs text-[var(--ink-primary)]"
          />
          <input
            type="text"
            value={tmdbOverride}
            onChange={(e) => setTmdbOverride(e.target.value)}
            placeholder="TMDB ID"
            className="w-28 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-xs text-[var(--ink-primary)]"
          />
          <button
            type="button"
            onClick={() => fetchCandidates(true)}
            disabled={loading}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
          >
            <Search className="h-3.5 w-3.5" /> Re-Search
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5 bg-[var(--bg-panel)]">
          {loading ? (
            <div className="flex items-center justify-center py-16 text-sm text-[var(--ink-secondary)] gap-2">
              <Loader2 className="h-5 w-5 animate-spin text-[var(--dvd-accent)]" />
              Resolving AniList / Fribb / Fanart.tv / TMDB candidates...
            </div>
          ) : (
            <>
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

              {data?.notes.map((n, i) => (
                <div
                  key={i}
                  className="rounded-md border px-3 py-2 text-xs"
                  style={{
                    backgroundColor: "var(--warn-bg)",
                    borderColor: "var(--warn-border)",
                    color: "var(--warn-ink)",
                  }}
                >
                  {n}
                </div>
              ))}

              {/* Posters */}
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-[var(--ink-secondary)] mb-2 tabular-nums">
                  Posters (.jpg) — {data?.posters.length ?? 0} found
                  {selectedPosters.length > 0 ? ` · ${selectedPosters.length} selected` : ""}
                </h3>
                <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-5 gap-3">
                  {(data?.posters ?? []).map((p) => {
                    const selIdx = selectedPosters.findIndex((item) => item.id === p.id);
                    const active = selIdx !== -1;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => togglePoster(p)}
                        className={`group relative overflow-hidden rounded-md border text-left transition ${
                          active
                            ? "border-[var(--dvd-accent)] ring-2 ring-[var(--dvd-accent)]/40"
                            : "border-[var(--border-hairline)] hover:border-[var(--border-strong)]"
                        }`}
                      >
                        <img
                          src={p.preview_url}
                          alt="Poster candidate"
                          className="aspect-[2/3] w-full object-cover bg-[var(--bg-subtle)]"
                        />
                        {(p.is_textless || (p.width && p.width < 800)) && (
                          <div className="absolute top-1.5 left-1.5 flex flex-col items-start gap-1">
                            {p.is_textless && (
                              <span className="rounded bg-emerald-700/90 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-white shadow">
                                No Title
                              </span>
                            )}
                            {p.width && p.width < 800 && (
                              <span className="rounded bg-amber-600/95 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-white shadow">
                                Low Res
                              </span>
                            )}
                          </div>
                        )}
                        <div className="p-1.5 text-[10px] bg-[var(--bg-card)] border-t border-[var(--border-hairline)] flex items-center justify-between gap-1 tabular-nums">
                          <span className="font-semibold text-[var(--dvd-ink)] truncate">{p.badge}</span>
                          <span className="text-[var(--ink-muted)] shrink-0">
                            {p.width && p.height ? `${p.width}×${p.height}` : p.language}
                          </span>
                        </div>
                        {active && (
                          <span className="absolute top-1.5 right-1.5 rounded-full bg-[var(--dvd-accent)] px-1.5 py-0.5 text-[10px] font-bold text-white flex items-center gap-0.5">
                            <Check className="h-3 w-3" />
                            {multiSelect ? selIdx + 1 : ""}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* ClearLogos */}
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-[var(--ink-secondary)] mb-2 tabular-nums">
                  Transparent ClearLogos (.png) — {data?.logos.length ?? 0} found
                  {selectedLogos.length > 0 ? ` · ${selectedLogos.length} selected` : ""}
                </h3>
                {(data?.logos.length ?? 0) === 0 ? (
                  <p className="text-xs text-[var(--ink-muted)]">
                    No transparent PNG logos returned (verify Fanart.tv or TMDB API keys in Settings, or upload a custom PNG in Disc Cover Studio).
                  </p>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                    {(data?.logos ?? []).map((l) => {
                      const selIdx = selectedLogos.findIndex((item) => item.id === l.id);
                      const active = selIdx !== -1;
                      return (
                        <button
                          key={l.id}
                          type="button"
                          onClick={() => toggleLogo(l)}
                          className={`relative overflow-hidden rounded-md border text-left transition ${
                            active
                              ? "border-[var(--bd-accent)] ring-2 ring-[var(--bd-accent)]/40"
                              : "border-[var(--border-hairline)] hover:border-[var(--border-strong)]"
                          }`}
                        >
                          <div className="checkerboard-bg h-28 flex items-center justify-center p-2">
                            <img
                              src={l.preview_url}
                              alt="Logo candidate"
                              className="max-h-full max-w-full object-contain"
                            />
                          </div>
                          <div className="p-1.5 text-[10px] bg-[var(--bg-card)] border-t border-[var(--border-hairline)] flex items-center justify-between gap-1 tabular-nums">
                            <span className="font-semibold text-[var(--bd-ink)] truncate">
                              {l.badge} ({l.language})
                            </span>
                            <span className="text-[var(--ink-muted)] shrink-0">
                              {l.width && l.height ? `${l.width}×${l.height}` : ""}
                            </span>
                          </div>
                          {active && (
                            <span className="absolute top-1.5 right-1.5 rounded-full bg-[var(--bd-accent)] px-1.5 py-0.5 text-[10px] font-bold text-white flex items-center gap-0.5">
                              <Check className="h-3 w-3" />
                              {multiSelect ? selIdx + 1 : ""}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between gap-2 border-t border-[var(--border-hairline)] bg-[var(--bg-card)] px-5 py-3">
          <span className="text-[11px] text-[var(--ink-muted)]">
            {targetSeasonId ? "Saving specifically to the selected season" : "Saving as franchise default artwork"}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] px-3.5 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleSave}
              disabled={saving || totalSelectedCount === 0}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd-accent)] bg-[var(--bd-accent)] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[var(--bd-accent-hover)] disabled:opacity-40"
            >
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {multiSelect && totalSelectedCount > 1
                ? `Save Selected Artwork (${totalSelectedCount})`
                : "Save Selected Artwork"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
