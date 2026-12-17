import type {
  ArtworkCandidatesResponse,
  ArtworkInfo,
  BulkFetchStatus,
  BurnPlan,
  ClearCacheResponse,
  ColorPair,
  ComboSuggestion,
  CoverConfig,
  ExportResponse,
  LibraryIndex,
  MediaType,
  PlannedDisc,
  RecommendedCompilation,
  RenameEpisodesResponse,
  SettingsPublicResponse,
  SettingsStatsResponse,
  SettingsUpdatePayload,
} from "../types";

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(detail || `HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export const BD_BADGE_TOKEN = "__BD_BADGE__";
export const SD_BADGE_TOKEN = "__SD_BADGE__";

export function bdBadgeUrl(): string {
  return "/api/covers/assets/bd-badge";
}

export function sdBadgeUrl(): string {
  return "/api/covers/assets/sd-badge";
}

export function artImageUrl(
  franchiseId: string,
  kind: "bg" | "logo",
  thumb = true,
  cacheBust = 0,
  opts?: { seasonId?: string; variantPath?: string }
): string {
  const params = new URLSearchParams({
    franchise_id: franchiseId,
    kind,
    thumb: String(thumb),
    v: String(cacheBust),
  });
  if (opts?.seasonId) params.set("season_id", opts.seasonId);
  if (opts?.variantPath) params.set("variant_path", opts.variantPath);
  return `/api/media/art?${params.toString()}`;
}

export const api = {
  getLibrary: () => apiJson<LibraryIndex>("/api/library"),
  scanLibrary: () => apiJson<LibraryIndex>("/api/library/scan", { method: "POST" }),
  renameEpisodes: (items: Array<{ episode_id: string; new_filename: string }>) =>
    apiJson<RenameEpisodesResponse>("/api/library/rename-episodes", {
      method: "POST",
      body: JSON.stringify({ items }),
    }),

  uploadCustomArt: async (
    franchiseId: string,
    kind: "bg" | "logo",
    file: File,
    seasonId?: string
  ): Promise<ArtworkInfo> => {
    const fd = new FormData();
    fd.append("kind", kind);
    if (seasonId) fd.append("season_id", seasonId);
    fd.append("file", file);
    const resp = await fetch(`/api/media/art/${encodeURIComponent(franchiseId)}`, {
      method: "POST",
      body: fd,
    });
    if (!resp.ok) throw new Error(await resp.text());
    return (await resp.json()) as ArtworkInfo;
  },

  getArtworkCandidates: (
    franchiseId: string,
    opts?: { query?: string; tvdbId?: string; tmdbId?: string; seasonId?: string }
  ) => {
    const params = new URLSearchParams();
    if (opts?.query) params.set("query", opts.query);
    if (opts?.tvdbId) params.set("tvdb_id", opts.tvdbId);
    if (opts?.tmdbId) params.set("tmdb_id", opts.tmdbId);
    if (opts?.seasonId) params.set("season_id", opts.seasonId);
    const qs = params.toString();
    return apiJson<ArtworkCandidatesResponse>(
      `/api/artwork/candidates/${encodeURIComponent(franchiseId)}${qs ? `?${qs}` : ""}`
    );
  },

  selectArtwork: (
    franchiseId: string,
    payload: {
      poster_url?: string;
      logo_url?: string;
      poster_urls?: string[];
      logo_urls?: string[];
      season_id?: string;
      provider?: string;
    }
  ) =>
    apiJson<{ artwork: ArtworkInfo; warnings: string[] }>(
      `/api/artwork/select/${encodeURIComponent(franchiseId)}`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  startSelectArtworkJob: (
    franchiseId: string,
    payload: {
      poster_url?: string;
      logo_url?: string;
      poster_urls?: string[];
      logo_urls?: string[];
      season_id?: string;
      provider?: string;
    }
  ) =>
    apiJson<BulkFetchStatus>(
      `/api/artwork/select-job/${encodeURIComponent(franchiseId)}`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  startBulkFetch: () =>
    apiJson<{ job_id: string }>("/api/artwork/fetch-missing", { method: "POST" }),

  getBulkJob: (jobId: string) =>
    apiJson<BulkFetchStatus>(`/api/artwork/jobs/${encodeURIComponent(jobId)}`),

  cancelArtworkJob: (jobId: string) =>
    apiJson<BulkFetchStatus>(`/api/artwork/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    }),

  testConnection: (provider: string, apiKey: string, clientKey = "") =>
    apiJson<{ ok: boolean; message: string }>("/api/artwork/test-connection", {
      method: "POST",
      body: JSON.stringify({ provider, api_key: apiKey, client_key: clientKey }),
    }),

  computePlan: (payload: {
    selected_season_ids: string[];
    discs: MediaType[];
    lock_franchise_order?: boolean;
    franchise_order_override?: string[] | null;
    forced_breaks?: string[] | null;
    excluded_episode_ids?: string[];
  }) => apiJson<BurnPlan>("/api/plan/compute", { method: "POST", body: JSON.stringify(payload) }),

  suggestCombos: (selectedSeasonIds: string[], excludedEpisodeIds?: string[]) =>
    apiJson<ComboSuggestion[]>("/api/plan/suggest-combos", {
      method: "POST",
      body: JSON.stringify({
        selected_season_ids: selectedSeasonIds,
        ...(excludedEpisodeIds && excludedEpisodeIds.length > 0
          ? { excluded_episode_ids: excludedEpisodeIds }
          : {}),
      }),
    }),

  recommendContent: (payload: {
    discs: MediaType[];
    selected_season_ids: string[];
    allow_partial_franchise_seasons?: boolean;
    offset?: number;
    limit?: number;
    excluded_episode_ids?: string[];
  }) =>
    apiJson<RecommendedCompilation[]>("/api/plan/recommend-content", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getDefaultCover: (payload: {
    disc: PlannedDisc;
    plan_id?: string;
    template_override?: string;
    reset?: boolean;
  }) =>
    apiJson<CoverConfig>("/api/covers/default", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  saveCoverOverride: (planId: string, discIndex: number, cover: CoverConfig) =>
    apiJson<CoverConfig>(`/api/covers/${encodeURIComponent(planId)}/${discIndex}`, {
      method: "PUT",
      body: JSON.stringify(cover),
    }),

  deleteCoverOverride: (planId: string, discIndex: number) =>
    apiJson<{ reset: boolean; plan_id: string; disc_index: number }>(
      `/api/covers/${encodeURIComponent(planId)}/${discIndex}`,
      { method: "DELETE" }
    ),

  getFranchiseColors: (franchiseId: string) =>
    apiJson<ColorPair>(`/api/covers/colors/${encodeURIComponent(franchiseId)}`),

  renderCoverPng: async (cover: CoverConfig): Promise<Blob> => {
    const resp = await fetch("/api/covers/render-png", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cover),
    });
    if (!resp.ok) {
      throw new Error((await resp.text()) || `HTTP ${resp.status}`);
    }
    return await resp.blob();
  },

  saveCoverPngToCd: (cover: CoverConfig, planId?: string) =>
    apiJson<{ saved_path: string | null; extra_saved_paths?: string[]; warning: string | null }>(
      "/api/covers/save-png-to-cd",
      {
        method: "POST",
        body: JSON.stringify({ cover, plan_id: planId || null }),
      }
    ),

  exportDxp: (plan: BurnPlan, jobName?: string, saveToCdFolder?: boolean, covers?: CoverConfig[]) =>
    apiJson<ExportResponse>("/api/export/dxp", {
      method: "POST",
      body: JSON.stringify({
        plan,
        ...(covers && covers.length > 0 ? { covers } : {}),
        job_name: jobName || null,
        ...(saveToCdFolder !== undefined ? { save_to_cd_folder: saveToCdFolder } : {}),
      }),
    }),

  exportEtdx: (plan: BurnPlan, covers: CoverConfig[], jobName?: string, saveToCdFolder?: boolean) =>
    apiJson<ExportResponse>("/api/export/etdx", {
      method: "POST",
      body: JSON.stringify({
        plan,
        covers,
        job_name: jobName || null,
        ...(saveToCdFolder !== undefined ? { save_to_cd_folder: saveToCdFolder } : {}),
      }),
    }),

  exportBundle: (plan: BurnPlan, covers: CoverConfig[], jobName?: string, saveToCdFolder?: boolean) =>
    apiJson<ExportResponse>("/api/export/bundle", {
      method: "POST",
      body: JSON.stringify({
        plan,
        covers,
        job_name: jobName || null,
        ...(saveToCdFolder !== undefined ? { save_to_cd_folder: saveToCdFolder } : {}),
      }),
    }),

  getSettings: () => apiJson<SettingsPublicResponse>("/api/settings"),

  getSettingsStats: () => apiJson<SettingsStatsResponse>("/api/settings/stats"),

  clearArtworkCache: (includeCustomArt = false) =>
    apiJson<ClearCacheResponse>("/api/settings/cache/clear", {
      method: "POST",
      body: JSON.stringify({ include_custom_art: includeCustomArt }),
    }),

  updateSettings: (payload: SettingsUpdatePayload) =>
    apiJson<SettingsPublicResponse>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
      keepalive: true,
    }),
};
