# 05 — REST API & Interactive Web UI Specification

## 1. FastAPI Backend Endpoints

All API routes are prefixed with `/api`. In production, FastAPI serves the built React SPA from `/` for all non-API paths.

### 1.1 Library & Scanning
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/library` | Returns cached `LibraryIndex` (franchises with `primary_title`, `alternate_title`, `external_ids`, seasons, episodes, sizes, artwork flags, missing-episode warnings). Triggers initial scan if cache is empty. |
| `POST` | `/api/library/scan` | Forces a fresh filesystem scan of `ANIME_CONTAINER_ROOT` and returns updated `LibraryIndex`. |
| `GET` | `/api/media/art` | Serves a resized preview of an anime's poster `.jpg` or logo `.png` (local `cd/`, fetched cache, or custom upload) via safe path-verified query param (`?season_id=...&kind=bg|logo`). |
| `POST` | `/api/media/art/{franchise_id}` | Uploads custom background `.jpg` or logo `.png` to `/config/custom_art/{franchise_id}/`. |

### 1.2 Automated Artwork Fetcher (`07_ARTWORK_FETCHER_SPEC.md`)
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/artwork/candidates/{franchise_id}` | Resolves AniList/TVDB/TMDB IDs (or accepts optional `?query=...&tvdb_id=...&tmdb_id=...` overrides) and returns ranked candidate Posters and Transparent Logos from Fanart.tv, TMDB, and AniList with resolution/provider badges. |
| `POST` | `/api/artwork/select/{franchise_id}` | Downloads the user-selected poster URL and/or logo URL into `/config/artwork/{franchise_id}/` (and optionally `<anime>/cd/` if write-back is enabled), refreshes artwork metadata, and returns updated `ArtworkInfo`. |
| `POST` | `/api/artwork/fetch-missing` | Starts a rate-limited background job to auto-fetch top-ranked posters + English PNG logos for all franchises missing artwork. Returns `{ job_id }`. |
| `GET` | `/api/artwork/jobs/{job_id}` | Polls bulk-fetch job progress (`{ status, total, completed, succeeded, failed, current_anime }`). |

### 1.3 Disc Planner
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/plan/compute` | Input: `{ selected_season_ids: string[], discs: ("CD"|"DVD"|"BD")[], lock_franchise_order?: boolean, forced_breaks?: string[] }`. Output: full `BurnPlan` including per-disc segments, `size_remaining_bytes`, `overflow_bytes`, `rest_of_library_bytes`, and `unselected_fitting_suggestions`. |
| `POST` | `/api/plan/suggest-combos` | Input: `{ selected_season_ids: string[] }`. Output: top 3 recommended single-layer disc combinations (e.g., `1 DVD + 1 CD`, `2 DVD`, `1 BD`) ranked by fill efficiency and disc count. |

### 1.4 Disc Cover Preview & Color Extraction
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/covers/default` | Input: `PlannedDisc` (or `plan_id` + `disc_index`). Output: default `CoverConfig` (`DL_001` or `DL_007`, positions, auto-generated label text, and logo-extracted fill/outline colors + 5 logo swatches per side). |
| `GET` | `/api/covers/colors/{franchise_id}` | Extracts and returns `{ fill_rgba, outline_rgba, swatches: rgba[] }` from the franchise's PNG logo. |

### 1.5 Export & Downloads
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/export/dxp` | Generates `.dxp` file(s) for the current `BurnPlan`, saves to `/exports/<job_name>/`, and returns file metadata + download URL. |
| `POST` | `/api/export/etdx` | Generates `.etdx` file(s) from the user's finalized `CoverConfig[]`, saves to `/exports/<job_name>/`, and returns file metadata + download URL. |
| `POST` | `/api/export/bundle` | Generates all `.dxp` + `.etdx` files for the plan into `/exports/<job_name>/` AND streams a single downloadable `.zip` bundle to the browser. |
| `GET` | `/api/export/download/{job_id}/{filename}` | Downloads an individual generated `.dxp` or `.etdx` file. |

### 1.6 Settings & Persistence
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/settings` | Returns current settings (`windows_host_root`, `media_capacities`, `safety_margin_percent`, `flatten_release_subfolders`, `default_font`, `save_fetched_art_to_cd_folder`, plus masked flags showing whether `fanart_tv_api_key` / `tmdb_api_key` are configured). |
| `PUT` | `/api/settings` | Updates and persists settings and API keys to `/config/app.db` (SQLite). |

---

## 2. Web UI Layout & User Experience

Design a clean, dark-mode-first desktop workspace (Tailwind CSS) optimized for rapid batch selection and visual disc verification.

### 2.1 Persistent Top Capacity Header (`TopCapacityBar.tsx`)
Always visible at the top of the screen while the user selects anime:
- **Selected Size vs. Disc Capacity**: Segmented color-coded progress bar showing each disc in the current combo (`Disc 1 [DVD]: 4.18 / 4.30 GiB`, `Disc 2 [CD]: 0.51 / 0.67 GiB`).
- **Four Prominent Live Readout Pills**:
  1. **Selected**: e.g. `4.69 GiB`
  2. **Total Capacity**: e.g. `4.97 GiB` (`1 DVD + 1 CD`)
  3. **Size Remaining**: e.g. `284 MiB left` (turns red `+142 MiB overflow` if selection exceeds chosen discs)
  4. **Rest of Library**: e.g. `82.4 GiB unselected` (remaining collection not yet in this burn batch)
