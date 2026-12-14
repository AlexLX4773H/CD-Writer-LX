# Anime Disc Archiver — Master Architecture & Implementation Plan

## 1. Project Overview

**Anime Disc Archiver** is a self-hosted, Dockerized web application with an interactive UI that scans a local anime collection, automatically fetches missing high-resolution posters and transparent logos (via **Fanart.tv**, **TMDB**, and **AniList**), lets the user select anime and target single-layer optical media combinations, computes episode-safe disc distributions, and exports two native Windows-ready project formats:

1. **CDBurnerXP Compilation Files (`.dxp`)** — One file per disc, storing the exact folder and episode file distribution with Windows host paths so discs can be burned immediately.
2. **Epson Photo+ Disc Label Files (`.etdx`)** — One file per disc, generating ready-to-print circular disc covers (`DL_001` single-anime and `DL_007` dual-anime split layouts) using local `cd/` or fetched artwork, with automatic episode-range text styled using colors extracted from the matching anime's PNG logo.

This plan suite is structured for autonomous implementation in **Antigravity (Gemini Hydrogen)**. Each numbered specification document is self-contained and defines exact schemas, algorithms, edge cases, and acceptance criteria.

---

## 2. Plan Document Index

| File | Scope |
| :--- | :--- |
| `00_MASTER_PLAN.md` | System architecture, tech stack, repository layout, core invariants, and phase roadmap. |
| `01_SCANNER_AND_DATA_MODEL.md` | Filesystem scanner, folder naming parser (`Title (Alt Title) [Season/OVA/Special]`), franchise grouping, natural episode parser/sorter, and Pydantic/TypeScript schemas. |
| `02_DISC_PLANNER_ENGINE.md` | Single-layer media capacities (CD, DVD-5, BD-25), user-driven selection math, size-remaining/rest-of-size tracking, and episode-safe packing engine. |
| `03_CDBURNERXP_DXP_SPEC.md` | Reverse-engineered CDBurnerXP 4.5.8 `.dxp` XML schema (UTF-8 BOM, CRLF), container-to-Windows path translation, and test fixtures. |
| `04_EPSON_ETDX_COVER_SPEC.md` | Reverse-engineered Epson Photo+ 4.0.4 `.etdx` ZIP+JSON schema (`DL_001`, `DL_007`), coordinate system, logo color extraction, and side-aware text styling. |
| `05_UI_AND_API_SPEC.md` | FastAPI REST endpoints, React/Tailwind UI views, real-time capacity meters, Artwork Picker modal, and interactive circular disc cover editor. |
| `06_DOCKER_AND_BUILD_TASKS.md` | Multi-stage Dockerfile, `docker-compose.yml`, ordered Antigravity implementation milestones, and verification test suite. |
| `07_ARTWORK_FETCHER_SPEC.md` | Automated Poster (`.jpg`) & ClearLogo (`.png`) fetcher using AniList + Fribb ID mapping -> Fanart.tv v3 primary -> TMDB Images high-res fallback -> AniList zero-key fallback. |

---

## 3. Core Non-Negotiable Requirements & Invariants

Every component must uphold these nine invariants:

1. **Single-Layer Optical Media Only**: Support **CD-R (700 MB)**, **DVD-R / DVD+R (DVD-5, 4.7 GB)**, and **BD-R (BD-25, 25 GB)** exclusively. Never include Dual-Layer (DVD-9, BD-50) presets.
2. **User-Driven Anime Selection**: The user selects which anime/seasons to include in a burn job. The UI continuously displays **Size Selected**, **Disc Capacity**, **Size Remaining** (free space on chosen discs), and **Rest of Size** (unselected library total and remaining unallocated size of any partially split franchise/season).
3. **Flexible Disc Combinations**: Support any user-selected disc combo: `1 DVD`, `2 DVD`, `3 DVD`, `1 DVD + 1 CD`, `1 BD`, `2 BD`, or custom mixes of CD/DVD/BD, plus an optional "Recommend Disc Combo" helper for the current selection.
4. **Structured Folder Naming Convention**: Parse every folder as `<Primary Title> (<Alternate Title>) [Season N | Special | OVA | Movie | <Subtitle>]`. The alternate title in parentheses is optional; if nothing appears at the end, the folder is **Season 1**.
5. **Strict Episode Ordering**: Never reorder episodes within a season or across discs. Files must be sorted by parsed episode number (not raw lexicographical filename sort).
6. **Episode-Boundary Cutoffs Only**: A disc boundary may only occur *after* a complete episode. Never split an episode file and never skip a large episode to pull a later smaller episode forward onto an earlier disc.
7. **Franchise & Season Contiguity**: Never interleave a different anime between seasons of the same anime (e.g., keep `Mairimashita! Iruma-kun` S1 -> S2 -> S3 -> S4 contiguous), even if inserting another anime would pack space more tightly. Keep seasons intact on a single disc whenever they fit.
8. **Logo-Driven, Side-Aware Cover Text & Auto Artwork**: Automatically fetch missing posters/logos from Fanart.tv (API key supplied later) or free equivalent sources (TMDB / AniList). When extra text is written on `.etdx` covers (`1.1 - 2.8`, `2.9 - 2.12`, `Season 2`, `Special`), extract fill and outline colors from that anime's `.png` logo—and on 2-anime covers (`DL_007`), pick the color from the logo on the **same side** where the text is placed.
9. **Non-Destructive Anime Directory Guarantee (HARD CONDITION)**: Never modify, overwrite, rename, move, or delete any existing file or folder inside the anime library directory (`ANIME_CONTAINER_ROOT`). By default `/media/anime` is mounted read-only (`:ro`). Even if mounted read-write (`:rw`) for optional `cd/` artwork creation, the application may **only** create a missing `cd/` directory and write new non-existing artwork files—never deleting, moving, renaming, overwriting, or altering permissions on anything already present.

---

## 4. Recommended Tech Stack

| Layer | Technology | Rationale |
| :--- | :--- | :--- |
| **Backend API** | Python 3.12 + FastAPI + Pydantic v2 + Uvicorn | Best ecosystem for filesystem scanning, async HTTP artwork fetching (`httpx`), Pillow/NumPy image color clustering, and XML/ZIP generation. |
| **Image & Color Processing** | Pillow (`PIL`) + NumPy | Fast transparent-PNG alpha masking, K-means dominant color extraction, WCAG contrast pairing, and thumbnail generation. |
| **Artwork & Metadata APIs** | `httpx` + Fanart.tv v3 + TMDB v3 + AniList GraphQL + `Fribb/anime-lists` | High-resolution posters & transparent clearlogos with free ID cross-mapping and graceful fallbacks. |
| **Persistence** | SQLite (in `/config/app.db`) | Stores scan cache, resolved TVDB/TMDB/AniList IDs, settings, API keys, and custom cover overrides across container restarts. |
| **Frontend UI** | React 18 + TypeScript + Vite + Tailwind CSS + Lucide Icons | Fast, responsive single-page app served statically by FastAPI in production (single container, single port). |
| **Disc Cover Preview** | HTML5 `<canvas>` | Accurate 1:1 visual preview of Epson `1701x1701` coordinate space with circular outer edge and center spindle hole mask, plus drag-to-adjust. |
| **Containerization** | Single multi-stage Docker image (`node:20-alpine` -> `python:3.12-slim`) | Simple deployment on Ubuntu/CasaOS or Windows Docker Desktop; single port (`8080`), read-only media mount (`/media/anime:ro`), read-write `/exports` & `/config`. |

---

## 5. Repository Structure

