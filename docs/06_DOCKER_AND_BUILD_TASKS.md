# 06 — Docker Packaging, Verification Suite & Antigravity Build Tasks

## 1. Docker Architecture

Single container running FastAPI + Uvicorn serving both the REST API and the pre-built React Vite static bundle on port `8080`. Compatible with **Ubuntu 24.04 LTS / CasaOS** and **Windows Docker Desktop**.

### 1.1 Multi-Stage `Dockerfile`

```dockerfile
# Stage 1: Build React Frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python Backend Runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ANIME_CONTAINER_ROOT=/media/anime \
    WINDOWS_HOST_ROOT=V:\\Anime \
    EXPORT_CONTAINER_ROOT=/exports \
    CONFIG_CONTAINER_ROOT=/config

RUN apt-get update && apt-get install -y --no-install-recommends \
    libjpeg62-turbo zlib1g && \
    rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY --from=frontend-builder /app/frontend/dist ./static

RUN mkdir -p /media/anime /exports /config
EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
```

### 1.2 `docker-compose.yml`

```yaml
services:
  anime-disc-archiver:
    build: .
    container_name: anime-disc-archiver
    restart: unless-stopped
    ports:
      - "8080:8080"
    environment:
      - TZ=Asia/Kolkata
      - ANIME_CONTAINER_ROOT=/media/anime
      - WINDOWS_HOST_ROOT=V:\Anime
      - EXPORT_CONTAINER_ROOT=/exports
      - CONFIG_CONTAINER_ROOT=/config
      - FANART_TV_API_KEY=${FANART_TV_API_KEY:-}
      - FANART_TV_CLIENT_KEY=${FANART_TV_CLIENT_KEY:-}
      - TMDB_API_KEY=${TMDB_API_KEY:-}
    volumes:
      # Mount your anime collection read-only (change to :rw only if enabling cd/ write-back)
      - ${ANIME_HOST_DIR:-./sample_anime}:/media/anime:ro
      # Mount output folder for generated .dxp and .etdx files
      - ${EXPORTS_HOST_DIR:-./exports}:/exports
      # Persistent settings, SQLite DB, scan cache, and fetched/custom artwork
      - ${CONFIG_HOST_DIR:-./config}:/config
```

> **NTFS / CasaOS & Non-Destructive Hard Condition**: Because `/media/anime` is mounted `:ro` by default, the app never attempts to write POSIX permissions or metadata back to external NTFS drives. **Hard Condition**: The app must NEVER delete, move, rename, or overwrite any existing file or folder inside the anime directory (`/media/anime`). All generated `.dxp`/`.etdx` files and fetched artwork go strictly to `/exports` and `/config`; even if `/media/anime` is explicitly mounted `:rw` and `cd/` write-back is enabled, only creating `cd/` and adding non-existing new files is permitted (never removing, moving, or overwriting anything).

---

## 2. Ordered Build Milestones for Antigravity (Gemini Hydrogen)

Execute these milestones strictly in order. Do not advance to the next milestone until all acceptance criteria and unit tests for the current milestone pass.

### Milestone 1: Project Scaffolding & Core Models
- Create repository structure from `00_MASTER_PLAN.md`.
- Initialize `backend/requirements.txt` (`fastapi`, `uvicorn[standard]`, `pydantic`, `pillow`, `numpy`, `python-multipart`, `httpx`, `pytest`, `pytest-asyncio`).
- Implement `app/config.py`, SQLite store (`app/db/store.py`), and Pydantic models in `app/models/library.py`, `planner.py`, `cover.py`.
- **Acceptance**: `pytest` runs cleanly; models serialize/deserialize without errors.

### Milestone 2: Folder Parser, Episode Parser & Directory Scanner (`01_SCANNER_AND_DATA_MODEL.md`)
- Implement `app/services/episode_parser.py` and `app/services/scanner.py` including the explicit `<Primary Title> (<Alternate Title>) [Season N | OVA | Special | Movie]` parser (defaulting to Season 1 when no suffix is present).
- Write `backend/tests/test_episode_parser.py` covering **every** edge case from `anime.txt`:
  - `Nourin` (`1.mkv`..`12.mkv`)
  - `My Friend's Little Sister` (`4.mp4` + `01..12.mkv`)
  - `From Old Country Bumpkin S2` (mixed `[Erai-raws]`, `[Judas]`, `ToonsHub`, `Katainaka`)
  - `The Insipid Prince's...` (5 mixed naming styles)
  - `Youjo Senki` (`S01E01` + `1x02`)
  - `Tomo-chan` (`EP.1.v0...` + `episode-11.mp4`)
  - `One Punch Man S3` (`S03E12` + `S3 - 01`)
  - `Eromanga Sensei` / `Inu x Boku` / `Mangaka-san` (OVAs & Specials sorted after regular episodes)