- **Quick Actions**: `Rescan Library`, `Fetch Missing Art` (with live progress indicator when running), `Settings`, and primary CTA `Export .dxp & .etdx`.

### 2.2 Main 2-Column Workspace

#### Left Column (~42% width): Anime Library Selector (`LibrarySidebar.tsx`)
- **Search & Filter Bar**:
  - Instant search matching both `primary_title` and `alternate_title`.
  - Filter chips: `All`, `Has Art`, `Missing Art`, `Fits Remaining Space` (highlights anime whose size `<= size_remaining_bytes`).
  - Bucket filter (`All`, `Anime_1`, `Anime_2`).
- **Franchise Accordion List**:
  - Each franchise row shows:
    - Checkbox (selects/deselects all non-empty seasons in that franchise).
    - Thumbnail preview (from local `cd/` or fetched cache) + `primary_title` (with `alternate_title` as subtle subtitle).
    - Total size (`e.g. 6.42 GiB`), season count, episode count, and clickable `Art OK` / `Fetch Art` badge (clicking `Fetch Art` opens `ArtworkPickerModal`!).
    - **Fits badge**: Green `Fits!` pill if unselected and `total_size_bytes <= last_disc_remaining_bytes`.
  - Expanding a franchise reveals individual seasons (`Season 1`, `Season 2`, `OVA`, `Movie`) with individual checkboxes, episode counts, exact sizes, and missing-episode warnings.
  - Empty folders appear greyed-out and disabled with an `Empty` tag.

#### Right Column (~58% width): Tabbed Planning & Cover Studio

**Tab 1: Disc Plan & Distribution (`DiscComboBuilder.tsx` + `DiscPlanView.tsx`)**
- **Disc Combo Selector**:
  - One-click presets: `1 DVD`, `2 DVD`, `3 DVD`, `1 DVD + 1 CD`, `2 DVD + 1 CD`, `1 BD`, `2 BD`.
  - Custom disc strip: `[+ CD] [+ DVD] [+ BD]` buttons and removable disc chips (strictly single-layer only).
  - **Auto-Suggest** strip: Shows up to 3 recommended combos for the current selection with fill percentages.
- **Per-Disc Breakdown Cards**:
  - One card per disc (`Disc 1 — DVD-R`, `Disc 2 — CD-R`, etc.) with individual fill bar (`Used / Usable` and `Remaining`), ordered Franchise/Season segments with exact episode cutoff ranges, expandable episode lists verifying natural order, overflow alert with 1-click `+ Add CD` / `+ Add DVD`, and drag-to-reorder toggle.

**Tab 2: Disc Cover Studio (`CoverEditorCanvas.tsx`)**
- Disc selector strip (`Disc 1`, `Disc 2`, ...) matching the active plan.
- **Interactive Circular Disc Canvas**:
  - Renders `1701×1701` Epson workspace scaled to `520×520 px` with circular 120mm outer mask, translucent 43mm center spindle keep-out ring, and `DL_007` split guide.
  - Drag/scale any background image, PNG logo, or text box in real time.
- **Right Inspector Controls**:
  - Template selector (`DL_001` Single / `DL_007` Dual Split / Multi-Collage) + `Swap Left / Right` (auto-resyncs side-aware text colors!).
  - `Fetch / Change Artwork` button per anime slot (opens `ArtworkPickerModal`) + manual drag-and-drop image upload.
  - Extra Text Editor: auto-computed range (`1.1 - 2.8`, `2.9 - 2.12`, `Special`), side assignment (`Left` / `Right`), 5 clickable logo-extracted color swatches, plus manual Fill, Outline, Font (`Pristina`), Size, Bold, and Outline controls.

**Artwork Picker Modal (`ArtworkPickerModal.tsx`)**
- Header showing `primary_title`, `alternate_title`, and resolved `AniList / TVDB / TMDB` IDs, with a manual search/ID override bar.
- Two visual grids: **Posters (`.jpg`)** and **ClearLogos (`.png` on checkerboard transparency preview)**, each card displaying source badge (`Fanart.tv`, `TMDB`, `AniList`), dimensions (`2000×3000`, `800×310`), language tag (`en`, `textless`), and likes/rating.
- Clicking a Poster + Logo pair and pressing `Save Artwork` downloads and immediately updates the Disc Cover Canvas and logo color extraction!

**Export Modal (`ExportModal.tsx`)**
- Job name input + preview of exact `.dxp` and `.etdx` filenames.
- `Save to /exports Folder` and `Download All as .zip`.

**Settings Drawer (`SettingsDrawer.tsx`)**
- `Windows Host Root Path` (`V:\Anime`) with live translated sample path preview.
- **Artwork API Keys**: `Fanart.tv API Key`, optional `Fanart.tv Client Key`, and `TMDB API Key` (with `Test Connection` buttons and toggle `Also save fetched artwork into anime cd/ folder`).
- Custom usable byte limits / safety margin % for `CD`, `DVD`, and `BD`.
- Toggle: `Flatten nested release subfolders in .dxp` (default ON), default Epson label font (`Pristina`).
