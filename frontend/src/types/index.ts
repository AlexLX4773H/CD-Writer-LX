export type MediaType = "CD" | "DVD" | "BD";

export interface ExternalIds {
  anilist_id: number | null;
  mal_id: number | null;
  tvdb_id: number | null;
  tmdb_id: number | null;
}

export interface ArtworkInfo {
  background_jpg: string | null;
  logo_png: string | null;
  source:
    | "local_cd"
    | "fetched_fanart"
    | "fetched_tmdb"
    | "fetched_anilist"
    | "custom_upload"
    | "none";
  inherited: boolean;
  bg_dimensions: [number, number] | null;
  logo_dimensions: [number, number] | null;
}

export interface EpisodeItem {
  id: string;
  filename: string;
  relative_path: string;
  container_path: string;
  size_bytes: number;
  mtime: string;
  episode_number: number;
  season_number: number;
  is_special: boolean;
  special_label: string | null;
  parse_confidence: "high" | "medium" | "low";
}

export interface SeasonEntry {
  id: string;
  franchise_id: string;
  bucket: string;
  folder_name: string;
  relative_dir: string;
  container_dir: string;
  primary_title: string;
  alternate_title: string | null;
  season_number: number;
  kind: "season" | "movie" | "ova" | "special";
  special_subtitle: string | null;
  episodes: EpisodeItem[];
  total_size_bytes: number;
  episode_count: number;
  artwork: ArtworkInfo;
  is_empty: boolean;
  has_missing_episodes: boolean;
  missing_episode_numbers: number[];
}

export interface AnimeFranchise {
  id: string;
  primary_title: string;
  alternate_title: string | null;
  display_name: string;
  external_ids: ExternalIds;
  seasons: SeasonEntry[];
  total_size_bytes: number;
  total_episodes: number;
  has_poster: boolean;
  has_logo: boolean;
}

export interface LibraryIndex {
  scanned_at: string;
  container_root: string;
  franchises: AnimeFranchise[];
  total_size_bytes: number;
  total_franchises: number;
  total_seasons: number;
  total_episodes: number;
}

export interface DiscSegment {
  franchise_id: string;
  franchise_name: string;
  season_id: string;
  season_folder_name: string;
  season_relative_dir: string;
  season_container_dir: string;
  season_mtime: string;
  season_number: number;
  kind: "season" | "movie" | "ova" | "special";
  episodes: EpisodeItem[];
  segment_size_bytes: number;
  is_partial_season: boolean;
  ep_start: number;
  ep_end: number;
}

export interface PlannedDisc {
  disc_index: number;
  media_type: MediaType;
  usable_capacity_bytes: number;
  used_bytes: number;
  remaining_bytes: number;
  fill_percent: number;
  segments: DiscSegment[];
  distinct_franchises: string[];
  suggested_label_text: Record<string, string | null>;
}

export interface UnselectedSuggestion {
  target_type: "franchise" | "season";
  target_id: string;
  title: string;
  size_bytes: number;
  fit_ratio_percent: number;
}

export interface ComboSuggestion {
  discs: MediaType[];
  label: string;
  total_capacity_bytes: number;
  fill_percent: number;
  waste_bytes: number;
  fits_all: boolean;
}

export interface BurnPlan {
  plan_id: string;
  discs: PlannedDisc[];
  overflow_episodes: EpisodeItem[];
  total_capacity_bytes: number;
  total_selected_bytes: number;
  total_allocated_bytes: number;
  total_remaining_bytes: number;
  last_disc_remaining_bytes: number;
  overflow_bytes: number;
  rest_of_library_bytes: number;
  partial_franchise_remaining_bytes: Record<string, number>;
  unselected_fitting_suggestions: UnselectedSuggestion[];
  warnings: string[];
}

export interface ColorPair {
  fill_rgba: number[];
  outline_rgba: number[];
  swatches: number[][];
}

export interface PhotoLayer {
  slot_id: string;
  role: "background" | "logo";
  side: "full" | "left" | "right" | "multi";
  franchise_id: string;
  image_path: string;
  filename: string;
  originalsize: number[];
  center: number[];
  scale: number;
  zindex: number;
  frame_index: number | null;
}

export interface TextLayer {
  layer_id: string;
  side: "full" | "left" | "right";
  franchise_id: string | null;
  content: string;
  font_name: string;
  font_size: number;
  color: number[];
  bold: boolean;
  outline: boolean;
  outline_color: number[];
  center: number[];
  size: number[];
  scale: number;
  zindex: number;
}

export interface CoverConfig {
  disc_index: number;
  template_id: "DL_001" | "DL_007" | "DL_COLLAGE";
  featured_franchise_ids: string[];
  photos: PhotoLayer[];
  messages: TextLayer[];
  swatches_by_side: Record<string, number[][]>;
}

export interface ArtworkCandidate {
  id: string;
  kind: "poster" | "logo";
  provider: "fanart" | "tmdb" | "anilist";
  url: string;
  preview_url: string;
  language: string;
  is_textless: boolean;
  width: number | null;
  height: number | null;
  likes: number;
  score: number;
  badge: string;
}

export interface ArtworkCandidatesResponse {
  franchise_id: string;
  primary_title: string;
  alternate_title: string | null;
  resolved_ids: ExternalIds;
  posters: ArtworkCandidate[];
  logos: ArtworkCandidate[];
  notes: string[];
}

export interface BulkFetchStatus {
  job_id: string;
  status: "running" | "completed" | "failed";
  total: number;
  completed: number;
  succeeded: number;
  failed: number;
  current_anime: string | null;
  errors: string[];
}

export interface SettingsPublicResponse {
  windows_host_root: string;
  media_capacities: Record<MediaType, number>;
  effective_capacities: Record<MediaType, number>;
  safety_margin_percent: number;
  flatten_release_subfolders: boolean;
  avoid_orphan_single_episode: boolean;
  default_font: string;
  save_fetched_art_to_cd_folder: boolean;
  has_fanart_tv_api_key: boolean;
  has_fanart_tv_client_key: boolean;
  has_tmdb_api_key: boolean;
  fanart_tv_api_key_masked: string;
  fanart_tv_client_key_masked: string;
  tmdb_api_key_masked: string;
}

export interface SettingsUpdatePayload {
  windows_host_root?: string;
  media_capacities?: Record<MediaType, number>;
  safety_margin_percent?: number;
  flatten_release_subfolders?: boolean;
  avoid_orphan_single_episode?: boolean;
  default_font?: string;
  save_fetched_art_to_cd_folder?: boolean;
  fanart_tv_api_key?: string;
  fanart_tv_client_key?: string;
  tmdb_api_key?: string;
}

export interface ExportedFileInfo {
  filename: string;
  kind: string;
  size_bytes: number;
  download_url: string;
}

export interface ExportResponse {
  job_id: string;
  export_dir: string;
  files: ExportedFileInfo[];
  bundle_download_url: string | null;
}