- Write `backend/tests/test_scanner.py` using `tmp_path` fixtures testing folder title/alternate-title/season extraction, nested release folders, `cd/` exclusion, empty folders, and franchise multi-season grouping.
- **Acceptance**: 100% of parser and scanner unit tests pass; `cd/` folders are excluded from media byte totals.

### Milestone 3: Disc Planner Engine (`02_DISC_PLANNER_ENGINE.md`)
- Implement `app/services/planner.py` with single-layer capacities (`CD`, `DVD`, `BD`), combo suggester, contiguous franchise ordering, episode-boundary cutting, and live size-remaining / rest-of-library calculations.
- Write `backend/tests/test_planner.py` verifying:
  - Episodes are never reordered or skipped.
  - Cutoffs happen strictly after complete episodes.
  - Seasons of the same franchise are never interleaved with another anime.
  - `1 DVD + 1 CD`, `2 DVD`, `1 BD`, and overflow scenarios compute exact byte totals.
  - `rest_of_library_bytes` and `unselected_fitting_suggestions` are accurate.
- **Acceptance**: All planner tests pass.

### Milestone 4: CDBurnerXP `.dxp` Generator (`03_CDBURNERXP_DXP_SPEC.md`)
- Implement `app/services/dxp_generator.py`.
- Write `backend/tests/test_dxp_generator.py` asserting UTF-8 BOM, CRLF line endings, exact XML prolog/DOCTYPE/stylesheet, `V:\Anime\...` Windows path translation, XML entity escaping, and strict episode order.
- **Acceptance**: Generated `.dxp` matches the user's sample schema byte-for-byte in structure and validates cleanly.

### Milestone 5: Logo Color Extractor & Epson `.etdx` Generator (`04_EPSON_ETDX_COVER_SPEC.md`)
- Implement `app/services/color_extractor.py` (alpha-masked K-means + WCAG contrast pairing) and `app/services/etdx_generator.py` (`DL_001` and `DL_007` ZIP+JSON builders with dynamic scaling for both Fanart.tv and high-res TMDB posters).
- Write `backend/tests/test_color_extractor.py` and `backend/tests/test_etdx_generator.py`.
- **Acceptance**: All `.etdx` archives open as valid ZIPs with valid JSON matching Epson Photo+ 4.0.4.0 schemas and side-aware `messages[]` colors.

### Milestone 6: Automated Artwork Fetcher (`07_ARTWORK_FETCHER_SPEC.md`)
- Implement `app/services/artwork_fetcher.py`:
  - AniList GraphQL search using `primary_title` + `alternate_title` fallback.
  - Cached `Fribb/anime-lists` (`anime-list-full.json`) ID cross-mapper (`anilist_id` / `mal_id` -> `tvdb_id` / `tmdb_id`).
  - Fanart.tv v3 client (primary) + TMDB Images v3 client (high-res fallback) + AniList zero-key poster fallback.
  - Rate-limited bulk-fetch background job + safe `/config/artwork/` storage (and optional `cd/` write-back).
- Write `backend/tests/test_artwork_fetcher.py` using mocked `httpx` responses verifying provider waterfall, ranking (textless posters, English transparent PNG logos), and fallback when API keys are omitted.
- **Acceptance**: All mocked artwork fetcher tests pass; graceful zero-key operation verified.

### Milestone 7: FastAPI Routers & React Frontend (`05_UI_AND_API_SPEC.md`)
- Implement all FastAPI routers (`library`, `artwork`, `planner`, `covers`, `exports`, `settings`) and mount static SPA in `app/main.py`.
- Scaffold Vite + React + TypeScript + Tailwind in `frontend/`.
- Build `TopCapacityBar`, `LibrarySidebar`, `DiscComboBuilder`, `DiscPlanView`, `CoverEditorCanvas`, `ArtworkPickerModal`, `ExportModal`, and `SettingsDrawer`.
- **Acceptance**: `npm run build` succeeds with zero TypeScript errors; API integration tests pass via `FastAPI TestClient`.

### Milestone 8: Docker Build & End-to-End Smoke Test
- Add `Dockerfile`, `docker-compose.yml`, `.env.example`, and `README.md`.
- Run `docker build -t anime-disc-archiver .` and start container against a sample folder tree.
- Verify:
  1. UI loads at `http://localhost:8080`.
  2. Library scans and displays franchises with parsed primary/alternate titles, sizes, and thumbnails.
  3. Artwork Picker resolves IDs and fetches/saves posters & logos cleanly.
  4. Selecting anime updates `Size Remaining` and `Rest of Library` live.
  5. Exporting produces valid `.dxp` and `.etdx` files in `/exports` and downloads a `.zip` bundle.

---

## 3. Windows / Antigravity Development Notes

- If running Antigravity on Windows against mapped network drives (`V:\`), use Command Prompt (`cmd`) or disable PowerShell terminal sandboxing if PowerShell throws `InitializeDefaultDrives` errors.
- During local dev outside Docker, run backend (`uvicorn app.main:app --reload --port 8000`) and Vite frontend (`npm run dev` with `/api` proxy to `localhost:8000`) concurrently.