# 07 — Automated Poster & ClearLogo Artwork Fetcher Specification

## 1. Overview

Many anime folders in the collection do not yet have a local `cd/` subfolder containing a poster `.jpg` and transparent `.png` clearlogo. This module automatically discovers, previews, and downloads high-resolution posters and transparent clearlogos using **Fanart.tv** as the primary source and **TMDB Images** + **AniList** as free, equal-or-higher-quality fallbacks.

---

## 2. Provider Waterfall & Quality Comparison

| Priority | Provider | API Key Required? | Poster Quality (`.jpg`) | ClearLogo Quality (`.png`) | Best Use |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1 (Primary)** | **Fanart.tv API v3** | Free Project/Personal API Key (`FANART_TV_API_KEY`) | `tvposter` / `movieposter` (`1000×1426`) | `hdtvlogo` / `hdmovielogo` (`800×310` RGBA PNG) | Exact match to existing `cd/` assets; huge curated anime clearlogo library. |
| **2 (Equivalent Fallback)** | **TMDB API v3** | Free API Key (`TMDB_API_KEY`) | `posters` (up to `2000×3000`, often textless!) | `logos` (up to `1200–2000px` wide RGBA PNG) | Equal or higher resolution than Fanart.tv; great coverage for newer 2025–2026 seasonal anime. |
| **3 (Zero-Key Fallback)** | **AniList GraphQL** | **None (Free, no key)** | `coverImage.extraLarge` (~`460–1000px` portrait) | None | Always works out-of-the-box for ID resolution & fallback cover posters even before API keys are entered. |

---

## 3. Step-by-Step ID Resolution Pipeline (`artwork_fetcher.py`)

Fanart.tv requires a **TVDB ID** (for TV series) or **TMDB ID** (for movies). Using the structured folder parser from `01_SCANNER_AND_DATA_MODEL.md`, each franchise provides both `primary_title` and optional `alternate_title` (from parentheses).

### 3.1 Step 1 — Resolve AniList ID (Free, No Key)
- Endpoint: `POST https://graphql.anilist.co`
- Query `Media(search: $title, type: ANIME)` returning:
  - `id` (`anilist_id`), `idMal` (`mal_id`), `format` (`TV`, `MOVIE`, `OVA`, `SPECIAL`)
  - `title { romaji english native }`, `synonyms`
  - `coverImage { extraLarge large }`
- Strategy:
  1. Search with `primary_title`. Score match similarity against `english`, `romaji`, and `synonyms` (normalized lowercase alphanumeric).
  2. If no match or similarity `< 0.80` and `alternate_title` exists, search again with `alternate_title` and keep the higher-scoring result.

### 3.2 Step 2 — Map AniList/MAL ID -> TVDB ID & TMDB ID (Offline Map + TMDB Fallback)
- **Primary (Zero API calls)**: Download and cache `https://raw.githubusercontent.com/Fribb/anime-lists/master/anime-list-full.json` into `/config/cache/anime-list-full.json` (refresh if older than 7 days, with graceful offline fallback if GitHub is unreachable).
  - Lookup by `anilist_id` (fallback `mal_id`) -> extracts `thetvdb_id` and `themoviedb_id`.
- **Fallback (Brand-New Seasonal Anime)**: If the offline map has no `thetvdb_id`/`themoviedb_id` and `TMDB_API_KEY` is configured:
  - Query `GET https://api.themoviedb.org/3/search/tv?query=...` (or `/search/movie` if `kind == "movie"`), trying `primary_title` then `alternate_title`.
  - Call `GET https://api.themoviedb.org/3/tv/{tmdb_id}/external_ids` to retrieve `tvdb_id`.
- Persist resolved `{ anilist_id, mal_id, tvdb_id, tmdb_id }` in SQLite per `franchise_id` so subsequent lookups are instant.

---

## 4. Fetching & Ranking Candidate Artwork

### 4.1 Fanart.tv v3
- **TV Series**: `GET https://webservice.fanart.tv/v3/tv/{tvdb_id}`
- **Movies**: `GET https://webservice.fanart.tv/v3/movies/{tmdb_id}`
- Headers: `{"api-key": FANART_TV_API_KEY}` (plus `"client-key": FANART_TV_CLIENT_KEY` if user provides a personal key).
- **Candidate Posters**:
  - TV: combine `tvposter` (preferred) + `seasonposter` (boost items matching `season_number`).
  - Movie: `movieposter`.
  - Ranking: prefer `lang in ("en", "00", "")`, then sort by `int(likes)` descending.
