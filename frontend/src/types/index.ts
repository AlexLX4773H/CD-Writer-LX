export type MediaType = "CD" | "DVD" | "BD";

export interface ExternalIds {
  anilist_id: number | null;
  mal_id: number | null;
  tvdb_id: number | null;
  tmdb_id: number | null;
}

export interface AnimeRootMapping {
  id: string;
  label: string;
  container_path: string;
  windows_host_root: string;
  enabled: boolean;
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
  saved_posters: string[];
  saved_logos: string[];
  scope: "franchise" | "season" | "local_cd" | "none";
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
  root_id: string;
  root_label: string;
  source_container_root: string;
  source_windows_root: string;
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
  is_uncensored?: boolean;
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
  is_uncensored?: boolean;
}

export interface LibraryIndex {
  scanned_at: string;
  container_root: string;
  roots: AnimeRootMapping[];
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
  source_container_root?: string;
  source_windows_root?: string;
  season_mtime: string;
  season_number: number;
  kind: "season" | "movie" | "ova" | "special";
  episodes: EpisodeItem[];
  segment_size_bytes: number;
  is_partial_season: boolean;
  ep_start: number;
  ep_end: number;
  is_uncensored?: boolean;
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
  has_uncensored?: boolean;
  proposed_disc_name?: string;
  custom_disc_name?: string | null;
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

export interface RecommendedCompilation {
  id: string;
  title: string;
  selected_season_ids: string[];
  added_season_ids: string[];
  franchise_names: string[];
  total_bytes: number;
  added_bytes: number;
  total_capacity_bytes: number;
  fill_percent: number;
  remaining_bytes: number;
  disc_count_used: number;
  strategy: "max_fill" | "top_up" | "clean_cover" | "compact_pack";
  notes: string[];
}

export interface LongPathRenameCandidate {
  episode_id: string;
  season_id: string;
  franchise_id: string;
  franchise_title: string;
  disc_index: number;
  current_filename: string;
  current_windows_path: string;
  current_path_length: number;
  proposed_filename: string;
  proposed_windows_path: string;
  proposed_path_length: number;
  max_allowed_length: number;
  can_auto_shorten: boolean;
  reason?: string | null;
}

export interface RenamedEpisodeResult {
  old_episode_id: string;
  new_episode_id: string;
  old_filename: string;
  new_filename: string;
  status: "renamed" | "skipped" | "error";
  message?: string | null;
}

export interface RenameEpisodesResponse {
  results: RenamedEpisodeResult[];
  renamed_count: number;
  errors: string[];
  library: LibraryIndex;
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
  fitting_franchise_ids: string[];
  fitting_season_ids: string[];
  long_path_issues: LongPathRenameCandidate[];
  warnings: string[];
}

export interface ColorPair {
  fill_rgba: number[];
  outline_rgba: number[];
  swatches: number[][];
}

export interface PhotoLayer {
  slot_id: string;
  role: "background" | "logo" | "badge";
  side: "full" | "left" | "right" | "multi";
  franchise_id: string;
  image_path: string;
  filename: string;
  originalsize: number[];
  center: number[];
  scale: number;
  scale_y?: number | null;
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

export interface PrintMediaPreset {
  id: string;
  name: string;
  inner_mm: number;
  outer_mm: number;
  media_type: "CD" | "DVD" | "BD" | "ANY";
}

export interface CoverConfig {
  disc_index: number;
  template_id: "DL_001" | "DL_007" | "DL_COLLAGE";
  print_preset_id?: string | null;
  inner_diameter_mm: number;
  outer_diameter_mm: number;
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
  season_hint: number | null;
}

export interface ArtworkCandidatesResponse {
  franchise_id: string;
  season_id: string | null;
  primary_title: string;
  alternate_title: string | null;
  resolved_ids: ExternalIds;
  posters: ArtworkCandidate[];
  logos: ArtworkCandidate[];
  notes: string[];
}

export interface RootStorageStat {
  id: string;
  label: string;
  container_path: string;
  windows_host_root: string;
  enabled: boolean;
  exists: boolean;
  writable: boolean;
}

export interface SettingsStatsResponse {
  cached_posters_count: number;
  cached_posters_bytes: number;
  cached_logos_count: number;
  cached_logos_bytes: number;
  cached_meta_count: number;
  cached_franchise_dirs: number;
  cached_season_dirs: number;
  artwork_cache_total_bytes: number;
  custom_art_files_count: number;
  custom_art_bytes: number;
  fribb_cache_present: boolean;
  fribb_cache_bytes: number;
  db_size_bytes: number;
  total_config_bytes: number;
  exports_job_count: number;
  exports_file_count: number;
  exports_total_bytes: number;
  total_franchises: number;
  total_seasons: number;
  total_episodes: number;
  total_library_bytes: number;
  franchises_full_art: number;
  franchises_partial_art: number;
  franchises_missing_art: number;
  seasons_local_cd_art: number;
  seasons_fetched_art: number;
  seasons_custom_art: number;
  uncensored_franchises_count: number;
  external_ids_mapped_count: number;
  saved_cover_overrides_count: number;
  roots: RootStorageStat[];
}

export interface ClearCacheResponse {
  removed_files: number;
  freed_bytes: number;
  stats: SettingsStatsResponse;
}

export interface BulkFetchStatus {
  job_id: string;
  job_kind?: "bulk" | "select";
  status: "running" | "completed" | "failed" | "cancelled";
  total: number;
  completed: number;
  succeeded: number;
  failed: number;
  current_anime: string | null;
  current_franchise_id?: string | null;
  current_season_id?: string | null;
  active_franchise_ids?: string[];
  stage?: string | null;
  warnings?: string[];
  errors: string[];
}

export interface SettingsPublicResponse {
  windows_host_root: string;
  anime_roots: AnimeRootMapping[];
  media_capacities: Record<MediaType, number>;
  effective_capacities: Record<MediaType, number>;
  safety_margin_percent: number;
  flatten_release_subfolders: boolean;
  avoid_orphan_single_episode: boolean;
  default_font: string;
  save_fetched_art_to_cd_folder: boolean;
  save_exports_to_cd_folder: boolean;
  per_season_artwork: boolean;
  save_multiple_art_variants: boolean;
  print_presets: PrintMediaPreset[];
  default_print_preset_id: string | null;
  has_fanart_tv_api_key: boolean;
  has_fanart_tv_client_key: boolean;
  has_tmdb_api_key: boolean;
  fanart_tv_api_key_masked: string;
  fanart_tv_client_key_masked: string;
  tmdb_api_key_masked: string;
}

export interface SettingsUpdatePayload {
  windows_host_root?: string;
  anime_roots?: AnimeRootMapping[];
  media_capacities?: Record<MediaType, number>;
  safety_margin_percent?: number;
  flatten_release_subfolders?: boolean;
  avoid_orphan_single_episode?: boolean;
  default_font?: string;
  save_fetched_art_to_cd_folder?: boolean;
  save_exports_to_cd_folder?: boolean;
  per_season_artwork?: boolean;
  save_multiple_art_variants?: boolean;
  print_presets?: PrintMediaPreset[];
  default_print_preset_id?: string | null;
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
  cd_written_paths?: string[];
  warnings?: string[];
}
