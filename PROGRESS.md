# CD Writer LX — Implementation Progress Tracker

> **Purpose:** Persistent handoff and milestone tracker so work can resume seamlessly across sessions, quota resets, or different agents without repeating completed work or losing requirements.

---

## Hard Conditions & Non-Negotiable Invariants

1. **NON-DESTRUCTIVE ANIME DIRECTORY (HARD CONDITION):**
   - **NEVER delete, move, rename, or overwrite any existing file or folder inside the anime library directory (`ANIME_CONTAINER_ROOT`).**
   - Default Docker mount is read-only (`/media/anime:ro`).
   - Scanner (`scanner.py`) must remain 100% read-only.
   - Even when `save_fetched_art_to_cd_folder` is enabled and `/media/anime` is mounted `:rw`, the app may **only** create a missing `cd/` folder and write **new non-existing** artwork files (never overwriting, deleting, moving, renaming, or calling `chmod`/`chown` on anything).
2. **Single-Layer Optical Media Only:** `CD` (700 MB / `700,000,000 B`), `DVD` (DVD-5 4.7 GB / `4,620,000,000 B`), `BD` (BD-25 25 GB / `24,200,000,000 B`). Never add DVD-9 / BD-50 presets.
3. **Structured Folder Naming:** `<Primary Title> [(<Alternate Title>)] [<Season N | Special | OVA | Movie | <Subtitle>>]` (no suffix defaults to Season 1).
4. **Strict Episode Ordering:** Natural episode sorting; never reorder episodes within a season or across discs.
5. **Episode-Boundary Cutoffs Only:** Cut strictly after complete episodes; never split or skip episodes.
6. **Franchise & Season Contiguity:** Never interleave a different anime between seasons of the same franchise.
7. **`.dxp` & `.etdx` Format Fidelity:**
   - `.dxp`: UTF-8 with BOM (`utf-8-sig`), CRLF (`\r\n`), exact CDBurnerXP `4.5.8.7128` XML header/schema, Windows `\` paths, `cd/` excluded.
   - `.etdx`: DEFLATE ZIP + JSON matching Epson Photo+ `4.0.4.0` (`DL_001`, `DL_007`, collage), `1701×1701` center-origin space, side-aware logo color extraction + WCAG contrast outline.
8. **Blank API Keys by Default:** `.env` exists locally (gitignored) with blank API keys; app must work cleanly even with zero keys configured (using AniList zero-key fallback and local `cd/` art).

---

## Milestone Checklist

### Milestone 0 — Repo Setup & Hard Rule Updates
- [x] `README.md`, `.gitignore` (`samples_of_files/` excluded), `LICENSE` (Apache 2.0)
- [x] Initial Git commit on `main` (`84bf776`)
- [x] Updated `docs/00_MASTER_PLAN.md`, `01`, `06`, `07`, and `README.md` with Non-Destructive Anime Directory hard condition
- [x] `.env` (blank API keys, gitignored) & `.env.example`
- [x] `PROGRESS.md` created

### Milestone 1 — Backend Scaffolding, Config, SQLite Store & Models
- [x] `backend/requirements.txt` & `backend/pyproject.toml`
- [x] `backend/app/__init__.py` & `backend/app/config.py`
- [x] `backend/app/models/library.py`, `planner.py`, `cover.py`
- [x] `backend/app/db/store.py` (SQLite persistence for settings, scan cache, external IDs, cover overrides)
- [x] `backend/tests/test_models_and_store.py` passing

### Milestone 2 — Folder Parser, Natural Episode Parser & Directory Scanner
- [x] `backend/app/services/episode_parser.py`
- [x] `backend/app/services/scanner.py`
- [x] `backend/tests/test_episode_parser.py` (all edge cases from `samples_of_files/anime.txt`)
- [x] `backend/tests/test_scanner.py` (nested folders, `cd/` exclusion, empty folders, franchise grouping, non-destructive verification)

### Milestone 3 — Disc Planner Engine
- [x] `backend/app/services/planner.py`
- [x] `backend/tests/test_planner.py` (episode order, episode-boundary cutoffs, franchise contiguity, single-layer combos, capacity metrics, rest-of-library, unfittable episode warning)

### Milestone 4 — CDBurnerXP `.dxp` Generator
- [x] `backend/app/services/dxp_generator.py`
- [x] `backend/tests/test_dxp_generator.py` (UTF-8 BOM, CRLF, XML prolog/DOCTYPE, Windows path translation, XML escaping, release-folder flattening, `cd/` exclusion)

### Milestone 5 — Logo Color Extractor & Epson Photo+ `.etdx` Generator
- [x] `backend/app/services/color_extractor.py`
- [x] `backend/app/services/etdx_generator.py` (`DL_001`, `DL_007`, multi-anime collage, label text rules, dynamic scaling)
- [x] `backend/tests/test_color_extractor.py` & `backend/tests/test_etdx_generator.py`

### Milestone 6 — Automated Artwork Fetcher
- [x] `backend/app/services/artwork_fetcher.py` (AniList GraphQL + `Fribb/anime-lists` cache + Fanart.tv v3 + TMDB v3 + bulk fetch queue + additive-only safe `cd/` writer)
- [x] `backend/tests/test_artwork_fetcher.py` (mocked `httpx` tests + non-destructive `cd/` safety tests)

### Milestone 7 — FastAPI Routers & React/TypeScript Frontend
- [x] FastAPI routers: `library.py`, `artwork.py`, `planner.py`, `covers.py`, `exports.py`, `settings.py`, `main.py`
- [x] API integration tests: `backend/tests/test_api.py` (26/26 backend tests passing, including SPA static serving)
- [x] Vite + React + TypeScript + Tailwind frontend in `frontend/`
  - [x] `TopCapacityBar.tsx`
  - [x] `LibrarySidebar.tsx`
  - [x] `DiscComboBuilder.tsx` & `DiscPlanView.tsx`
  - [x] `CoverEditorCanvas.tsx`
  - [x] `ArtworkPickerModal.tsx`
  - [x] `ExportModal.tsx`
  - [x] `SettingsDrawer.tsx`
- [x] `npm run build` (`tsc -b && vite build`) succeeded with zero TypeScript errors

### Milestone 8 — Docker Packaging & End-to-End Verification
- [x] `Dockerfile` & `docker-compose.yml` created (with `:ro` anime mount & blank API keys from `.env`)
- [x] Full backend `pytest` suite passing (`26 passed in 2.13s`)
- [x] Frontend production build served by FastAPI verified in `test_api.py` (`GET /` + `/api/health` + scan -> plan -> cover colors -> export `.dxp` + `.etdx` + `.zip`)
- [ ] Live Docker container build & runtime smoke test (`docker compose up --build`) — ready for user to run with Docker Desktop

---

## Current Session Log & Resume Instructions

- **Last Updated:** 2026-12-15
- **Current Status:** Milestones 1–7 and all code/packaging artifacts for Milestone 8 are implemented and verified locally (`26/26` pytest + `tsc -b && vite build`).
- **Next Exact Task (Optional / Runtime):**
  1. Supply `FANART_TV_API_KEY` / `TMDB_API_KEY` in `.env` (or later via the Web UI Settings drawer).
  2. Point `ANIME_HOST_DIR` in `.env` (or `docker-compose.yml`) to your anime collection (kept `:ro` read-only by default).
  3. Run `docker compose up --build` (or run locally via Uvicorn + Vite) and verify against your live library.
- **Verification Commands:**
  - Backend tests: `Set-Location backend; python -m pytest -v`
  - Frontend build: `Set-Location frontend; npm run build`
  - Local dev backend: `Set-Location backend; uvicorn app.main:app --reload --port 8000`
  - Local dev frontend: `Set-Location frontend; npm run dev`
  - Docker run: `docker compose up --build`