- **Candidate Logos**:
  - TV: prefer `hdtvlogo` (800×310 PNG) over `clearlogo` (400×155 PNG).
  - Movie: prefer `hdmovielogo` over `movielogo`.
  - Ranking: prefer `lang == "en"` first, then `"ja"`, then `"00"`, sorted by `int(likes)` descending.

### 4.2 TMDB Images v3 (Fallback & High-Res Alternative)
- **TV Series**: `GET https://api.themoviedb.org/3/tv/{tmdb_id}/images?include_image_language=en,ja,null`
- **Movies**: `GET https://api.themoviedb.org/3/movie/{tmdb_id}/images?include_image_language=en,ja,null`
- Base URL: `https://image.tmdb.org/t/p/original{file_path}` (thumbnails: `/t/p/w500{file_path}`).
- **Candidate Posters**:
  - `posters[]`: Prefer **textless** (`iso_639_1 is None`, ideal for disc covers since the PNG logo sits on top!) or `"en"`, with `height > width` (portrait), sorted by `(is_textless, vote_average, width)` descending.
- **Candidate Logos**:
  - `logos[]`: Filter strictly to `.png` files (`file_path.endswith(".png")`, excluding `.svg` unless rasterized), prefer `iso_639_1 == "en"` then `"ja"`, sorted by `(vote_average, width)` descending.

### 4.3 AniList Zero-Key Fallback
- Always append `coverImage.extraLarge` as a fallback poster candidate labeled `AniList` so even with zero API keys configured, the user can immediately populate missing posters.

---

## 5. Storage, Format Normalization & Read-Only Safety

1. **Default Safe Cache (`/config/artwork/<franchise_id>/`)**:
   - Because `/media/anime` is mounted `:ro` by default, downloaded artwork is stored in `/config/artwork/<franchise_id>/`:
     - `poster.jpg` (converted/saved as RGB JPEG if source was WebP/PNG)
     - `logo.png` (preserved as RGBA transparent PNG)
     - `meta.json` (provider, source URLs, resolved IDs, downloaded timestamp)
   - Artwork precedence during scanning & cover generation:
     1. User custom upload (`/config/custom_art/<franchise_id>/`)
     2. Local `<season_folder>/cd/` files (`.jpg` + `.png`)
     3. Fetched cache (`/config/artwork/<franchise_id>/`)
     4. Inherited Season 1 artwork for Season 2+/OVA/Specials of the same franchise
2. **Optional Additive-Only Write-Back to `cd/` Folder**:
   - Setting: `save_fetched_art_to_cd_folder: bool = False`.
   - **HARD CONDITION (Non-Destructive Anime Directory)**: Never delete, move, rename, or overwrite any existing file or folder in the anime directory (`ANIME_CONTAINER_ROOT`).
   - If the user enables this AND `/media/anime` is mounted read-write (`rw`), only create `<anime_folder>/cd/` (`exist_ok=True`) if absent and write new non-existing `<slug>.jpg` / `<slug>.png` files (if a file with that name already exists, pick a unique non-conflicting filename or skip—never overwrite or delete existing assets, and never call `chmod`/`chown` so NTFS mounts never error).

---

## 6. Rate Limiting & Bulk Fetching

- **Bulk Fetch Job (`POST /api/artwork/fetch-missing`)**:
  - Runs asynchronously in a FastAPI background task for all franchises missing a poster or logo.
  - Throttles outbound requests (~2 requests/sec) with exponential backoff on HTTP `429`.
  - Automatically picks the #1 ranked poster and #1 ranked English PNG logo (Fanart.tv first, TMDB fallback, AniList poster fallback).
  - Exposes live progress (`GET /api/artwork/jobs/{job_id}`) showing `{ total, completed, succeeded, failed, current_anime }`.
- **Manual Override**: If auto-matching picks the wrong show, the user can enter a custom search query, `tvdb_id`, or `tmdb_id` directly in the UI Artwork Picker Modal and re-fetch candidates.
