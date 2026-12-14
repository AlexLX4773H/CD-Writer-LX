# 01 — Directory Scanner, Folder Naming Parser, Episode Sorter & Data Model Specification

## 1. Real Collection Structure & Explicit Folder Naming Convention

### 1.1 Folder Naming Convention (User-Defined Rule)
Every anime folder follows a deterministic three-part naming pattern:

```text
<Primary Title> [(<Alternate Title>)] [<Season / Special / OVA / Movie Suffix>]
```

- **Part 1 — Primary Title**: The main title before any parentheses or trailing season/special suffix (e.g., `Alderamin on the Sky`, `Dandadan`, `Youjo Senki`).
- **Part 2 — Alternate Title (Optional, in parentheses)**: The alternate/Romaji/English title enclosed in `(...)` right after the primary title (e.g., `(Nejimaki Seirei Senki Tenkyou no Alderamin)`, `(Saga of Tanya the Evil)`).
- **Part 3 — Trailing Season / Special / OVA / Movie Suffix (Optional)**:
  - `Season N` (e.g., `Season 2`, `Season 3`, `Season 4`) -> `kind = "season"`, `season_number = N`
  - `OVA` / `OAD` -> `kind = "ova"`, `season_number = 90`
  - `Special` / `Specials` -> `kind = "special"`, `season_number = 91`
  - `Movie` -> `kind = "movie"`, `season_number = 95`
  - Any trailing subtitle after `(...)` that matches a known franchise's base name (e.g., `Youjo Senki (Saga of Tanya the Evil) Operation Desert Pasta`) -> `kind = "special"`, `special_subtitle = "Operation Desert Pasta"`, `season_number = 92`
  - **Nothing at the end** -> **Defaults to Season 1** (`kind = "season"`, `season_number = 1`)!

#### Parsing Examples from `anime.txt`
| Folder Name | `primary_title` | `alternate_title` | `kind` | `season_number` |
| :--- | :--- | :--- | :--- | :--- |
| `Dandadan` | `Dandadan` | `None` | `season` | `1` |
| `Dandadan Season 2` | `Dandadan` | `None` | `season` | `2` |
| `Mairimashita! Iruma-kun (Welcome to Demon School! Iruma-kun)` | `Mairimashita! Iruma-kun` | `Welcome to Demon School! Iruma-kun` | `season` | `1` |
| `Mairimashita! Iruma-kun (Welcome to Demon School! Iruma-kun) Season 3` | `Mairimashita! Iruma-kun` | `Welcome to Demon School! Iruma-kun` | `season` | `3` |
| `One Punch Man OVA` | `One Punch Man` | `None` | `ova` | `90` |
| `Youjo Senki (Saga of Tanya the Evil) Movie` | `Youjo Senki` | `Saga of Tanya the Evil` | `movie` | `95` |
| `Youjo Senki (Saga of Tanya the Evil) Operation Desert Pasta` | `Youjo Senki` | `Saga of Tanya the Evil` | `special` | `92` |

> **Why extracting both titles matters**: Both `primary_title` and `alternate_title` are passed to the Artwork Fetcher (`07_ARTWORK_FETCHER_SPEC.md`) when resolving AniList, TMDB, and Fanart.tv IDs—dramatically improving match accuracy for long Japanese/English titles!

### 1.2 Top-Level Organization & Nested Release Subfolders
- Root contains category/bucket folders (`Anime_1`, `Anime_2`, ...), plus root-level non-media files (`anime.txt`, `a.txt`) that must be ignored.
- Some anime folders contain episodes directly; others nest episodes 1–2 levels deep inside release-group directories (`Mouse/[EUR]_MOUSE/...`, `Senryu Girl (...)/Senryu Girl S01 1080p.../`, `Don't Toy with Me, Miss Nagatoro (...)/[Judas].../`).
- Empty folders (`The 100 Girlfriends ... Season 2`, `Language Options/`) -> flag as `is_empty: true` and exclude from selectable burn items.

### 1.3 Artwork Subfolder (`cd/`)
Many anime folders include a `cd/` subfolder containing Fanart.tv assets:
- One `.jpg` / `.jpeg` file -> **Disc Background Poster** (typically `1000×1426` RGB JPEG).
- One `.png` file -> **Transparent ClearLogo** (typically `800×310` RGBA PNG).
- **CRITICAL**: The `cd/` folder and all image files inside it must **NEVER** be included in the episode byte size or written into `.dxp` burn compilations.

