import type {
  ArtworkCandidatesResponse,
  ArtworkInfo,
  BulkFetchStatus,
  BurnPlan,
  ColorPair,
  ComboSuggestion,
  CoverConfig,
  ExportResponse,
  LibraryIndex,
  MediaType,
  PlannedDisc,
  SettingsPublicResponse,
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

export function artImageUrl(
  franchiseId: string,
  kind: "bg" | "logo",
  thumb = true,
  cacheBust = 0
): string {
  return `/api/media/art?franchise_id=${encodeURIComponent(franchiseId)}&kind=${kind}&thumb=${thumb}&v=${cacheBust}`;
}

export const api = {
  getLibrary: () => apiJson<LibraryIndex>("/api/library"),
  scanLibrary: () => apiJson<LibraryIndex>("/api/library/scan", { method: "POST" }),

  uploadCustomArt: async (franchiseId: string, kind: "bg" | "logo", file: File): Promise<ArtworkInfo> => {
    const fd = new FormData();
    fd.append("kind", kind);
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
    opts?: { query?: string; tvdbId?: string; tmdbId?: string }
  ) => {
    const params = new URLSearchParams();
    if (opts?.query) params.set("query", opts.query);
    if (opts?.tvdbId) params.set("tvdb_id", opts.tvdbId);
    if (opts?.tmdbId) params.set("tmdb_id", opts.tmdbId);
    const qs = params.toString();
    return apiJson<ArtworkCandidatesResponse>(
      `/api/artwork/candidates/${encodeURIComponent(franchiseId)}${qs ? `?${qs}` : ""}`
    );
  },

  selectArtwork: (
    franchiseId: string,
    payload: { poster_url?: string; logo_url?: string; provider?: string }
  ) =>
    apiJson<{ artwork: ArtworkInfo; warnings: string[] }>(
      `/api/artwork/select/${encodeURIComponent(franchiseId)}`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  startBulkFetch: () =>
    apiJson<{ job_id: string }>("/api/artwork/fetch-missing", { method: "POST" }),

  getBulkJob: (jobId: string) =>
    apiJson<BulkFetchStatus>(`/api/artwork/jobs/${encodeURIComponent(jobId)}`),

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
  }) => apiJson<BurnPlan>("/api/plan/compute", { method: "POST", body: JSON.stringify(payload) }),

  suggestCombos: (selectedSeasonIds: string[]) =>
    apiJson<ComboSuggestion[]>("/api/plan/suggest-combos", {
      method: "POST",
      body: JSON.stringify({ selected_season_ids: selectedSeasonIds }),
    }),

  getDefaultCover: (payload: { disc: PlannedDisc; plan_id?: string; template_override?: string }) =>
    apiJson<CoverConfig>("/api/covers/default", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  saveCoverOverride: (planId: string, discIndex: number, cover: CoverConfig) =>
    apiJson<CoverConfig>(`/api/covers/${encodeURIComponent(planId)}/${discIndex}`, {
      method: "PUT",
      body: JSON.stringify(cover),
    }),

  getFranchiseColors: (franchiseId: string) =>
    apiJson<ColorPair>(`/api/covers/colors/${encodeURIComponent(franchiseId)}`),

  exportDxp: (plan: BurnPlan, jobName?: string) =>
    apiJson<ExportResponse>("/api/export/dxp", {
      method: "POST",
      body: JSON.stringify({ plan, job_name: jobName || null }),
    }),

  exportEtdx: (plan: BurnPlan, covers: CoverConfig[], jobName?: string) =>
    apiJson<ExportResponse>("/api/export/etdx", {
      method: "POST",
      body: JSON.stringify({ plan, covers, job_name: jobName || null }),
    }),

  exportBundle: (plan: BurnPlan, covers: CoverConfig[], jobName?: string) =>
    apiJson<ExportResponse>("/api/export/bundle", {
      method: "POST",
      body: JSON.stringify({ plan, covers, job_name: jobName || null }),
    }),

  getSettings: () => apiJson<SettingsPublicResponse>("/api/settings"),

  updateSettings: (payload: SettingsUpdatePayload) =>
    apiJson<SettingsPublicResponse>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
};