```text
anime-disc-archiver/
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── README.md
├── backend/
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                 # FastAPI entrypoint + static SPA mount
│   │   ├── config.py               # Env vars, media capacities, path mapping, API keys
│   │   ├── models/
│   │   │   ├── library.py          # AnimeFranchise, Season, Episode, Artwork, ExternalIds
│   │   │   ├── planner.py          # DiscSpec, BurnPlan, DiscAssignment
│   │   │   └── cover.py            # CoverConfig, TextLayer, ColorPair
│   │   ├── services/
│   │   │   ├── scanner.py          # Recursive directory & folder-name parser
│   │   │   ├── episode_parser.py   # Natural episode & season extractor
│   │   │   ├── artwork_fetcher.py  # AniList + Fribb ID map + Fanart.tv + TMDB fetcher
│   │   │   ├── planner.py          # Contiguous episode-safe disc packer
│   │   │   ├── dxp_generator.py    # CDBurnerXP XML builder
│   │   │   ├── etdx_generator.py   # Epson Photo+ ZIP/JSON builder
│   │   │   └── color_extractor.py  # PNG logo K-means color & contrast picker
│   │   ├── routers/
│   │   │   ├── library.py          # /api/library/*
│   │   │   ├── artwork.py          # /api/artwork/*
│   │   │   ├── planner.py          # /api/plan/*
│   │   │   ├── covers.py           # /api/covers/*
│   │   │   ├── exports.py          # /api/export/*
│   │   │   └── settings.py         # /api/settings/*
│   │   └── db/
│   │       └── store.py            # SQLite persistence for settings, IDs, cache
│   └── tests/
│       ├── test_episode_parser.py
│       ├── test_scanner.py
│       ├── test_artwork_fetcher.py
│       ├── test_planner.py
│       ├── test_dxp_generator.py
│       ├── test_etdx_generator.py
│       └── test_color_extractor.py
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tsconfig.json
    ├── index.html
    └── src/
        ├── main.tsx
        ├── App.tsx
        ├── api/client.ts
        ├── types/index.ts
        ├── store/useAppStore.ts
        ├── components/
        │   ├── TopCapacityBar.tsx
        │   ├── LibrarySidebar.tsx
        │   ├── DiscComboBuilder.tsx
        │   ├── DiscPlanView.tsx
        │   ├── CoverEditorCanvas.tsx
        │   ├── ArtworkPickerModal.tsx
        │   ├── ExportModal.tsx
        │   └── SettingsDrawer.tsx
        └── utils/format.ts
```

---

## 6. Environment & Path Mapping Architecture (Docker <-> Windows)

| Setting | Example Default | Purpose |
| :--- | :--- | :--- |
| `ANIME_CONTAINER_ROOT` | `/media/anime` | Mount point inside Docker (read-only by default). Contains `Anime_1`, `Anime_2`, etc. |
| `WINDOWS_HOST_ROOT` | `V:\Anime` | Prefix written into `.dxp` `<dir realpath>` and `<file path>` attributes. |
| `EXPORT_CONTAINER_ROOT` | `/exports` | Where generated `.dxp` and `.etdx` files (and `.zip` bundles) are saved. |
| `CONFIG_CONTAINER_ROOT` | `/config` | Persistent SQLite DB, scan cache, `anime-list-full.json`, and fetched/custom artwork. |
| `FANART_TV_API_KEY` | *(optional, set later)* | Fanart.tv v3 API key (can also be entered/updated anytime in the UI Settings drawer). |
| `FANART_TV_CLIENT_KEY` | *(optional)* | Optional Fanart.tv personal client key for faster access to newly approved art. |
| `TMDB_API_KEY` | *(optional)* | Free TMDB v3 API key for high-res fallback posters/logos and new-season ID lookup. |

---

## 7. High-Level Implementation Phases

1. **Phase 1 — Core Backend & Scanner (`01_SCANNER_AND_DATA_MODEL.md`)**: Structured folder-name parser (`Title (Alt Title) [Season/OVA/Special]`), natural episode parser/sorter, directory walker, franchise grouper, and unit tests.
2. **Phase 2 — Disc Planner Engine (`02_DISC_PLANNER_ENGINE.md`)**: Single-layer capacity math, contiguous episode-boundary packing, size-remaining/rest-of-size calculator, and combo recommender.
3. **Phase 3 — File Generators (`03_CDBURNERXP_DXP_SPEC.md` & `04_EPSON_ETDX_COVER_SPEC.md`)**: `.dxp` XML serializer, PNG logo color extractor, and `.etdx` ZIP/JSON packager (`DL_001` & `DL_007`).
4. **Phase 4 — Artwork Fetcher (`07_ARTWORK_FETCHER_SPEC.md`)**: AniList GraphQL + `Fribb/anime-lists` ID mapper + Fanart.tv v3 + TMDB Images fallback + bulk fetch queue.
5. **Phase 5 — REST API & React UI (`05_UI_AND_API_SPEC.md`)**: FastAPI endpoints, interactive anime selector with real-time capacity meters, Artwork Picker modal, disc split viewer, and HTML5 Canvas circular cover editor.
6. **Phase 6 — Docker Packaging & End-to-End Verification (`06_DOCKER_AND_BUILD_TASKS.md`)**: Multi-stage Docker build, `docker-compose.yml`, and full verification suite.