### 1.4 Messy Episode Naming Patterns (Must Sort Correctly)
Lexicographical sorting **fails** on this collection. The parser must handle all of these observed patterns:

| Folder | Observed Filenames | Why Naive Sort Fails |
| :--- | :--- | :--- |
| `Nourin (No-Rin)` | `1.mkv`, `10.mkv`, `11.mkv`, `12.mkv`, `2.mkv`, ... | String sort puts `10, 11, 12` before `2`. |
| `My Friend's Little Sister...` | `4.mp4`, `Tomodachi ... - 01.mkv`, `... - 05v2.mkv` | `4.mp4` sorts first and has `.mp4` extension. |
| `From Old Country Bumpkin... S2` | `From.Old...S02E03...mkv`, `Katainaka...S02E11.mkv`, `[Erai-raws]...II - 01...mkv`, `[Judas]...S02E07.mkv` | Mixed release groups scramble episodes. |
| `The Insipid Prince's...` | `Saikyou... - 01.mkv`, `[ASW]... - 04...`, `[DKB]...S01E09...`, `[Erai-raws]... - 02...`, `[Judas]...S01E10.mkv` | 5 different naming formats in one folder. |
| `Youjo Senki` | `[DKB] Youjo Senki - S01E01...`, `[Kayoanime] Youjo Senki 1x02.mkv` | Mixes `S01E01` and `1x02` formats. |
| `Tomo-chan Is a Girl` | `EP.1.v0.1672857022.1080p.mp4`, `EP.10.v0.1080p.mp4`, `tomo-chan-wa-onnanoko-episode-11.mp4` | Mixes `EP.N` and `episode-N` with unpadded integers. |
| `One Punch Man Season 3` | `One Punch Man - S03E12 - Ultimate Lifeform.mkv`, `One-Punch Man S3 - 01.mkv` | `S03E12` sorts before `S3 - 01`. |
| `Eromanga Sensei` / `Inu x Boku` / `Hoshizora` / `Mangaka-san` / `One Punch Man OVA` | `S01E13 (OVA 1)`, `S01S01`, `OVA.mp4`, `Special - 01.mkv`, `OAD 01`, `S01OVA01`, `S02S01` | Specials/OVAs must sort cleanly after regular episodes. |
| `Tenki no Ko` / `Your Name` / `Youjo Senki Movie` | Single movie `.mkv` with no episode number | Treated as `kind="movie"`, `episode_number=1`. |

---

## 2. Video & Artwork File Rules

- **HARD CONDITION — Strict Read-Only Library Scanning**: The directory scanner must **never** create, modify, rename, move, or delete any file or folder inside `ANIME_CONTAINER_ROOT` (never call `unlink`, `rmdir`, `rmtree`, `rename`, `move`, or write operations during scanning).
- **Included video extensions** (case-insensitive): `.mkv`, `.mp4`, `.avi`, `.m4v`, `.webm`, `.ts`, `.mov`
- **Ignored directories**: `cd`, `CD`, `@eaDir`, `$RECYCLE.BIN`, `System Volume Information`, `.git`
- **Ignored files**: `.txt`, `.nfo`, `.jpg`, `.jpeg`, `.png`, `.webp`, `.srt`, `.ass`, `.dxp`, `.etdx`, `Thumbs.db`, `.DS_Store`
- **Artwork resolution precedence**:
  1. User custom upload in `/config/custom_art/<franchise_id>/`
  2. Local `<season_folder>/cd/` files (`.jpg` + `.png`)
  3. Fetched cache in `/config/artwork/<franchise_id>/` (from Fanart.tv / TMDB / AniList)
  4. Inherited Season 1 artwork of the same franchise (flagged `inherited: true`)

---

## 3. Franchise & Season Grouping Algorithm

1. Apply the folder-name regex parser (`^(.+?)(?:\s*\(([^)]+)\))?(?:\s+(Season\s+\d+|S\d{1,2}|OVA|OAD|Specials?|Movie))?$`, case-insensitive) to extract `primary_title`, `alternate_title`, and trailing suffix.
2. Compute canonical `franchise_key = normalize(primary_title)`.
3. Prefix pass: If a folder still has unmatched trailing words after `(<Alternate Title>)` (e.g., `Youjo Senki (Saga of Tanya the Evil) Operation Desert Pasta`) whose prefix matches an existing franchise's `primary_title` + `alternate_title`, attach it to that franchise with `kind = "special"` and `special_subtitle = "Operation Desert Pasta"`.
4. Sort seasons within each franchise by `(kind_priority, season_number, folder_name)` where `kind_priority`: `season=0`, `movie=1`, `ova=2`, `special=3`.

