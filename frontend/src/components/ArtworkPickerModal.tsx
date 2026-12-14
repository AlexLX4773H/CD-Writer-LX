import { useEffect, useState } from "react";
import { Check, Loader2, Search, X } from "lucide-react";
import { api } from "../api/client";
import type { AnimeFranchise, ArtworkCandidate, ArtworkCandidatesResponse } from "../types";

interface ArtworkPickerModalProps {
  franchise: AnimeFranchise | null;
  onClose: () => void;
  onSaved: () => void;
}

export function ArtworkPickerModal({ franchise, onClose, onSaved }: ArtworkPickerModalProps) {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<ArtworkCandidatesResponse | null>(null);

  const [queryOverride, setQueryOverride] = useState("");
  const [tvdbOverride, setTvdbOverride] = useState("");
  const [tmdbOverride, setTmdbOverride] = useState("");

  const [selectedPoster, setSelectedPoster] = useState<ArtworkCandidate | null>(null);
  const [selectedLogo, setSelectedLogo] = useState<ArtworkCandidate | null>(null);

  const fetchCandidates = async (useOverrides = false) => {
    if (!franchise) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getArtworkCandidates(
        franchise.id,
        useOverrides
          ? {
              query: queryOverride.trim() || undefined,
              tvdbId: tvdbOverride.trim() || undefined,
              tmdbId: tmdbOverride.trim() || undefined,
            }
          : undefined
      );
      setData(res);
      setSelectedPoster(res.posters[0] ?? null);
      setSelectedLogo(res.logos[0] ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch candidates");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (franchise) {
      setQueryOverride(franchise.primary_title);
      setTvdbOverride(franchise.external_ids.tvdb_id ? String(franchise.external_ids.tvdb_id) : "");
      setTmdbOverride(franchise.external_ids.tmdb_id ? String(franchise.external_ids.tmdb_id) : "");
      void fetchCandidates(false);
    }
  }, [franchise?.id]);

  if (!franchise) return null;

  const handleSave = async () => {
    if (!selectedPoster && !selectedLogo) return;
    setSaving(true);
    setError(null);
    try {
      await api.selectArtwork(franchise.id, {
        poster_url: selectedPoster?.url,
        logo_url: selectedLogo?.url,
        provider: selectedLogo?.provider ?? selectedPoster?.provider ?? "fanart",
      });
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to download artwork");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-slate-800 px-5 py-3.5">
          <div>
            <h2 className="text-base font-semibold text-slate-100">{franchise.primary_title}</h2>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-400">
              {franchise.alternate_title && <span>{franchise.alternate_title}</span>}
              {data && (
                <span className="font-mono text-[11px] text-indigo-300">
                  AniList:{data.resolved_ids.anilist_id ?? "—"} · TVDB:{data.resolved_ids.tvdb_id ?? "—"} · TMDB:{data.resolved_ids.tmdb_id ?? "—"}
                </span>
              )}
            </div>
          </div>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-200">
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Manual Search / ID Override Bar */}
        <div className="border-b border-slate-800 bg-slate-950/60 px-5 py-2.5 flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={queryOverride}
            onChange={(e) => setQueryOverride(e.target.value)}
            placeholder="Custom title search..."
            className="flex-1 min-w-[180px] rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100"
          />
          <input
            type="text"
            value={tvdbOverride}
            onChange={(e) => setTvdbOverride(e.target.value)}
            placeholder="TVDB ID"
            className="w-28 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100"
          />
          <input
            type="text"
            value={tmdbOverride}
            onChange={(e) => setTmdbOverride(e.target.value)}
            placeholder="TMDB ID"
            className="w-28 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100"
          />
          <button
            type="button"
            onClick={() => fetchCandidates(true)}
            disabled={loading}
            className="inline-flex items-center gap-1 rounded-md bg-slate-800 px-3 py-1 text-xs font-medium text-slate-200 hover:bg-slate-700"
          >
            <Search className="h-3.5 w-3.5" /> Re-Search
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {loading ? (
            <div className="flex items-center justify-center py-16 text-sm text-slate-400 gap-2">
              <Loader2 className="h-5 w-5 animate-spin text-indigo-400" />
              Resolving AniList / Fribb / Fanart.tv / TMDB candidates...
            </div>
          ) : (
            <>
              {error && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-300">
                  {error}
                </div>
              )}

              {data?.notes.map((n, i) => (
                <div key={i} className="rounded-lg border border-amber-500/30 bg-amber-950/30 px-3 py-2 text-xs text-amber-200">
                  {n}
                </div>
              ))}

              {/* Posters */}
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-2">
                  Posters (.jpg) — {data?.posters.length ?? 0} found
                </h3>
                <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-5 gap-3">
                  {(data?.posters ?? []).map((p) => {
                    const active = selectedPoster?.id === p.id;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => setSelectedPoster(active ? null : p)}
                        className={`group relative overflow-hidden rounded-lg border text-left transition ${
                          active
                            ? "border-indigo-400 ring-2 ring-indigo-500/50"
                            : "border-slate-800 hover:border-slate-600"
                        }`}
                      >
                        <img
                          src={p.preview_url}
                          alt="Poster candidate"
                          className="aspect-[2/3] w-full object-cover bg-slate-950"
                        />
                        <div className="p-1.5 text-[10px] bg-slate-950/90 flex items-center justify-between">
                          <span className="font-medium text-indigo-300">{p.badge}</span>
                          <span className="text-slate-400">
                            {p.width && p.height ? `${p.width}×${p.height}` : p.language}
                          </span>
                        </div>
                        {active && (
                          <span className="absolute top-1.5 right-1.5 rounded-full bg-indigo-600 p-1 text-white">
                            <Check className="h-3 w-3" />
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* ClearLogos */}
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 mb-2">
                  Transparent ClearLogos (.png) — {data?.logos.length ?? 0} found
                </h3>
                {(data?.logos.length ?? 0) === 0 ? (
                  <p className="text-xs text-slate-500">
                    No transparent PNG logos returned (add a Fanart.tv or TMDB API key in Settings, or upload a custom PNG in the Cover Studio).
                  </p>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                    {(data?.logos ?? []).map((l) => {
                      const active = selectedLogo?.id === l.id;
                      return (
                        <button
                          key={l.id}
                          type="button"
                          onClick={() => setSelectedLogo(active ? null : l)}
                          className={`relative overflow-hidden rounded-lg border text-left transition ${
                            active
                              ? "border-indigo-400 ring-2 ring-indigo-500/50"
                              : "border-slate-800 hover:border-slate-600"
                          }`}
                        >
                          <div className="checkerboard-bg h-28 flex items-center justify-center p-2">
                            <img
                              src={l.preview_url}
                              alt="Logo candidate"
                              className="max-h-full max-w-full object-contain"
                            />
                          </div>
                          <div className="p-1.5 text-[10px] bg-slate-950/95 flex items-center justify-between">
                            <span className="font-medium text-sky-300">{l.badge} ({l.language})</span>
                            <span className="text-slate-400">
                              {l.width && l.height ? `${l.width}×${l.height}` : ""}
                            </span>
                          </div>
                          {active && (
                            <span className="absolute top-1.5 right-1.5 rounded-full bg-indigo-600 p-1 text-white">
                              <Check className="h-3 w-3" />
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
        <div className="flex items-center justify-end gap-2 border-t border-slate-800 px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-3.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving || (!selectedPoster && !selectedLogo)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
          >
            {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Save Selected Artwork
          </button>
        </div>
      </div>
    </div>
  );
}
