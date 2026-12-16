# CD Writer LX

**CD Writer LX** is a self-hosted, Dockerized **CD / Optical Disc Archiver** (supporting single-layer **CD-R**, **DVD-5**, and **BD-25** media) designed to organize large anime and media collections into ready-to-burn optical disc compilations and ready-to-print circular disc covers.

It scans your local collection, fetches missing high-resolution posters and transparent clearlogos, computes episode-safe and franchise-contiguous disc layouts with live capacity tracking, and exports native Windows **CDBurnerXP (`.dxp`)** burn projects alongside **Epson Photo+ (`.etdx`)** disc label files.

> [!NOTE]
> Run it with Docker on Windows or Linux. See [Run on Windows or Linux](#run-on-windows-or-linux). Specifications live in [`docs/`](docs/00_MASTER_PLAN.md).

---

## Features

### 1. Single-Layer Optical Media Only
- **CD-R (700 MB)** — Default usable limit: `700,000,000 B` (~667.6 MiB)
- **DVD-R / DVD+R / DVD-5 (4.7 GB)** — Default usable limit: `4,620,000,000 B` (~4.30 GiB)
- **BD-R / BD-25 (25 GB)** — Default usable limit: `24,200,000,000 B` (~22.54 GiB)
- Flexible disc combinations (`1 DVD`, `2 DVD`, `1 DVD + 1 CD`, `1 BD`, custom mixes) with configurable safety margins and an automatic **Combo Suggester** ranked by fill efficiency.

### 2. Collection Scanner & Natural Episode Sorter
- Parses folders structured as `<Primary Title> [(<Alternate Title>)] [<Season / Special / OVA / Movie>]` (defaulting to Season 1 when no suffix is present).
- Handles nested release-group directories, flags empty folders, and excludes local `cd/` artwork folders from disc payloads and byte calculations.
- Extracts natural episode numbers across mixed naming formats (`1.mkv`, `S01E01`, `1x02`, `EP.1`, `episode-11`, `OVA`, `Special`) so episodes always sort in true playback order rather than raw lexicographical order.

### 3. Episode-Safe, Franchise-Contiguous Disc Planner
- **Strict Episode Ordering:** Episodes are never reordered or skipped to squeeze smaller files forward.
- **Episode-Boundary Cutoffs Only:** Disc splits occur exclusively between complete episodes.
- **Franchise Contiguity:** Seasons of the same series remain grouped together without interleaving unrelated titles.
- **Real-Time Capacity Metrics:** Live **Selected Size**, **Total Capacity**, **Size Remaining**, **Overflow**, **Rest of Library** totals, and **Fits!** suggestions to top up remaining disc space.
- **Non-Destructive Library Safety (Hard Condition):** Never deletes, moves, renames, or overwrites anything in your anime directory. Media mounts default to read-only (`:ro`), and optional `cd/` artwork creation is strictly additive-only.

### 4. Native Windows Export Formats
- **CDBurnerXP Compilations (`.dxp`):** Generates UTF-8 (with BOM) + CRLF XML 1.0 project files matching CDBurnerXP `4.5.8.7128`, translating Docker container paths (`/media/anime/...`) to Windows host paths (`V:\Anime\...`) with optional release-subfolder flattening.
- **Epson Photo+ Disc Labels (`.etdx`):** Generates DEFLATE ZIP+JSON disc cover projects (`1701×1701` `DL` 120mm canvas, Epson Photo+ `4.0.4.0` format) using `DL_001` (single-title), `DL_007` (dual-title vertical split), or multi-panel collages.
  - **Interactive HTML5 Canvas Editor:** Preview and adjust artwork, spindle keep-out rings, and text layers directly in the browser.
  - **Logo-Driven Side-Aware Styling:** Uses alpha-masked K-means clustering on transparent `.png` clearlogos with WCAG contrast pairing to style episode-range labels (`1.1 - 2.8`, `2.9 - 2.12`, `Season 2`, `Special`) to match the logo on the same side of the disc.

### 5. Automated Artwork Fetcher
Resolves external IDs via **AniList GraphQL** (using both primary and alternate titles) and cached **`Fribb/anime-lists`** mappings, then queries:
1. **Fanart.tv API v3** (primary) — `1000×1426` posters & `800×310` transparent PNG clearlogos.
2. **TMDB API v3** (fallback) — high-resolution textless/localized posters & PNG logos.
3. **AniList GraphQL** (zero-key fallback) — portrait cover artwork out of the box.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Backend API** | Python 3.12, FastAPI, Pydantic v2, Uvicorn, `httpx`, SQLite |
| **Image & Color Processing** | Pillow (`PIL`), NumPy |
| **Frontend UI** | React 18, TypeScript, Vite, Tailwind CSS, Lucide Icons, HTML5 `<canvas>` |
| **Deployment** | Multi-stage Docker (`node:20-alpine` → `python:3.12-slim`). The container listens on `8080`; Compose publishes it on host port `12131`. |

---

## Architecture & Specification Docs

The complete engineering plan is organized under [`docs/`](docs/00_MASTER_PLAN.md):

| Document | Scope |
| :--- | :--- |
| [`00_MASTER_PLAN.md`](docs/00_MASTER_PLAN.md) | System architecture, tech stack, repository layout, core invariants, and phase roadmap. |
| [`01_SCANNER_AND_DATA_MODEL.md`](docs/01_SCANNER_AND_DATA_MODEL.md) | Filesystem scanner, folder naming parser, franchise grouping, natural episode sorter, and data models. |
| [`02_DISC_PLANNER_ENGINE.md`](docs/02_DISC_PLANNER_ENGINE.md) | Single-layer media capacities, selection metrics, combo suggestions, and contiguous episode-safe packing. |
| [`03_CDBURNERXP_DXP_SPEC.md`](docs/03_CDBURNERXP_DXP_SPEC.md) | Reverse-engineered CDBurnerXP `.dxp` XML schema (UTF-8 BOM, CRLF) and Windows path translation. |
| [`04_EPSON_ETDX_COVER_SPEC.md`](docs/04_EPSON_ETDX_COVER_SPEC.md) | Reverse-engineered Epson Photo+ `.etdx` ZIP+JSON schema (`DL_001`, `DL_007`), K-means color extraction, and label rules. |
| [`05_UI_AND_API_SPEC.md`](docs/05_UI_AND_API_SPEC.md) | FastAPI REST endpoints, React workspace views, Cover Studio canvas, Artwork Picker, and Settings drawer. |
| [`06_DOCKER_AND_BUILD_TASKS.md`](docs/06_DOCKER_AND_BUILD_TASKS.md) | Multi-stage Dockerfile, `docker-compose.yml`, ordered build milestones, and verification tests. |
| [`07_ARTWORK_FETCHER_SPEC.md`](docs/07_ARTWORK_FETCHER_SPEC.md) | AniList + Fribb ID mapping, Fanart.tv v3, TMDB fallback, caching, and bulk-fetch queue. |

---

## Repository Structure

```text
CD Writer LX/
├── Dockerfile
├── docker-compose.yml              # Local source build (Windows or Linux)
├── docker-compose.casaos.yml       # Pre-built image for CasaOS
├── .env.example
├── docs/                           # Architecture & specification documents (00–07)
├── backend/                        # FastAPI service, scanner, planner, .dxp/.etdx generators & tests
└── frontend/                       # React + TypeScript + Vite + Tailwind web UI
```

---

## Run on Windows or Linux

You need [Docker Desktop](https://docs.docker.com/desktop/) on Windows, or Docker Engine with the Compose plugin on Linux (`docker compose`, the space form). Open a terminal in this repository.

Copy the example env file once, then set the two path variables:

| Variable | What it is |
| :--- | :--- |
| `ANIME_HOST_DIR` | Folder on **this** machine that Docker mounts as `/media/anime`. Use forward slashes. |
| `WINDOWS_HOST_ROOT` | Path **CDBurnerXP on Windows** should see for that same library. Use backslashes. On a Linux server this is still a Windows drive or UNC path, because `.dxp` files are opened on Windows. |

Optional artwork keys (`FANART_TV_API_KEY`, `FANART_TV_CLIENT_KEY`, `TMDB_API_KEY`) can stay blank. AniList works without a key, and keys can also be set later in the Web UI Settings drawer.

### Windows (PowerShell)

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

```text
ANIME_HOST_DIR=L:/Anime/Anime_1
WINDOWS_HOST_ROOT=L:\Anime\Anime_1
```

Start it (Docker Desktop must be running):

```powershell
docker compose up -d --build
```

Open **http://localhost:12131**.

`L:` in the examples matches the default in `docker-compose.yml`. Point both variables at whatever drive actually holds the collection. If that library is a mapped network drive, Docker Desktop has to be allowed to see it (Settings → Resources → File sharing).

### Linux

```bash
cp .env.example .env
```

Edit `.env`. `ANIME_HOST_DIR` is a path on the Linux host. `WINDOWS_HOST_ROOT` is the path the Windows PC uses for those same files (mapped drive or UNC):

```text
ANIME_HOST_DIR=/sg1/Share1sg/Anime/Anime_1
WINDOWS_HOST_ROOT=L:\Anime\Anime_1
```

```bash
docker compose up -d --build
```

Open **http://localhost:12131** (or `http://<server-ip>:12131` from another machine).

### Useful commands (both)

```bash
docker compose logs -f
docker compose down
```

Generated `.dxp` and `.etdx` files land in `./exports` unless you set `EXPORTS_HOST_DIR`. Settings and the SQLite database stay in `./config`.

---

## CasaOS Quick Install (GitHub Container Registry)

Every push to `main` triggers [`.github/workflows/docker-publish.yml`](.github/workflows/docker-publish.yml), which runs backend tests + frontend build, smoke-tests the container, and publishes a multi-arch (`linux/amd64`, `linux/arm64`) image to `ghcr.io/alexlx4773h/cd-writer-lx:latest`.

1. **Optional repository API key secrets:** If you set `FANART_TV_API_KEY`, `FANART_TV_CLIENT_KEY`, and/or `TMDB_API_KEY` under GitHub **Settings → Secrets and variables → Actions → Repository secrets**, the workflow bakes them in as build-time defaults (used whenever CasaOS leaves those env fields blank, and overridden if you set non-empty values in CasaOS or the Web UI Settings drawer).
   > **Security warning:** Any API keys baked into the Docker image can be read by anyone who pulls that image. Keep the `cd-writer-lx` GHCR package **Private** (GHCR's default, pulling via `docker login ghcr.io` on your CasaOS host) if you set repo secrets; if you switch the GHCR package to **Public**, leave repo secrets unset and configure keys at runtime in CasaOS or the Web UI instead.
2. **Package visibility / auth:** New GHCR packages default to **Private**. Either run `docker login ghcr.io -u AlexLX4773H` (with a `read:packages` token) on your CasaOS host once, or—only if no secrets are baked in—change the package visibility to **Public** under GitHub **Packages** → `cd-writer-lx` → **Package settings**.
3. **Import into CasaOS:** Open CasaOS Web UI → **App Store** → **Custom Install** → **Import**, paste [`docker-compose.casaos.yml`](docker-compose.casaos.yml) (configured with `pull_policy: always`), adjust volume/Windows paths if needed, and click **Install**.
4. **Local source builds:** Follow [Run on Windows or Linux](#run-on-windows-or-linux) (`docker compose up -d --build`).

---

## License

Licensed under the **Apache License, Version 2.0**. See [`LICENSE`](LICENSE) for the full license text.