---

## 4. Natural Episode Parser & Sorter (`episode_parser.py`)

Given a video filename stem, strip bracketed CRC32 hashes (`[8-hex]`), resolution/codec tags (`1080p`, `2160p`, `4K`, `x265`, `H.265`, `10bit`, `DDP2.0`, `v0`, `v2`), and timestamps (`1672857022`), then match in strict priority order:

1. **Explicit Season+Episode**: `S(\d{1,2})E(\d{1,3})(?:v\d+)?`
2. **Explicit Season+Special/OVA**: `S(\d{1,2})(?:OVA|S)(\d{1,3})` -> `is_special = True`
3. **Alternate `NxNN`**: `(\d{1,2})x(\d{1,3})`
4. **Explicit `EP` / `Episode` keyword**: `(?:EP\.?|Episode[\s._-]*)(\d{1,3})`
5. **Special / OVA / OAD keyword**: `(?:Special|OVA|OAD)[\s._-]*(\d{1,3})?` -> `is_special = True`, default `1`
6. **Dash-delimited number**: `[\s_-]+-\s*(\d{1,3})(?:v\d+)?(?:\s|\[|$)`
7. **Bare number filename**: `^(\d{1,3})(?:v\d+)?$`
8. **Fallback**: If folder has only 1 video file -> `episode_number = 1`. Otherwise extract last standalone 1–3 digit integer not in `{1080, 720, 480, 265, 264, 2160}` and mark `parse_confidence = "low"`.

### Sort Key Within a Season
```python
sort_key = (
    1 if ep.is_special else 0,
    ep.season_hint or season.season_number,
    ep.episode_number,
    ep.filename.lower(),
)
```

---

## 5. Data Models (Pydantic v2 / TypeScript)

```python
class ExternalIds(BaseModel):
    anilist_id: int | None = None
    mal_id: int | None = None
    tvdb_id: int | None = None
    tmdb_id: int | None = None

class ArtworkInfo(BaseModel):
    background_jpg: str | None = None
    logo_png: str | None = None
    source: Literal["local_cd", "fetched_fanart", "fetched_tmdb", "fetched_anilist", "custom_upload", "none"] = "none"
    inherited: bool = False
    bg_dimensions: tuple[int, int] | None = None
    logo_dimensions: tuple[int, int] | None = None

class EpisodeItem(BaseModel):
    id: str
    filename: str
    relative_path: str
    container_path: str
    size_bytes: int
    mtime: str                          # "YYYY-MM-DD HH:MM:SS" for .dxp
    episode_number: float
    season_number: int
    is_special: bool = False
    special_label: str | None = None
    parse_confidence: Literal["high", "medium", "low"] = "high"

class SeasonEntry(BaseModel):
    id: str
    franchise_id: str
    bucket: str                         # e.g. "Anime_1", "Anime_2"
    folder_name: str
    relative_dir: str
    primary_title: str
    alternate_title: str | None = None
    season_number: int                  # Defaults to 1 if no trailing suffix
    kind: Literal["season", "movie", "ova", "special"]
    special_subtitle: str | None = None
    episodes: list[EpisodeItem]         # Always sorted in strict episode order
    total_size_bytes: int
    episode_count: int
    artwork: ArtworkInfo
    is_empty: bool = False
    has_missing_episodes: bool = False

class AnimeFranchise(BaseModel):
    id: str
    primary_title: str
    alternate_title: str | None = None
    display_name: str                   # e.g. "Youjo Senki (Saga of Tanya the Evil)"
    external_ids: ExternalIds = ExternalIds()
    seasons: list[SeasonEntry]
    total_size_bytes: int
    total_episodes: int
    has_poster: bool
    has_logo: bool

class LibraryIndex(BaseModel):
    scanned_at: str
    container_root: str
    franchises: list[AnimeFranchise]
    total_size_bytes: int
    total_franchises: int
    total_seasons: int
    total_episodes: int
```
